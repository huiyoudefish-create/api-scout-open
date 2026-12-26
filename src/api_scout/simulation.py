"""One saved case per run. Closed, in-memory HTTP subset with no socket API."""
import hashlib
import math
import re
from time import monotonic

from . import projects as p, generic_reports as reports

# The request line selects the response. No assertion reaches the service.
ROUTES = {
    b"GET /stock?sku=A-12&limit=5 HTTP/1.1": (1, 200, '{"stock":7,"available":true,"note":"","eta":null}'),
    b"GET /books?category=%E7%A7%91%E5%AD%A6 HTTP/1.1":
        (1, 200, '{"items":["星图"],"meta":{"total":1}}'),
    b"PATCH /seats?zone=A HTTP/1.1": (1, 201, '{"seat":{"free":false}}'),
    b"GET /slow HTTP/1.1": (5, 200, '{"ready":true}'),
}
LIMIT = 3
MISSING = object()


def request(case):
    p.validate(case)
    query = case["query"]
    for example in p.EXAMPLES:
        _, method, path, raw, *_ = example
        fixed = p.parse(raw, "查询")
        if (method == case["method"] and path == case["path"] and query.keys() == fixed.keys()
                and all(p.dump(query[k]) == p.dump(v) for k, v in fixed.items())):
            line = next(key for key in ROUTES if key.split(b"?")[0].split(b" HTTP")[0]
                        == f"{method} {path}".encode())
            return line + b"\r\nHost: synthetic.invalid\r\n\r\n"
    raise p.Invalid("仅支持四个示例的方法、路径及查询组合。可修改预期后保存。")


def route(packet):
    line, _, tail = packet.partition(b"\r\n")
    p.check(line in ROUTES and tail == b"Host: synthetic.invalid\r\n\r\n")
    return ROUTES[line]


def respond(packet):
    delay, code, text = route(packet)
    body = text.encode()
    reason = "Created" if code == 201 else "OK"
    return delay, (f"HTTP/1.1 {code} {reason}\r\nContent-Type: application/json\r\n"
                   f"Content-Length: {len(body)}\r\n\r\n").encode() + body


def bounded(value, depth=1):
    p.check(depth <= 8)
    if isinstance(value, (dict, list)):
        for child in value.values() if isinstance(value, dict) else value:
            bounded(child, depth + 1)
    elif type(value) is float:
        p.check(math.isfinite(value))


def describe(value):
    if value is MISSING:
        return "缺失"
    kind = next((k for k, t in p.TYPES.items() if type(value) is t), "number")
    return f"{kind} {p.dump(value)}"


def evaluate(case, packet, *, both=False):
    p.validate(case)
    p.check(type(packet) is bytes and len(packet) <= 4096)
    head, sep, body = packet.partition(b"\r\n\r\n")
    match = re.fullmatch(rb"HTTP/1.1 (200 OK|201 Created)\r\nContent-Type: application/json\r\n"
                         rb"Content-Length: ([0-9]{1,4})", head)
    p.check(sep and match and int(match[2]) == len(body))
    data = p.parse(body.decode(), "响应")
    p.check(type(data) is dict)
    bounded(data)
    status = int(match[1][:3])
    text, report = assertions(case, status, data)
    return (text, p.dump(report)) if both else text


def assertions(case, status, data):
    rows = [(status == case["status"], "HTTP", case["status"], status)]
    checks = []
    for field, rule in case["rules"].items():
        actual = data
        for key in field.split("."):
            actual = actual.get(key, MISSING) if type(actual) is dict else MISSING
        op, expected = next(iter(rule.items()))
        if op == "exists":
            ok = actual is not MISSING
        elif op == "type":
            ok = (type(actual) in (int, float) if expected == "number"
                  else type(actual) is p.TYPES[expected])
        else:
            ok = type(actual) is type(expected) and actual == expected
        rows.append((ok, field, p.dump(rule), describe(actual)))
        check = dict(field=field, expected=rule, present=actual is not MISSING, passed=ok)
        if actual is not MISSING:
            check["actual"] = actual
        checks.append(check)
    verdict = "通过" if all(row[0] for row in rows) else "失败"
    text = verdict + "\n" + "\n".join(
        f"{'✓' if ok else '✗'} {key}   预期 {want}   实际 {got}" for ok, key, want, got in rows)
    report = dict(synthetic=True, passed=verdict == "通过", checks=checks,
                  http=dict(expected=case["status"], actual=status, passed=rows[0][0]))
    return text, report


class Run:
    def __init__(self, editor, output):
        self.editor = editor
        self.output = output
        self.timer = self.pending = None
        self.generation = 0
        self.views = None

    def cancel(self):
        active = self.timer is not None
        pending = self.pending is not None
        self.reset()
        if active:
            self.complete("CANCELLED")
        elif pending:
            self.display("未执行 · 已取消，请重新预览。")

    def complete(self, state, result=None, elapsed=None):
        started, case, base = self.active
        self.active = None
        if elapsed is None:
            elapsed = monotonic() - started
        record = dict(**base, elapsed_us=int(elapsed * 1000000), state=state,
                      **(result or reports.interrupted(case)))
        summary, structured = reports.views(record)
        try:
            reports.save(record)
        except Exception:
            summary = ("保存未核实 · 上限 256 条，每条 16 KiB。请离线核查 generic_reports "
                       "容量、权限、锁及残留文件。\n" + summary)
        self.display((summary, structured))

    def toggle(self):
        if self.views:
            self.views = self.views[::-1]
            self.render(self.views[0])

    def display(self, text):
        self.views = text if isinstance(text, tuple) else None
        self.render(text[0] if self.views else text)

    def render(self, text):
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.configure(state="disabled")

    def reset(self, *_):
        self.generation += 1
        self.pending = None
        if self.timer is not None:
            self.editor.win.after_cancel(self.timer)
            self.timer = None
        self.display("未执行 · 保存后预览当前单条。已保存报告可从本项目历史查看。")

    def snapshot(self):
        e = self.editor
        p.check(e.doc and e.key, "请先保存并选择一条用例。")
        title, *fields = [field.get() for field in e.fields]
        case = e.doc["cases"][e.key]
        p.check(title == e.doc["name"] and p.dump(p.form(*fields)) == p.dump(case),
                "表单已修改，请先保存。")
        raw = p.encode(e.doc)
        root, identity = p.folder()
        p.check(p.encode(p.read(root / (e.doc["id"] + ".json"))) == raw
                and p.folder() == (root, identity))
        return raw, e.key, request(case)

    def preview(self):
        self.reset()
        try:
            raw, key, packet = self.snapshot()
            case = self.editor.doc["cases"][key]
            self.display(f"本机内存 HTTP · 合成、非真实业务 · 仅此一条 · 限时 {LIMIT} 秒\n"
                         f"{self.editor.doc['name']} / {case['name']} · {key}\n"
                         f"{packet.decode().strip()}\n查询 {p.dump(case['query'])}\n"
                         f"预期 HTTP {case['status']} · 断言 {p.dump(case['rules'])}\n"
                         f"项目快照 SHA256 {hashlib.sha256(raw).hexdigest()}")
            self.pending = raw, key, packet
        except p.Invalid as exc:
            self.display("未执行 · " + str(exc))
        except Exception:
            self.display("未执行 · 请关闭并核查项目文件。")

    def confirm(self):
        if self.timer is not None:
            return
        saved, self.pending = self.pending, None
        if saved is None:
            self.display("未执行 · 请先预览并核对。")
            return
        generation = self.generation
        try:
            p.check(self.snapshot() == saved)
            delay = route(saved[2])[0]
            self.active = reports.begin(saved)
            start, case, _ = self.active
            self.display("正在等待本机合成响应，可取消。关窗或编辑会中断且不记录。")

            def finish():
                if generation != self.generation or self.timer is None:
                    return
                self.timer = None
                try:
                    p.check(self.snapshot() == saved)
                    if monotonic() - start >= LIMIT or delay >= LIMIT:
                        self.complete("TIMEOUT")
                        return
                    _, response = respond(saved[2])
                    _, raw = evaluate(case, response, both=True)
                    result = p.parse(raw, "合成结果", reports.SIZE)
                    elapsed = monotonic() - start
                    if elapsed >= LIMIT:
                        self.complete("TIMEOUT")
                    else:
                        self.complete("PASS" if result["passed"] else "FAIL", result, elapsed)
                except Exception:
                    self.display("失败 · 项目已变化或合成响应无效，请重新核查。")

            remaining = LIMIT - (monotonic() - start)
            p.check(remaining > 0)
            self.timer = self.editor.win.after(math.ceil(1000 * min(delay, remaining)), finish)
        except Exception:
            self.display("未执行 · 请重新打开核查并预览。")
