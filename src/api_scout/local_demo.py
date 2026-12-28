"""One-shot synthetic HTTP demo. No project, draft or worker input."""
import json
from .evidence import Trace, Report, kind
import socket
from threading import Event, Lock, Thread
from time import monotonic

_busy = Lock()


class _Cancelled(Exception):
    pass


def _scenario(name, status, check):
    if (type(name) is not str or type(status) is not int or type(check) is not str
            or status not in (200, 201) or check not in ("exists", "object", "array")):
        raise ValueError
    if name == "GET /demo/items":
        return b"GET /demo/items", b"", b'200 OK', b'{"data":[]}'
    if name == "POST /demo/items":
        return b"POST /demo/items", b'{"id":1}', b'201 Created', b'{"data":{"id":1}}'
    raise ValueError


def _exchange(selection, stop, deadline):
    route, body, code, payload = _scenario(*selection)
    host = "127.0.0.1"

    def limit(sock):
        left = deadline - monotonic()
        if left <= 0:
            raise TimeoutError
        if stop.is_set():
            raise _Cancelled
        sock.settimeout(min(left, 0.2))
        return sock

    def read(sock):
        buf = bytearray()
        while len(buf) <= 1024:
            chunk = limit(sock).recv(1025 - len(buf))
            if not chunk:
                return bytes(buf)
            if sock is client:
                stop.trace.response = ("partial", None, "-")
            buf.extend(chunk)
        raise ValueError

    def send(sock, first, content):
        size = str(len(content)).encode()
        limit(sock)
        if sock is client:
            if stop.is_set():
                raise _Cancelled
            stop.trace.sent = "unknown"
        sock.sendall(first + b"\r\nContent-Type: application/json\r\n"
                            b"Connection: close\r\nContent-Length: " + size + b"\r\n\r\n" + content)
        if sock is client:
            stop.trace.sent = "full"
        sock.shutdown(socket.SHUT_WR)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server, \
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        server.bind((host, 0))
        server.listen(1)
        target = server.getsockname()
        if target[0] != host or not 0 < target[1] <= 65535:
            raise ValueError
        client.bind((host, 0))
        limit(client).connect(target)
        peer, source = limit(server).accept()
        with peer:
            if (source != client.getsockname() or peer.getsockname() != target
                    or client.getpeername() != target):
                raise ValueError
            first = route + b" HTTP/1.1\r\nHost: 127.0.0.1:" + str(target[1]).encode()
            send(client, first, body)
            request = read(peer)
            if request != (first + b"\r\nContent-Type: application/json\r\nConnection: close\r\n"
                           b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body):
                raise ValueError
            send(peer, b"HTTP/1.1 " + code, payload)
            response = read(client)
            head, _, data = response.partition(b"\r\n\r\n")
            line, _, fields = head.partition(b"\r\n")
            if fields == (b"Content-Type: application/json\r\nConnection: close\r\nContent-Length: "
                          + str(len(data)).encode()):
                actual = {b"HTTP/1.1 200 OK": 200, b"HTTP/1.1 201 Created": 201,
                          b"HTTP/1.1 302 Found": 302}.get(line)
                if actual:
                    stop.trace.observe(actual, kind(data, "data"))
            return _judge(response, *selection[1:])


def _judge(response, status, check):
    headers, _, body = response.partition(b"\r\n\r\n")
    line, _, fields = headers.partition(b"\r\n")
    if line not in (b"HTTP/1.1 200 OK", b"HTTP/1.1 201 Created"):
        return "FAIL HTTP"
    if int(line.split()[1]) != status:
        return "FAIL HTTP " + line.split()[1].decode("ascii")
    if fields != (b"Content-Type: application/json\r\nConnection: close\r\nContent-Length: "
                  + str(len(body)).encode()):
        raise ValueError
    obj = json.loads(body)
    if type(obj) is not dict or "data" not in obj:
        return "FAIL $.data"
    if check != "exists" and type(obj["data"]) is not {"object": dict, "array": list}[check]:
        return "FAIL $.data " + ("array" if type(obj["data"]) is list else
                                 "object" if type(obj["data"]) is dict else "?")
    return "PASS"


class Session:
    """Tk owns the actions. Each preview issues one identity token."""
    def __init__(self):
        self.pending = self.thread = self.result = None
        self.stop = Event()

    def cancel(self):
        self.pending = self.result = None
        self.stop.set()

    def preview(self, name, status, check):
        self.cancel()
        if self.thread:
            raise ValueError
        _scenario(name, status, check)
        self.pending = (object(), (name, status, check), monotonic() + 30)
        return self.pending[0]

    def confirm(self, token, yes, *current):
        pending, self.pending = self.pending, None
        if not pending or pending[0] is not token or yes is not True or monotonic() >= pending[2]:
            return False
        if len(current) != 3:
            return False
        try:
            _scenario(*current)
        except ValueError:
            return False
        if pending[1] != current or not _busy.acquire(False):
            return False
        self.cancelled = False
        self.stop.trace = Trace()
        self.stop.clear()
        deadline = monotonic() + 2

        def run():
            try:
                outcome = _exchange(current, self.stop, deadline)
                self.stop.trace.timeout = monotonic() >= deadline
                self.result = "FAIL timeout" if self.stop.trace.timeout else outcome
            except _Cancelled:
                self.cancelled = True
                self.result = "STOP"
            except TimeoutError:
                self.stop.trace.timeout = True
                self.result = "FAIL timeout"
            except Exception:
                self.result = "FAIL HTTP"
            finally:
                _busy.release()

        try:
            self.thread = Thread(target=run)
            self.thread.start()
        except Exception:
            self.thread = None
            _busy.release()
            return False
        return True

    def poll(self):
        if self.thread and self.thread.is_alive():
            return None
        self.thread = None
        return "STOP" if self.stop.is_set() else self.result


def dialog(root, english, pro=False):
    import tkinter as tk
    from tkinter import ttk

    def tr(zh, en):
        return en if english else zh

    win = tk.Toplevel(root)
    win.title(tr("单次模拟", "One-shot demo"))
    win.transient(root)
    from .editor import dialog_body
    content = dialog_body(win, 920, 710)
    session = Session()
    title = tr("模拟目标 · 程序自建 127.0.0.1 临时端口 · 仅合成数据",
               "Demo target · private 127.0.0.1 temporary port · synthetic only")
    ttk.Label(content, text=title).pack()
    ttk.Label(content, text=tr("审核不授权执行。结果仅本次显示。", "Review grants no permission. Results are temporary.")).pack()
    choices = []
    checks = dict(zip(("exists", "object", "array") if english else ("存在", "对象", "数组"),
                      ("exists", "object", "array")))
    timer = None
    closed = False

    def stop():
        nonlocal timer
        session.cancel()
        if timer is not None:
            try:
                win.after_cancel(timer)
            except tk.TclError:
                pass
            timer = None

    def close(event=None):
        nonlocal closed
        if closed or (event is not None and event.widget is not win):
            return
        closed = True
        report.owner = None
        stop()
        if event is None:
            try:
                win.destroy()
            except tk.TclError:
                pass

    def cancel():
        if closed:
            return
        if session.thread:
            if not session.stop.is_set():
                stop()
                summary.configure(text=tr("正在停止…", "Stopping…"))
                schedule(session, report.owner)
            return
        if session.pending:
            pending_trace.timeout = monotonic() >= session.pending[2]
            report.finish(report.owner, pending_trace, "cancel")
        reset()

    def reset(*_):
        nonlocal session
        if closed:
            return
        report.owner = None
        if session.thread:
            stop()
            session = Session()
            finish("")
        session.cancel()
        confirm.configure(state="disabled", command=lambda: None)
        summary.configure(text="")

    for label, values in (
        (tr("场景", "Scenario"), ("GET /demo/items", "POST /demo/items")),
        (tr("预期 HTTP", "Expected HTTP"), ("200", "201")),
        (tr("预期 $.data（存在 / 对象 / 数组）", "Expected $.data"), tuple(checks)),
    ):
        ttk.Label(content, text=label).pack()
        value = tk.StringVar(master=win)
        box = ttk.Combobox(content, textvariable=value, values=values, state="readonly")
        box.pack()
        value.trace_add("write", reset)
        choices.append((value, box))

    def selected():
        name, code, check = (v.get() for v, _ in choices)
        return name, {"200": 200, "201": 201}.get(code), checks.get(check)

    generation = None

    def schedule(owner, token, remaining=120):
        nonlocal timer, generation
        stamp = generation = object()
        timer = win.after(25, lambda: poll(owner, token, remaining) if stamp is generation else None)

    def poll(owner, token, remaining):
        nonlocal timer
        if closed or owner is not session or token is None or token is not report.owner:
            return
        timer = None
        result = session.poll()
        if result is None:
            if remaining:
                schedule(owner, token, remaining - 1)
            else:
                report.finish(token, None, "blocked")
                reset()
                finish("BLOCKED")
            return
        status = report.finish(token, session.stop.trace, "cancel" if session.cancelled else "done")
        finish(tr("通过 PASS", "PASS") if status == "PASS" else status)

    def finish(result):
        summary.configure(text=result)
        for _, box in choices:
            box.configure(state="readonly")
        preview.configure(state="normal")

    def execute(token):
        if closed or token is not report.owner or not session.pending:
            return
        pending_trace.timeout = monotonic() >= session.pending[2]
        confirm.configure(state="disabled")
        if session.confirm(token, True, *selected()):
            for _, box in choices:
                box.configure(state="disabled")
            preview.configure(state="disabled")
            schedule(session, token)
        else:
            report.finish(token, pending_trace, "blocked")
            summary.configure(text=tr("拒绝执行，请重新核对或稍后重试", "Rejected. Preview again or retry later."))

    pending_trace = None

    def prepare():
        nonlocal pending_trace
        if closed or session.thread or not report.count():
            return
        reset()
        args = selected()
        try:
            token = session.preview(*args)
        except ValueError:
            marker = object()
            report.begin(marker, report._cases.index((None,) * 5))
            report.finish(marker, Trace(), "blocked")
            summary.configure(text=tr("请完成三项选择", "Choose all three options"))
            return
        pending_trace = Trace()
        report.begin(token, report._cases.index((args[0], '{"id":1}' if args[0].startswith("POST") else "",
                                         args[1], "data", args[2])))
        summary.configure(text=report.expected(report.index))
        confirm.configure(state="normal", command=lambda: execute(token))

    preview = ttk.Button(content, text=tr("核对", "Preview"), command=prepare)
    preview.pack()
    summary = ttk.Label(content, text="", wraplength=600)
    summary.pack()
    confirm = ttk.Button(content, text=tr("确认模拟一次（30 秒内）", "Confirm once within 30 s"), state="disabled")
    confirm.pack()
    ttk.Button(content, text=tr("取消", "Cancel"), command=cancel).pack()

    def clear():
        if not closed:
            report.reset()
            reset()

    report = Report(content, english, pro, "A", clear)
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Destroy>", close)
    try:
        win.wait_visibility()
        if not closed:
            win.grab_set()
    except tk.TclError:
        close()
