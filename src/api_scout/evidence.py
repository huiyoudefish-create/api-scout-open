"""Window-local observations for the two fixed demos."""
from time import monotonic
from collections import Counter
import json
import math
from typing import NamedTuple


class Record(NamedTuple):
    source: str
    index: int
    status: str
    reason: str
    sent: str
    received: str
    code: int | None
    shape: str
    ms: int


def cases_for(source):
    if type(source) is str and source == "B":
        from .isolated import CASES
        return tuple((r, b, s, k, t.__name__) for r, b, s, k, t in CASES)
    if type(source) is not str or source != "A":
        raise ValueError
    from .local_demo import _scenario
    return tuple((r, _scenario(r, s, c)[1].decode(), s, "data", c)
                 for r in ("GET /demo/items", "POST /demo/items")
                 for s in (200, 201) for c in ("exists", "object", "array")) + ((None,) * 5,)


def kind(body, key, single=False):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    def finite(raw):
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError
        return value

    obj = json.loads(body.decode(), object_pairs_hook=unique, parse_constant=finite, parse_float=finite)
    if type(obj) is not dict or key not in obj:
        return "missing"
    if single and len(obj) != 1:
        return "extra"
    return {int: "int", bool: "bool", dict: "object", list: "array",
            str: "string", float: "number", type(None): "null"}[type(obj[key])]


class Trace:
    def __init__(self):
        self.sent = "none"
        self.response = ("none", None, "-")
        self.timeout = False
        self.start = monotonic()

    def observe(self, code, shape):
        self.response = ("full", code, shape)

    def result(self, case, end, ms):
        route, body, expected, key, check = case
        if type(self.response) is not tuple or len(self.response) != 3:
            raise ValueError
        received, code, shape = self.response

        def choice(value, options):
            return type(value) is str and value in options.split()

        if (type(ms) is not int or not 0 <= ms <= 3600000
                or type(self.timeout) is not bool
                or not choice(end, "done blocked cancel")
                or not choice(self.sent, "none unknown partial full")
                or not choice(received, "none partial full")
                or self.sent != "full" and received != "none"
                or type(expected) is not int or expected not in (200, 201)
                or not choice(check, "exists array object int bool")):
            raise ValueError
        if received == "full":
            if (type(code) is not int or code not in (200, 201, 302)
                    or not choice(shape, "missing extra int bool object array string number null")):
                raise ValueError
        elif code is not None or type(shape) is not str or shape != "-":
            raise ValueError
        if self.timeout:
            verdict = "BLOCKED", "timeout"
        elif end == "cancel":
            verdict = "CANCELLED", "cancel"
        elif end != "done" or code is None:
            verdict = "BLOCKED", "incomplete"
        elif code == 302:
            verdict = "FAIL", "redirect"
        elif code != expected:
            verdict = "FAIL", "status"
        elif shape in ("missing", "extra") or check not in ("exists", shape):
            verdict = "FAIL", "structure"
        else:
            verdict = "PASS", "match"
        return (*verdict, self.sent, received, code, shape, ms)


class Report:
    def __init__(self, window, en, pro, source, clear):
        from tkinter import ttk
        self.en, self.pro, self.source = en, pro, source
        self._cases = cases_for(source)
        self.owner = None
        from .editor import scale_of
        scale = scale_of(window)
        self.caption = ttk.Label(window, wraplength=round(560 * scale))
        self.caption.pack()
        frame = ttk.Frame(window, width=round(440 * scale), height=round(160 * scale))
        frame.pack(fill="both", expand=True)
        frame.grid_propagate(False)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.list = ttk.Treeview(frame, show="tree", height=4, selectmode="none")
        self.list.column("#0", width=round(1500 * scale), stretch=False)
        vertical = ttk.Scrollbar(frame, command=self.list.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.list.xview)
        self.list.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.list.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        ttk.Button(window, text=self.tr("Clear report", "清空报告"), command=clear).pack()
        self.reset()

    def tr(self, en, zh):
        return en if self.en else zh

    @property
    def rows(self):
        return self._rows

    def reset(self):
        self.owner = None
        self._rows = ()
        for item in self.list.get_children():
            self.list.delete(item)
        self.count()

    def count(self):
        counts = Counter(row.status for row in self.rows)
        full = len(self.rows) >= 20
        text = self.tr("Window only", "仅本窗口") + f" {len(self.rows)}/20  "
        text += "  ".join(f"{k} {counts[k]}" for k in ("PASS", "FAIL", "BLOCKED", "CANCELLED"))
        if full:
            text += self.tr(" · Full, clear first", " · 已满，请先清空")
        self.caption.configure(text=text)
        return not full

    def expected(self, index):
        route, body, code, key, check = self._cases[index]
        if route is None:
            return self.tr("R17-A · incomplete selection", "R17-A · 选择不完整")
        return f"R17-{self.source} {route} {body or '∅'} · HTTP {code} $.{key} {check}"

    def begin(self, owner, index):
        if type(index) is not int or not 0 <= index < len(self._cases) or owner is None:
            raise ValueError
        if len(self.rows) >= 20:
            return False
        self.owner, self.index = owner, index
        return True

    def finish(self, owner, trace, end):
        if owner is None or owner is not self.owner or len(self.rows) >= 20:
            return
        self.owner = None
        case = self._cases[self.index]
        try:
            if type(trace) is not Trace or type(trace.start) is not float or case[0] is None:
                raise ValueError
            ms = int((monotonic() - trace.start) * 1000)
            values = Trace.result(trace, case, end, ms)
        except (AttributeError, ValueError, TypeError, OverflowError):
            values = ("BLOCKED", "incomplete", "unknown", "unknown", None, "-", 0)
            if case[0] is None:
                values = ("BLOCKED", "incomplete", "none", "none", None, "-", 0)
        row = Record(self.source, self.index, *values)
        self._rows += (row,)
        self._render(row)
        self.count()
        return row.status

    def _render(self, row):
        _, index, status, why, sent, received, code, shape, ms = row
        case = self._cases[index]
        reason = {"match": ("Checks passed", "符合预期"), "status": ("Wrong status", "状态不符"),
                  "structure": ("Wrong structure", "结构不符"), "redirect": ("Redirect refused", "拒绝重定向"),
                  "cancel": ("Cancelled", "已取消"), "timeout": ("Timed out", "超时"),
                  "incomplete": ("Prerequisite or response incomplete", "前提或响应不完整")}
        def word(value):
            return self.tr(value, {"none": "无", "full": "完整", "partial": "部分或无效",
                                   "unknown": "可能部分，未知"}[value])
        detail = why if self.pro else self.tr(*reason[why])
        first = self.tr("Expected", "预期") + " " + self.expected(index)
        second = self.tr("Actual", "实际") + f" HTTP {code or '-'} $.{case[3]} {shape}"
        third = self.tr("Sent ", "发送 ") + word(sent) + self.tr(" · Received ", " · 接收 ") + word(received)
        if received != "unknown" and case[0] is not None:
            third += self.tr(" · Python action to snapshot ", " · Python 动作至记录 ") + f"{ms} ms"
        if code is None:
            second = self.tr("No verified response", "未取得可验证响应")
        for line in (f"{len(self.rows)}. {status} · {detail}", first, second, third):
            item = self.list.insert("", "end", text=line)
        self.list.see(item)
