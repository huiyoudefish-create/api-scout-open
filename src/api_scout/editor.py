"""Modal draft editor, deliberately separate from the review session."""
from . import projects as p, i18n
from .simulation import Run


def awareness(user):
    import ctypes
    try:
        context = user.GetThreadDpiAwarenessContext
        context.restype = ctypes.c_void_p
        value = user.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(context()))
        return {0: "unaware", 1: "system", 2: "per-monitor"}.get(value, "unknown")
    except (AttributeError, OSError):
        return "unknown"


def prepare_dpi(user, shcore):
    """Before Tk only. Access denied means a host/manifest already decided."""
    import ctypes
    mode = awareness(user)
    if mode in ("system", "per-monitor"):
        return mode
    try:
        if user.IsProcessDPIAware():
            return mode if mode != "unknown" else "aware"
    except (AttributeError, OSError):
        pass
    try:
        if user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-2)) or ctypes.get_last_error() == 5:
            return awareness(user)
    except (AttributeError, OSError):
        pass
    try:
        if shcore.SetProcessDpiAwareness(1) in (0, -2147024891):
            return awareness(user)
    except (AttributeError, OSError):
        pass
    try:
        user.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass
    return awareness(user)


def start_dpi():
    import sys
    if sys.platform == "win32":
        import ctypes
        try:
            shcore = ctypes.windll.shcore
        except OSError:
            shcore = None
        prepare_dpi(ctypes.WinDLL("user32", use_last_error=True), shcore)


def effective_dpi(window, user):
    import ctypes
    try:
        dpi = user.GetDpiForWindow(ctypes.c_void_p(window.winfo_id()))
        if dpi > 0:
            return dpi
    except (AttributeError, OSError):
        pass
    return round(window.winfo_fpixels("1i"))


def scale_of(window):
    # Tk already scales point fonts. Convert only pixel dimensions.
    try:
        dpi = window.winfo_toplevel().winfo_fpixels("1i")
    except AttributeError:
        return 1.0
    return round(dpi) / 96 if isinstance(dpi, (float, int)) and dpi >= 1 else 1.0


def workbench_layout(width, rail, scale):
    available = max(round(320 * scale), width - rail - round(88 * scale))
    return available, available < round(780 * scale)


def bounds(area, size, scale=1):
    left, top, right, bottom = area
    w = min(round(size[0] * scale), max(1, right - left - round(40 * scale)))
    h = min(round(size[1] * scale), max(1, bottom - top - round(100 * scale)))
    return w, h, left + (right - left - w) // 2, top + (bottom - top - h) // 2


def apply_dpi(root, user):
    root.dpi_mode = awareness(user)
    root.effective_dpi = effective_dpi(root, user)
    if abs(root.winfo_fpixels("1i") - root.effective_dpi) > 1:
        root.tk.call("tk", "scaling", root.effective_dpi / 72)


def dialog_body(window, width, height):
    # Embedded/non-Tk clients supply their own container.
    return viewport(window, width, height) if isinstance(getattr(window, "_w", None), str) else window


def viewport(window, width, height):
    import sys
    import tkinter as tk
    from tkinter import ttk
    scale = scale_of(window)
    area = (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
    if sys.platform == "win32":
        import ctypes
        from ctypes.wintypes import RECT
        rect = RECT()
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
            area = rect.left, rect.top, rect.right, rect.bottom
    w, h, x, y = bounds(area, (width, height), scale)
    window.minsize(min(640, w), min(400, h))
    window.geometry(f"{w}x{h}+{x}+{y}")
    canvas = tk.Canvas(window, highlightthickness=0)
    vertical = ttk.Scrollbar(window, command=canvas.yview)
    horizontal = ttk.Scrollbar(window, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    horizontal.pack(side="bottom", fill="x")
    vertical.pack(side="right", fill="y")
    canvas.pack(fill="both", expand=True)
    body = ttk.Frame(canvas)
    item = canvas.create_window(0, 0, window=body, anchor="nw")

    def fit(event):
        if event is not None and event.widget == canvas:
            adapt = getattr(body, "adapt_width", None)
            if adapt:
                adapt(canvas.winfo_width())
        a = max(body.winfo_reqwidth(), canvas.winfo_width())
        b = max(body.winfo_reqheight(), canvas.winfo_height())
        canvas.itemconfigure(item, width=a, height=b)
        canvas.configure(scrollregion=(0, 0, a, b))

    def reveal(event):
        widget = event.widget
        if widget.winfo_toplevel() != window or widget == window:
            return
        for axis, length in (("x", "width"), ("y", "height")):
            start = getattr(widget, "winfo_root" + axis)() - getattr(body, "winfo_root" + axis)()
            span = getattr(canvas, "winfo_" + length)()
            end = start + min(span, getattr(widget, "winfo_" + length)())
            offset = getattr(canvas, "canvas" + axis)(0)
            if start < offset or end > offset + span:
                target = start if start < offset else end - span
                extent = getattr(body, "winfo_" + length)()
                if extent > 0 and span > 0:
                    getattr(canvas, axis + "view_moveto")(max(0, min(target, extent - span)) / extent)

    # A fixed canvas item can mask a new requested size when tabs change.
    # Coalesce child layout events, including newly mapped dialog controls.
    pending = False

    def refresh():
        nonlocal pending
        pending = False
        fit(None)

    def schedule(event):
        nonlocal pending
        if not pending and event.widget.winfo_toplevel() == window:
            pending = True
            canvas.after_idle(refresh)

    for sequence in ("<Map>", "<Configure>"):
        window.bind(sequence, schedule, add="+")

    def wheel(event):
        if event.widget.winfo_toplevel() != window or event.widget.winfo_class() in (
                "Text", "Treeview", "TCombobox", "TScrollbar"):
            return
        scroll = canvas.xview_scroll if event.state & 1 else canvas.yview_scroll
        scroll(-1 if event.delta > 0 else 1, "units")

    window.bind("<MouseWheel>", wheel, add="+")
    body.bind("<Configure>", fit)
    canvas.after_idle(fit, None)
    canvas.bind("<Configure>", fit)
    window.bind("<FocusIn>", reveal, add="+")
    return body


def summary(row, language=i18n.ZH):
    if language == i18n.EN:
        us = row["elapsed_us"]
        duration = f"{us / 1000000:.3f} s" if us >= 1000000 else f"{us / 1000:.3f} ms"
        status = {"PASS": "Pass", "FAIL": "Fail", "TIMEOUT": "Timeout", "CANCELLED": "Cancelled"}[row["state"]]
        http = row["http"]
        lines = [f"{status} · Local synthetic · {duration}",
                 f"HTTP expected {http['expected']} · actual {http['actual'] or 'not obtained'}",
                 f"Project {row['project_id']} · Case {row['case_id']}",
                 f"{row['started_utc']} · {row['method']} {row['path']}",
                 f"Report {row['run_id']}"]
        types = {int: "integer", float: "decimal", bool: "boolean", str: "string",
                 list: "array", dict: "object", type(None): "null"}
        for check in row["checks"]:
            op, wanted = next(iter(check["expected"].items()))
            expect = {"exists": "exists", "equals": "equals " + p.dump(wanted),
                      "type": "type " + str(wanted)}[op]
            actual = "not checked" if check["present"] is None else "missing"
            if check["present"]:
                value = check["actual"]
                actual = types[type(value)] + " " + p.dump(value)
            mark = {True: "Pass", False: "Fail", None: "Skipped"}[check["passed"]]
            lines.append(f"{mark} · {check['field']} expected {expect} · actual {actual}")
        return "\n".join(lines)
    from .generic_reports import LABEL
    us = row["elapsed_us"]
    duration = f"{us / 1000000:.3f} 秒" if us >= 1000000 else f"{us / 1000:.3f} 毫秒"
    http = row["http"]
    lines = [f"{LABEL[row['state']]} · 本机合成 · {duration}",
             f"HTTP 预期 {http['expected']} · 实际 {http['actual'] or '未取得'}",
             f"项目 {row['project_id']} · 用例 {row['case_id']}",
             f"{row['started_utc']} · {row['method']} {row['path']}",
             f"报告 {row['run_id']}"]
    types = {int: "整数", float: "小数", bool: "布尔值", str: "文本",
             list: "数组", dict: "对象", type(None): "空值"}
    for check in row["checks"]:
        op, wanted = next(iter(check["expected"].items()))
        expect = {"exists": "存在", "equals": "值为 " + p.dump(wanted),
                  "type": "类型为 " + str(wanted)}[op]
        actual = "未检查" if check["present"] is None else "缺失"
        if check["present"]:
            value = check["actual"]
            actual = types[type(value)] + " " + p.dump(value)
        mark = {True: "通过", False: "失败", None: "跳过"}[check["passed"]]
        lines.append(f"{mark} · {check['field']} 预期{expect} · 实际{actual}")
    return "\n".join(lines)


class ResultView(Run):
    raw = None

    def display(self, text):
        import json
        self.raw = None
        title = "当前草稿 · 预览与执行状态"
        if isinstance(text, tuple):
            original, self.raw = text
            row = json.loads(self.raw)
            warning = original.split("\n", 1)[0] if original.startswith("保存未核实") else ""
            source = "历史报告 · 独立于上方草稿" if self.editor.reading else "本次结果"
            title = f"{source} · 只读 · {warning}"
            text = (warning + "\n" if warning else "") + summary(row, self.editor.language), self.raw
        self.editor.heading.configure(text=self.editor.tr(title))
        self.editor.copy.configure(state="normal" if self.raw else "disabled")
        if not self.editor.reading:
            self.editor.history.set("")
        super().display(text)


    def render(self, text):
        # Raw JSON is evidence, never translate its keys or values.
        if self.editor.language == i18n.EN and text != self.raw:
            text = i18n.synthetic_preview(text, self.editor.language)
        super().render(text)


class Editor:
    def tr(self, value):
        return i18n.text(value, self.language)

    def __init__(self, root, language=i18n.ZH):
        import tkinter as tk
        from tkinter import ttk, messagebox
        self.language = language
        messagebox = i18n.Dialogs(messagebox, language)

        try:
            self.docs = p.projects()
        except Exception:
            messagebox.showerror("无法打开项目", "请离线核查 data/projects 内容、未完成写入及权限。",
                                 parent=root)
            return
        self.box = messagebox
        win = self.win = tk.Toplevel(root)
        win.title(self.tr("通用测试项目  ·  草稿与本机合成验证"))
        win.transient(root)
        win = viewport(self.win, 1050, 800)
        win.columnconfigure(1, weight=1)

        def adapt(width):
            for label in win.grid_slaves():
                if label.winfo_class() == "TLabel" and int(label.grid_info()["columnspan"]) > 1:
                    reserve = 0 if int(label.grid_info()["columnspan"]) == 3 else 240
                    label.configure(wraplength=max(240, width - round((reserve + 40) * scale_of(win))))
        win.adapt_width = adapt
        ttk.Label(win, text=self.tr("① 选择 / 编辑用例 → ② 保存 → ③ 预览 → ④ 确认执行 → ⑤ 查看历史\n仅限虚构数据，明文保存在本副本。请勿填写个人信息、账号或令牌。重置保留项目及通用报告。"),
                  foreground="#a73528").grid(row=0, columnspan=3, sticky="w")

        def button(row, label, action):
            widget = ttk.Button(win, text=self.tr(label), command=action, takefocus=True)
            widget.grid(row=row, column=2, sticky="ew")
            return widget

        def select(row, action):
            combo = ttk.Combobox(win, state="readonly", width=40)
            combo.grid(row=row, column=1, sticky="ew")
            combo.bind("<<ComboboxSelected>>", action)
            return combo

        self.project = select(1, self.open_project)
        self.case = select(2, self.open_case)
        button(1, "新建项目", lambda: self.show(None, None))
        button(2, "新建用例", lambda: self.show(self.doc, None))
        self.fields = []
        for row, label in enumerate(("选择项目", "选择用例", "项目名称", "用例名称", "方法", "相对路径",
                                     "查询 JSON", "预期 HTTP 状态", "断言 JSON"), 1):
            ttk.Label(win, text=self.tr(label)).grid(row=row, column=0, sticky="w")
            if row >= 3:
                field = tk.StringVar(win)
                self.fields.append(field)
                widget = (ttk.Combobox(win, values=p.METHODS, state="readonly", textvariable=field)
                          if row == 5 else ttk.Entry(win, textvariable=field, width=52))
                widget.grid(row=row, column=1, sticky="ew", pady=2)
        for index, label in enumerate(("填入库存示例", "填入图书示例", "填入座位示例", "填入超时示例")):
            button(4 + index, label, lambda i=index: self.example(i))
        ttk.Label(win, text=self.tr('无查询填 {}。断言示例  {"id":{"exists":true},"item.count":{"equals":0}}\n'
                  '类型示例  {"ok":{"type":"boolean"}}  ·  仅描述预期，未验证业务。切换会放弃未保存输入。')
                  ).grid(row=10, columnspan=3, sticky="w")
        self.note = ttk.Label(win, foreground="#155b91")
        self.note.grid(row=11, columnspan=2, sticky="w")
        button(11, "保存草稿", self.save)
        button(12, "复制此用例到新项目", lambda: self.save(True))
        from tkinter.scrolledtext import ScrolledText
        ttk.Label(win, text=self.tr("单用例 JSON 合同（16 KiB）· 导出会替换下框内容，粘贴后请先预览。")).grid(
            row=12, columnspan=2, sticky="w")
        self.exchange = ScrolledText(win, height=4, width=48, wrap="char")
        self.exchange.grid(row=13, rowspan=2, columnspan=2, sticky="nsew")
        button(13, "导出当前用例 JSON", self.export_contract)
        button(14, "预览粘贴合同", self.preview_contract)
        output = ScrolledText(win, height=8, width=52, wrap="char")
        output.configure(takefocus=True)
        output.grid(row=16, rowspan=3, columnspan=2, sticky="nsew")
        win.rowconfigure(16, weight=1)
        self.heading = ttk.Label(win, foreground="#155b91", wraplength=620)
        self.heading.grid(row=15, columnspan=2, sticky="w")
        self.reading = False
        self.copy = button(15, "复制只读报告 JSON", self.copy_report)
        self.run = ResultView(self, output)
        button(16, "预览本机合成请求", self.run.preview)
        button(17, "确认执行此条", self.run.confirm)
        button(18, "取消 / 清空结果", self.run.cancel)
        button(20, "结果切换 文本 / JSON", self.run.toggle)
        self.history = select(19, self.open_report)
        ttk.Label(win, text=self.tr("⑤ 历史报告")).grid(row=19, column=0)
        button(19, "刷新报告列表", self.refresh_reports)
        for field in self.fields:
            field.trace_add("write", self.edited)
        self.win.protocol("WM_DELETE_WINDOW", lambda: (self.run.reset(), self.win.destroy()))
        self.show(None, None)
        self.win.grab_set()
        self.project.focus_set()

    def example(self, index):
        name, *values = p.EXAMPLES[index]
        self.show(self.doc, None, (self.tr(name), *values))

    def edited(self, *_):
        self.run.reset()
        self.note.configure(text=self.tr("草稿已编辑 · 请保存后重新预览"))

    def copy_report(self):
        if self.run.raw:
            try:
                self.win.clipboard_clear()
                self.win.clipboard_append(self.run.raw)
            except Exception:
                self.box.showerror("复制失败", "请检查剪贴板。", parent=self.win)

    def refresh_reports(self):
        from .generic_reports import history
        if self.run.timer is not None:
            return
        self.run.reset()
        self.history.set("")
        self.history.configure(values=())
        self.records = []
        try:
            p.check(self.doc)
            self.records = history(self.doc["id"])
            self.history.configure(values=[
                f"{r['started_utc']} {r['state']} {r['run_id']}" for r in self.records])
            self.run.display("请选择报告，可切换文本 / JSON。" if self.records else "本项目暂无报告。")
        except Exception:
            self.run.display("请选择已保存项目，或离线核查 generic_reports 文件、权限及 256 条上限。")

    def open_report(self, event):
        from .generic_reports import history, views
        if self.run.timer is not None:
            return
        index = self.history.current()
        self.run.reset()
        try:
            if index >= 0:
                self.history.current(index)
            p.check(index >= 0)
            chosen = self.records[index]
            rows = history(self.doc["id"])
            p.check(any(p.dump(row) == p.dump(chosen) for row in rows))
            self.reading = True
            try:
                self.run.display(views(chosen))
            finally:
                self.reading = False
            self.run.output.focus_set()
        except Exception:
            self.run.display("报告已变化或不可读，请核查后刷新。")

    def show(self, doc, key, values=None):
        if doc is None or doc.get("id") != (getattr(self, "doc", None) or {}).get("id"):
            self.exchange.delete("1.0", "end")
        self.records = []
        self.history.configure(values=())
        self.history.set("")
        self.doc, self.key = doc, key
        self.project.configure(values=[f"{d['id'][:8]} · {d['name']} · {d['id'][8:]}" for d in self.docs])
        self.project.set(self.tr("新项目"))
        cases = {}
        if doc:
            self.project.current(self.docs.index(doc))
            cases = doc["cases"]
        self.case.configure(values=[f"{k[:8]} · {c['name']} · {k[8:]}" for k, c in cases.items()])
        self.case.set(self.tr("新用例"))
        if key:
            self.case.current(list(cases).index(key))
            c = cases[key]
            values = (c["name"], c["method"], c["path"], p.dump(c["query"]),
                      str(c["status"]), p.dump(c["rules"]))
        values = values or ("", "", "", "{}", "", "{}")
        for field, value in zip(self.fields, (doc["name"] if doc else "", *values)):
            field.set(value)
        self.note.configure(text=self.tr("草稿 · 仅下方合成验证区显示执行结果"))

    def open_project(self, event):
        doc = self.docs[self.project.current()]
        self.show(doc, next(iter(doc["cases"])))

    def open_case(self, event):
        self.show(self.doc, list(self.doc["cases"])[self.case.current()])

    def save(self, copy=False):
        title, *inputs = [field.get() for field in self.fields]
        try:
            p.name(title)
            case = p.form(*inputs)
            if self.doc and not copy and (self.key or title != self.doc["name"]):
                if not self.box.askokcancel("保存修改", "确认更新所选项目及当前用例草稿？",
                                            parent=self.win, default="cancel"):
                    return
            doc, key = p.save(None if copy else self.doc, title, None if copy else self.key, case)
            self.docs = p.projects()
            self.show(doc, key)
            self.note.configure(text=self.tr("已保存 · 可预览本机合成请求"))
        except p.Invalid as exc:
            self.box.showerror("请核对", str(exc), parent=self.win)
        except Exception:
            self.note.configure(text=self.tr("保存未核实 · 请离线核查，勿覆盖"))
            self.box.showerror("保存未核实", "请核对 data/projects 文件、未完成写入及权限。请勿覆盖。",
                               parent=self.win)

    def export_contract(self):
        title, *inputs = [field.get() for field in self.fields]
        try:
            raw = p.dump(dict(schema="case-v1", project=p.name(title), case=p.form(*inputs)))
        except p.Invalid as exc:
            self.box.showerror("请核对", str(exc), parent=self.win)
            return
        self.exchange.delete("1.0", "end")
        self.exchange.insert("1.0", raw)
        self.exchange.tag_add("sel", "1.0", "end-1c")
        self.exchange.focus_set()
        self.note.configure(text=self.tr("已选中合同，可按 Ctrl+C 复制 · 尚未执行"))

    def preview_contract(self):
        try:
            p.check(self.exchange.compare("end-1c", "<=", "1.0 + 16384 chars"), "合同超过 16 KiB。")
            title, case = p.contract(self.exchange.get("1.0", "end-1c"))
        except p.Invalid as exc:
            self.box.showerror("合同未导入", str(exc), parent=self.win)
            return
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText

        dialog = tk.Toplevel(self.win)
        dialog.title(self.tr("预览单用例合同 · 尚未执行"))
        dialog.transient(self.win)
        body = viewport(dialog, 780, 510)
        ttk.Label(body, text=self.tr("确认后创建独立的新项目，当前未保存的表单将被替换。")).pack()
        view = ScrolledText(body, width=66, height=15, wrap="char")
        view.pack(fill="both", expand=True)
        view.insert("1.0", f"{self.tr('项目')}  {title}\n{self.tr('用例')}  {case['name']}\n{case['method']}  {case['path']}\n"
                    f"{self.tr('查询')}  {p.dump(case['query'])}\n{self.tr('预期 HTTP')}  {case['status']}\n{self.tr('断言')}  {p.dump(case['rules'])}")
        view.configure(state="disabled")

        def cancel():
            dialog.destroy()
            self.win.grab_set()

        def confirm():
            cancel()
            try:
                doc, key = p.save(None, title, None, case)
                self.docs = p.projects()
                self.show(doc, key)
                self.note.configure(text=self.tr("已导入新项目 · 草稿 / 尚未执行"))
            except p.Invalid as exc:
                self.box.showerror("请核对", str(exc), parent=self.win)
            except Exception:
                self.box.showerror("导入未核实", "请离线核查 data/projects 内容及权限。", parent=self.win)

        ttk.Button(body, text=self.tr("取消导入"), command=cancel).pack(side="left")
        ttk.Button(body, text=self.tr("确认导入新项目"), command=confirm).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.grab_set()
