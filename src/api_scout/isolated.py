"""One private, preconnected TCP pair per synthetic project."""
import errno
import json
from .evidence import Trace, Report, kind, cases_for
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic

HOST = "127.0.0.1"
CASES = (("GET /inventory", "", 200, "units", int),
         ("POST /booking", '{"seats":2}', 201, "reserved", bool),
         ("GET /inventory", "", 201, "units", int),
         ("GET /inventory", "", 200, "units", bool),
         ("GET /redirect", "", 200, "units", int))


def require(ok):
    if not ok:
        raise ValueError


def pair(stack):
    def tcp():
        s = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        s.settimeout(.3)
        return s

    listener = tcp()
    if os.name == "nt":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    listener.bind((HOST, 0))
    listener.listen(1)
    client = tcp()
    client.connect(listener.getsockname())
    server, peer = listener.accept()
    stack.enter_context(server)
    listener.close()
    require(peer == client.getsockname() and server.getsockname() == client.getpeername())
    client.setblocking(False)
    return client, server


def request(index, port):
    route, body = CASES[index][:2]
    return (f"{route} HTTP/1.1\r\nHost: {HOST}:{port}\r\nConnection: close\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}").encode()


def identity(pid, local, peer):
    require(local[0] == peer[0] == HOST)
    return f"{pid}/{local[1]}/{peer[1]}\n".encode()


def serve():
    if os.name == "nt":
        raw = sys.stdin.buffer.read(1025)
        require(0 < len(raw) <= 1024)
        conn = socket.fromshare(raw)
    else:
        conn = socket.socket(fileno=0)
    with conn:
        conn.settimeout(2)
        local = conn.getsockname()
        sys.stdout.buffer.write(identity(os.getpid(), local, conn.getpeername()))
        sys.stdout.buffer.flush()
        data = b""
        deadline = monotonic() + 33
        while True:
            left = deadline - monotonic()
            require(left > 0 and len(data) <= 512)
            conn.settimeout(left)
            chunk = conn.recv(513 - len(data))
            if not chunk:
                break
            data += chunk
        if data == request(0, local[1]):
            status, body = "200 OK", '{"units":7}'
        elif data == request(1, local[1]):
            status, body = "201 Created", '{"reserved":true}'
        elif data == request(4, local[1]):
            status, body = "302 Found\r\nLocation: /inventory", '{"units":7}'
        else:
            return
        conn.settimeout(.5)
        conn.sendall((f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n"
                      f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n{body}").encode())


def valid(index, packet):
    try:
        head, body = packet.split(b"\r\n\r\n", 1)
        line, headers = head.split(b"\r\n", 1)
        status, field, kind = CASES[index][2:]
        require(line.startswith(f"HTTP/1.1 {status} ".encode()))
        require(headers == (f"Content-Type: application/json\r\nContent-Length: {len(body)}"
                            "\r\nConnection: close").encode())
        obj = json.loads(body.decode(), object_pairs_hook=lambda pairs: pairs)
        return (body.startswith(b"{") and len(obj) == 1 and obj[0][0] == field
                and type(obj[0][1]) is kind)
    except (ValueError, TypeError, IndexError, KeyError, RecursionError):
        return False


def job(stack, proc):
    import ctypes as c
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = c.c_void_p
    handle = c.c_void_p(kernel.CreateJobObjectW(None, None))
    require(handle.value)
    stack.callback(lambda: require(kernel.CloseHandle(handle)))
    size = 144 if c.sizeof(handle) == 8 else 112
    buf = c.create_string_buffer(size)
    c.c_uint32.from_buffer(buf, 16).value = 0x2000
    require(kernel.SetInformationJobObject(handle, 9, buf, size))
    require(kernel.AssignProcessToJobObject(handle, c.c_void_p(proc._handle)))


def reap(proc):
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=1)


class Trial:
    """Single owner on Tk's event loop. No threads or background callbacks."""
    def __init__(self, index):
        from contextlib import ExitStack
        from . import portable
        require(type(index) is int and index in range(len(CASES)))
        self.trace = Trace()
        self.index = index
        self.confirmed = self.pending = None
        self.phase = "starting"
        self.deadline = monotonic() + 4
        self.buffer = b""
        self.ticket = None
        with ExitStack() as stack:
            client, server = pair(stack)
            self.client = client
            if portable.frozen():
                cmd, opts = portable.worker()
            else:
                cmd = [sys.executable, "-I", "-B", "-S", str(Path(__file__).with_name("worker.py"))]
                opts = {}
            win = os.name == "nt"
            require(win or sys.platform.startswith("linux"))
            proc = subprocess.Popen(cmd + ["--fixed-project"], **opts,
                                    stdin=subprocess.PIPE if win else server,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            self.proc = proc
            stack.callback(proc.stdout.close)
            stack.callback(reap, proc)
            if win:
                with proc.stdin:
                    job(stack, proc)
                    raw = server.share(proc.pid)
                    require(len(raw) <= 1024 and proc.stdin.write(raw) == len(raw))
            server.close()
            if not win:
                os.set_blocking(proc.stdout.fileno(), False)
            self.target = self.current()
            self.stack = stack.pop_all()

    def current(self):
        try:
            peer = self.client.getpeername()
        except OSError as exc:
            # After both FINs the original TCP socket can lose its peer name.
            require(exc.errno == errno.ENOTCONN and self.confirmed is not None
                    and self.trace.response[0] == "full")
            peer = self.confirmed[-1]
        return identity(self.proc.pid, peer, self.client.getsockname())

    def close(self, result="BLOCKED"):
        # Judge an explicit cancellation at entry, before Job/reap can consume time.
        limit = self.deadline
        if self.pending and result != "CANCELLED":
            limit = min(limit, self.pending[0])
        self.trace.timeout = monotonic() >= limit
        stack = self.confirmed[-2] if self.confirmed else self.stack
        self.ticket = self.confirmed = self.pending = None
        self.phase = "BLOCKED"
        try:
            stack.close()
            if result == "CANCELLED" and not self.trace.timeout:
                require(self.proc.returncode is not None and self.proc.stdout.closed
                        and self.client.fileno() == -1)
                self.phase = result
        except Exception:
            self.phase = "BLOCKED"
        return self.phase

    def check(self):
        require(monotonic() < self.deadline and self.target == self.current())

    def check_owner(self):
        proc, client, fd, target, index, trace, deadline, stack, _ = self.confirmed
        require(self.proc is proc and self.client is client and client.fileno() == fd >= 0
                and self.target == target and self.index == index and self.trace is trace
                and self.stack is stack and self.deadline == deadline and self.ticket is None
                and trace.sent == "full")
        self.check()

    def settle(self):
        limit, result, response = self.pending
        self.check_owner()
        require(self.trace.response == response and monotonic() < limit)
        code = self.proc.poll()
        self.check_owner()
        require(monotonic() < limit)
        if code is None:
            return "reading"
        require(type(code) is int and code == 0 and self.proc.returncode == 0)
        self.stack.close()
        require(self.proc.returncode == 0 and self.proc.stdout.closed and self.client.fileno() == -1)
        require(monotonic() < limit)
        self.confirmed = self.pending = None
        self.phase = result
        return result

    def feedback(self):
        if os.name == "nt":
            import ctypes as c
            import msvcrt
            handle = c.c_void_p(msvcrt.get_osfhandle(self.proc.stdout.fileno()))
            available = c.c_ulong()
            peek = c.WinDLL("kernel32").PeekNamedPipe
            require(peek(handle, None, 0, None, c.byref(available), None))
            if not available.value:
                return None
        return self.proc.stdout.read(65)

    def tick(self):
        try:
            if self.phase == "reading":
                if self.pending:
                    return self.settle()
                require(monotonic() < self.deadline)
                try:
                    chunk = self.client.recv(1025 - len(self.buffer))
                except BlockingIOError:
                    return self.phase
                require(type(chunk) is bytes)
                if chunk:
                    self.trace.response = ("partial", None, "-")
                    self.buffer += chunk
                    require(len(self.buffer) <= 1024)
                else:
                    head, data = self.buffer.split(b"\r\n\r\n", 1)
                    line, headers = head.split(b"\r\n", 1)
                    code = {b"HTTP/1.1 200 OK": 200, b"HTTP/1.1 201 Created": 201,
                            b"HTTP/1.1 302 Found": 302}[line]
                    prefix = b"Location: /inventory\r\n" if code == 302 else b""
                    require(headers == prefix + (f"Content-Type: application/json\r\nContent-Length: {len(data)}"
                                                 "\r\nConnection: close").encode())
                    self.trace.observe(code, kind(data, CASES[self.index][3], True))
                    self.check_owner()
                    result = "PASS" if valid(self.index, self.buffer) else "FAIL"
                    require(self.trace.result(cases_for("B")[self.index], "done", 0)[0] == result)
                    self.pending = min(self.deadline, monotonic() + .25), result, self.trace.response
                    return self.settle()
            elif self.phase in ("starting", "ready"):
                self.check()
                require(self.proc.poll() is None)
                chunk = self.feedback()
                require(chunk != b"")
                if chunk:
                    self.buffer += chunk
                    require(self.target.startswith(self.buffer))
                    if self.buffer == self.target:
                        self.phase = "ready"
                        self.deadline = monotonic() + 30
                        self.ticket = (object(), self.index, self.target)
        except BlockingIOError:
            if self.phase == "reading":
                return self.close()
        except Exception:
            return self.close()
        return self.phase

    def confirm(self, ticket, index):
        try:
            require(self.phase == "ready" and ticket is self.ticket and ticket is not None)
            self.ticket = None
            require(type(index) is int and index == self.index == ticket[1])
            require(self.target == ticket[2] and self.proc.poll() is None)
            self.check()
            peer = self.client.getpeername()
            require(identity(self.proc.pid, peer, self.client.getsockname()) == self.target)
            packet = request(index, peer[1])
            self.check()
            self.phase = "reading"
            self.deadline = monotonic() + 2
            self.buffer = b""
            self.trace = Trace()
            self.confirmed = (self.proc, self.client, self.client.fileno(), self.target, index,
                              self.trace, self.deadline, self.stack, peer)
            self.trace.sent = "unknown"
            count = self.client.send(packet)
            self.trace.sent = "full" if count == len(packet) else "partial" if count else "none"
            require(count == len(packet))
            self.client.shutdown(socket.SHUT_WR)
            return self.phase
        except Exception:
            return self.close()


def dialog(root, en, pro=False):
    import tkinter as tk
    from tkinter import ttk

    window = tk.Toplevel(root)
    window.title("Isolated project" if en else "隔离项目")
    window.transient(root)
    from .editor import dialog_body
    content = dialog_body(window, 920, 710)
    closed = False
    trial = timer = None
    info = ttk.Label(content, padding=8, wraplength=600)
    info.pack()
    send = ttk.Button(content, state="disabled")
    send.pack()

    def cancel(record=False):
        nonlocal trial, timer
        old, pending = trial, timer
        trial = timer = None
        try:
            if pending is not None:
                window.after_cancel(pending)
        except tk.TclError:
            pass
        finally:
            if old:
                outcome = old.close("CANCELLED" if record else "BLOCKED")
                if record:
                    report.finish(old, old.trace, "cancel" if outcome == "CANCELLED" else "blocked")
                report.owner = None
        if old and old.proc.poll() is None:
            trial = old
            return False
        return True

    def poll(owner):
        nonlocal timer
        if closed or owner is not trial:
            return
        timer = None
        if owner is not report.owner:
            owner.close()
            return
        try:
            refresh(owner)
        except (tk.TclError, OSError):
            cancel()

    generation = None

    def refresh(owner):
        nonlocal timer, generation
        state = trial.tick()
        if state == "ready" and send.instate(["disabled"]):
            index, token = trial.index, trial.ticket
            title = "Synthetic service · Review grants no permission" if en else "合成服务 · 审核不授权执行"
            expected = "Expected" if en else "预期"
            port = trial.client.getpeername()[1]
            info.configure(text=f"{title} · PID {trial.proc.pid} · {HOST}:{port}\n"
                           f"{expected} {report.expected(index)}")
            send.configure(command=lambda: confirm(owner, token, index), state="normal")
        if state in ("starting", "ready", "reading"):
            stamp = generation = object()
            timer = window.after(25, lambda: poll(owner) if stamp is generation else None)
        else:
            send.configure(state="disabled")
            state = report.finish(owner, owner.trace, "blocked" if state == "BLOCKED" else "done")
            result = {"PASS": "通过", "FAIL": "预期不符", "BLOCKED": "已拦截"}
            info.configure(text=state if en else f"{state} · {result[state]}")

    def confirm(owner, token, index):
        if closed or owner is not trial or owner.ticket is not token:
            return
        send.configure(state="disabled")
        if trial and trial.confirm(token, index) == "reading":
            info.configure(text="Checking…" if en else "校验中…")

    def prepare(index):
        nonlocal trial
        if closed or not report.count():
            return
        send.configure(state="disabled")
        if not cancel():
            info.configure(text="BLOCKED")
            return
        info.configure(text="Starting…" if en else "启动中…")
        marker = object()
        report.begin(marker, index)
        try:
            trial = Trial(index)
            report.begin(trial, index)
            poll(trial)
        except Exception:
            report.finish(report.owner, trial.trace if trial else Trace(), "blocked")
            cancel()
            info.configure(text="BLOCKED")

    send.configure(text="Confirm once (30 s)" if en else "确认发送一次（30 秒内）")
    labels = (("Inventory", "Booking", "Wrong status", "Wrong type", "Redirect")
              if en else ("库存查询", "座位预订", "错状态", "错类型", "重定向"))
    actions = [ttk.Button(content, text=label, command=lambda n=i: prepare(n))
               for i, label in enumerate(labels)]

    def stop():
        if not closed:
            send.configure(state="disabled")
            if trial and trial.phase in ("starting", "ready", "reading"):
                info.configure(text="" if cancel(True) else "BLOCKED")

    def destroyed(event):
        nonlocal closed
        if event.widget is window:
            closed = True
            cancel()

    def clear():
        if not closed:
            report.reset()
            cancel()
            send.configure(state="disabled")
            info.configure(text="")

    report = Report(content, en, pro, "B", clear)
    for action in actions:
        action.pack(side="left")
    ttk.Button(content, text="Cancel" if en else "取消", command=stop).pack(side="right")
    window.bind("<Destroy>", destroyed)
    window.bind("<Escape>", lambda event: window.destroy())
    try:
        window.wait_visibility()
        if not closed:
            window.grab_set()
    except tk.TclError:
        closed = True
        cancel()
        try:
            window.destroy()
        except tk.TclError:
            pass
