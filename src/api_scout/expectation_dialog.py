"""One modal teaching view. Session owns transport, Report owns verdicts."""
from time import monotonic
import tkinter as tk
from tkinter import ttk

from .editor import dialog_body
from .evidence import Report, Trace
from .expectation import Review, ROUTE, SOURCES
from .local_demo import Session


class Guide:
    def __init__(self, root, english, pro):
        self.tr = lambda zh, en: en if english else zh
        self.win = tk.Toplevel(root)
        self.win.transient(root)
        self.win.title(self.tr("五步预期练习", "Expectation guide"))
        body = dialog_body(self.win, 890, 730)
        self.page = ttk.Frame(body)
        self.page.pack(fill="x")
        self.model = Review()
        self.session = Session()
        self.sources = {
            key: (key + " · " + en if english else zh + (" · " + key if pro else ""))
            for key, zh, en in (
                ("DOCUMENTED", "文档规定", "rule card"),
                ("HUMAN_CONFIRMED", "人工假设", "assumption"),
                ("UNKNOWN", "待确认", "unsure"),
                ("CONFLICT", "冲突", "disagreement"))}
        self.body = body
        self.wrap = 560
        body.adapt_width = self.resize
        self.bar = ttk.Frame(body)
        self.bar.pack(fill="x")
        self.counter = ttk.Label(self.bar)
        self.counter.pack(anchor="w")
        self.toggle = ttk.Button(self.bar, command=lambda: self.fold(not self.expanded))
        self.toggle.pack(side="left")
        ttk.Button(self.bar, text=self.tr("清空本窗口报告", "Clear window report"), command=self.clear).pack(side="left")
        self.details = ttk.Frame(body)
        self.report = Report(self.details, english, pro, "A", self.clear)
        # Only this instance: the viewport scrolls all rows together.
        tree = self.report.list
        self.frame = tree.master
        for bar in self.frame.grid_slaves(column=1):
            bar.grid_remove()
        for child in self.details.winfo_children():
            if isinstance(child, tk.Widget) and child.winfo_class() == "TButton":
                child.pack_forget()
        tree.configure(yscrollcommand="", takefocus=False)
        self.wheel(tree)
        self.closed = False
        self.serial = 0
        self.timer = self.owner = None
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.close)
        self.home()
        try:
            self.win.wait_visibility()
            if not self.closed:
                self.win.grab_set()
        except tk.TclError:
            self.close()

    def wheel(self, widget):
        def move(event):
            if not self.closed:
                self.body.master.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

        widget.bind("<MouseWheel>", move)

    def resize(self, width):
        self.wrap = max(210, width - 56)
        for label in self.labels:
            label.configure(wraplength=self.wrap)
        self.counter.configure(wraplength=self.wrap)
        self.report.caption.configure(wraplength=self.wrap)
        self.frame.configure(width=self.wrap)

    def fold(self, expanded):
        if self.closed:
            return
        self.expanded = expanded
        n = len(self.report.rows)
        msg = self.tr("本窗口记录", "Window records") + f" {n}/20"
        if n >= 20:
            msg += self.tr(" · 已满，须先清空才能准备", " · Full. Clear before preparing.")
        self.counter.configure(text=msg)
        if expanded:
            self.toggle.configure(text=self.tr("收起明细", "Hide details"))
            self.report.list.configure(height=max(1, len(self.report.list.get_children())))
            self.report.list.yview_moveto(0)
            self.details.pack(fill="x")
            self.win.after_idle(self.fit_details)
        else:
            self.toggle.configure(text=self.tr("展开明细", "Show details"))
            self.details.pack_forget()

    def fit_details(self):
        if not self.closed and self.expanded:
            height = self.report.list.winfo_reqheight()
            for bar in self.frame.grid_slaves(row=1):
                height += bar.winfo_reqheight()
            self.frame.configure(height=height + 8)

    def stop(self):
        self.model.reset()
        self.session.cancel()
        self.owner = self.report.owner = None
        if self.timer is not None:
            try:
                self.win.after_cancel(self.timer)
            except tk.TclError:
                # A destroyed widget cannot own a late report. Owner already revoked.
                pass
            self.timer = None

    def close(self, event=None):
        if self.closed or event is not None and event.widget is not self.win:
            return
        self.closed = True
        self.stop()
        if event is None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass

    def clear(self):
        self.stop()
        self.report.reset()
        self.home()

    def text(self, zh, en):
        label = ttk.Label(self.page, text=self.tr(zh, en), font=("TkDefaultFont", 11), wraplength=self.wrap, justify="left")
        self.labels.append(label)
        label.pack(anchor="w", pady=3)
        return label

    def button(self, zh, en, action):
        generation = self.generation

        def invoke():
            if not self.closed and generation is self.generation:
                action()

        widget = ttk.Button(self.page, text=self.tr(zh, en), command=invoke, padding=(12, 9))
        widget.pack(anchor="w", pady=2)
        return widget

    def screen(self, step, zh, en):
        self.generation = object()
        for child in self.page.winfo_children():
            child.destroy()
        self.labels = []
        self.fold(step == 5)
        self.body.master.yview_moveto(0)
        prefix = f"{step}/5   "
        self.text(prefix + zh, prefix + en).configure(font=("TkDefaultFont", 16, "bold"))
        self.text("仅合成练习 · " + ROUTE + " · 本机 127.0.0.1",
                  "Synthetic only · " + ROUTE + " · local 127.0.0.1")

    def home(self):
        self.stop()
        self.screen(1, "理解接口", "Understand the request")
        self.text("GET 读取练习商品列表。HTTP 状态说明请求结果，正文结构还要另查。",
                  "GET reads a practice item list. Check the HTTP status and body shape separately.")
        self.button("A2 · 按规则检查", "A2 · Check the rule", lambda: self.rules("A2"))
        self.button("A1 · 故意错误的假设", "A1 · Deliberately wrong assumption", lambda: self.rules("A1"))

    def rules(self, case):
        self.stop()
        self.case = case
        self.screen(2, case + " · 找依据", case + " · Find the basis")
        self.text("S1-v1 合成卡   #1 HTTP 200   #2 data 为数组 array。条数、精确值、价格和库存均 UNKNOWN。",
                  "Synthetic S1-v1   #1 HTTP 200   #2 data is an array. Count, exact values, prices and stock are UNKNOWN.")
        if case == "A1":
            self.text("仅此反例可为 data 选人工假设 object，与 #2 冲突。HTTP 仍须依据 #1。",
                      "Only this demo allows a human object assumption against #2. HTTP must still use #1.")
        self.values = {}
        self.field("http_source", "HTTP #1", SOURCES)
        self.field("data_source", "data #2", SOURCES)
        self.note = self.text("", "")
        self.next_step = self.button("填写预期", "Set expectations", self.edit)
        self.explain_sources()
        self.button("返回选题", "Change exercise", self.home)

    def issues(self):
        messages = []
        for key, label in (("http_source", "HTTP #1"), ("data_source", "data #2")):
            value = self.values.get(key)
            expected = "HUMAN_CONFIRMED" if self.case == "A1" and key == "data_source" else "DOCUMENTED"
            if value is None:
                messages.append(self.tr(f"尚未选择 {label} 依据", f"Choose a basis for {label}"))
            elif value != expected:
                choice, need = self.sources[value], self.sources[expected]
                messages.append(self.tr(f"{label} {choice}：不可审核或发送。请核实，需{need}。",
                                        f"{label} {choice}: no review or send. Check against {need}."))
        return messages

    def explain_sources(self):
        complete = all(k in self.values for k in ("http_source", "data_source"))
        self.next_step.configure(state="normal" if complete else "disabled")
        self.note.configure(text="\n".join(self.issues()) or self.tr(
            "已选两项依据，下一步仍需填写和审核。", "Both bases selected. Set and review the checks next."))
        return complete

    def field(self, key, label, options):
        row = ttk.Frame(self.page)
        row.pack(anchor="w")
        ttk.Label(row, text=label, width=15).pack(side="left")
        labels = {self.sources.get(value, value): value for value in options}
        box = ttk.Combobox(row, state="readonly", width=32, values=tuple(labels), exportselection=False)
        self.wheel(box)
        box.pack(side="left")
        generation = self.generation

        def choose(_):
            if not self.closed and generation is self.generation:
                self.model.reset()
                self.values.pop(key, None)
                if box.get() in labels:
                    self.values[key] = labels[box.get()]
                if key in ("shape", "status"):
                    self.validate()
                else:
                    self.explain_sources()

        box.bind("<<ComboboxSelected>>", choose)

    def edit(self):
        self.stop()
        if not all(k in self.values for k in ("http_source", "data_source")):
            return
        self.values = {k: self.values[k] for k in ("http_source", "data_source")}
        self.screen(3, "填写并人工审核", "Set and review")
        self.basis()
        self.field("status", "HTTP #1", ("200",))
        self.field("shape", "data #2", ("array", "object"))
        self.note = self.text("", "")
        self.approve = self.button("我已核对两项依据和预期（不发送）", "I reviewed both checks (no send)", self.review)
        self.button("返回依据", "Back to rules", lambda: self.rules(self.case))
        self.validate()

    def basis(self):
        v = self.values
        s = f"{self.case} · S1-v1  #1 {self.sources[v['http_source']]}  #2 {self.sources[v['data_source']]}"
        self.text(s, s)

    def validate(self):
        self.model.edit(exercise=self.case, **self.values)
        draft = self.model.draft
        self.approve.configure(state="normal" if draft.ready else "disabled")
        if draft.ready and draft.conflict:
            msg = self.tr("CONFLICT · 仅 A1 人工错误假设，违反 #2", "CONFLICT · A1 deliberate assumption contradicts #2")
        elif draft.ready:
            msg = self.tr("与合成卡一致，请说明理由再审核。", "Matches the card. Explain why before review.")
        else:
            reasons = self.issues()
            if not draft.status:
                reasons.append(self.tr("请选择 HTTP 状态。", "Choose an HTTP status."))
            if not draft.shape:
                reasons.append(self.tr("请选择 data 类型。", "Choose the data shape."))
            elif self.case == "A2" and draft.shape != "array":
                reasons.append(self.tr("与 #2 冲突，请回看数组规则。", "CONFLICT with #2. Check the array rule."))
            elif self.case == "A1" and draft.shape != "object":
                reasons.append(self.tr("反例须明确选 object，或返回选 A2。", "Choose object for the mistake or return to A2."))
            msg = "\n".join(reasons) + " · NOT_RUN"
        self.note.configure(text=msg + self.tr(" · 未审核", " · Unreviewed"))

    def review(self):
        self.model.approve()
        self.serial += 1
        self.screen(4, "已审核，尚未许可 · NOT_RUN", "Reviewed, no permission yet · NOT_RUN")
        self.summary()
        self.button("准备一次合成请求", "Prepare one synthetic request", self.prepare)
        self.button("返回编辑", "Edit again", self.edit)
        self.button("取消", "Cancel", self.home)

    def summary(self):
        self.basis()
        tag = f"S1-v1 · {self.case} · R{self.serial}"
        self.text("审核 " + tag, "Review " + tag)
        line = "HTTP 200 · data " + self.values["shape"] + (" · CONFLICT" if self.case == "A1" else "")
        self.text(line, line)

    def prepare(self):
        if not self.report.count():
            self.home()
            return
        args = self.model.reviewed.selection()
        self.session = Session()
        self.ticket = self.model.prepare(monotonic())
        self.owner = self.session.preview(*args)
        self.trace = Trace()
        self.report.begin(self.owner, self.report._cases.index((ROUTE, "", 200, "data", args[2])))
        self.screen(4, "待确认 · 30 秒内仅一次 · NOT_RUN", "Awaiting confirmation · once within 30 s · NOT_RUN")
        self.summary()
        self.button("确认发送一次", "Confirm one send", self.execute)
        self.button("返回编辑", "Edit again", self.edit)
        self.button("取消", "Cancel", self.cancel)
        self.later(30000, self.expire)

    def later(self, delay, action):
        owner = self.owner

        def wake():
            if not self.closed and owner is not None and owner is self.owner:
                action()

        self.timer = self.win.after(delay, wake)

    def expire(self):
        self.timer = None
        self.trace.timeout = True
        self.finish("blocked")

    def execute(self):
        self.win.after_cancel(self.timer)
        self.timer = None
        self.trace.timeout = monotonic() >= self.model.deadline
        args = self.model.consume(self.ticket, monotonic())
        if not args or not self.session.confirm(self.owner, True, *args):
            self.finish("blocked")
            return
        self.cancel_requested = False
        self.screen(4, "验证中", "Checking")
        self.button("取消", "Cancel", self.cancel)
        self.poll()

    def cancel(self):
        if self.session.thread:
            self.cancel_requested = True
            if self.session.thread.is_alive():
                self.session.cancel()
                self.screen(4, "已请求取消，等待实际结果", "Cancellation requested. Waiting for outcome.")
            else:
                self.screen(4, "已结束，正在读取结果", "Already finished. Reading outcome.")
            self.text("取消未命中时保留实际结果。", "A completed result stands if cancellation missed.")
        elif monotonic() >= self.model.deadline:
            self.win.after_cancel(self.timer)
            self.expire()
        else:
            self.finish("cancel")

    def poll(self, remaining=120):
        self.timer = None
        if self.session.poll() is None:
            if remaining:
                self.later(25, lambda: self.poll(remaining - 1))
            else:
                self.finish("blocked", None)
            return
        missed = self.cancel_requested and not self.session.cancelled
        self.finish("cancel" if self.session.cancelled else "done", self.session.stop.trace)
        if missed:
            self.text("取消未命中，保留实际结果。", "Cancellation missed. Actual outcome retained.")

    def finish(self, end, *trace):
        verdict = self.report.finish(self.owner, trace[0] if trace else self.trace, end)
        if verdict is None:
            self.home()
            return
        basis = "HUMAN_CONFIRMED · CONFLICT" if self.case == "A1" else "DOCUMENTED"
        self.report.list.insert("", "end", text=(
            f"S1-v1 · {self.case} · R{self.serial} · #1 DOCUMENTED · #2 {basis}"))
        self.stop()
        self.screen(5, "解释结果", "Explain the result")
        self.text(verdict, verdict).configure(font=("TkDefaultFont", 16, "bold"))
        row = self.report.rows[-1]
        for name, expected, actual in (("HTTP", 200, row.code), ("data", self.values["shape"], row.shape)):
            if verdict not in ("PASS", "FAIL"):
                match = self.tr("未判定", "Not assessed")
            elif expected == actual:
                match = self.tr("匹配", "Match")
            else:
                match = self.tr("不匹配", "Mismatch")
            self.text(f"{name}   预期 {expected}   实际 {actual or '—'}   {match}",
                      f"{name}   Expected {expected}   Actual {actual or '—'}   {match}")
        self.basis()
        self.text(f"人工审核 R{self.serial} · 条数与库存未规定", f"Reviewed R{self.serial} · Count and stock unknown")
        if self.case == "A1":
            self.text("故意错误假设 · 与 #2 冲突", "Deliberate assumption · CONFLICT with #2")
        if verdict == "PASS":
            self.text("只有两项匹配，无法判断条数或库存是否合理。",
                      "Only these checks matched. Count and stock remain unknown.")
        elif verdict == "FAIL":
            self.text("HTTP 正确也可能结构不符。练习假设不代表后端缺陷，回看 #2 并重新审核。",
                      "HTTP can match while shape differs. This does not prove a backend defect. Revisit #2 and review again.")
        else:
            self.text("未完成，不能判定业务结果。", "Incomplete. No business verdict.")
        self.button("返回规则，重新审核", "Review again from the rules", lambda: self.rules(self.case))
        self.button("重新选题", "Change exercise", self.home)
