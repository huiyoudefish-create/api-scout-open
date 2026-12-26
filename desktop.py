"""API Scout local desktop entry point. Run from the checkout root."""
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, Thread

if __name__ == "__main__" and not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from api_scout import display
from api_scout import editor, i18n
from api_scout import workbench as core


class Window:
    def __init__(self, root, language=i18n.ZH):
        from tkinter import font, ttk
        from tkinter.scrolledtext import ScrolledText

        self.root = root
        self.language = language
        self.static_labels = []
        self.tab_labels = []
        self.notice_value = ('', False)
        self.state_value = ''
        self.session = core.Session()
        self.job = None
        self.closing = False
        self.events = Queue()
        self.stop = Event()
        root.title(self.tr("API Scout   /   本地工作台"))
        body = editor.viewport(root, 1060, 730)
        root.configure(bg="#f1f5fa")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background="#f1f5fa", foreground="#18344b", padding=5)
        table_font = font.Font(root=root, font=style.lookup("Treeview", "font") or "TkDefaultFont")
        row_height = max(30, table_font.metrics("linespace") + 8)
        style.configure("Treeview", rowheight=row_height, padding=0)
        # Keep the former 7 x 20 px body budget so details fit at 900 x 580.
        self.visible_rows = max(1, 140 // row_height)
        style.configure("TButton", background="#dbeafe", padding=8)
        style.map("TNotebook.Tab", background=[("selected", "#ffffff")],
                  foreground=[("selected", "#075bb5")])
        self.pro = False
        self.pages = {}
        self.tables = []
        self.headers = []
        self.frames = []
        self.last_error = None
        top = ttk.Frame(body)
        top.pack(fill="x")
        self.mode = ttk.Button(top, command=lambda: self.guard(self.toggle))
        self.mode.pack(side="right", padx=18)
        self.mode.configure(text=self.tr("新手模式   ·   切换到专业模式"))
        projects = ttk.Button(top, text=self.tr("通用测试项目 / 新建用例"), command=lambda: self.guard(
            lambda: editor.Editor(root, self.language)))
        self.static_labels.append((projects, "通用测试项目 / 新建用例"))
        projects.pack(side="right")
        heading = ttk.Label(top, font=("TkDefaultFont", 17, "bold"))
        self.label(heading, "API Scout  ·  合成工作台")
        heading.pack(side="left", padx=18)
        self.language_button = ttk.Button(body, text="中文 / English", command=self.toggle_language)
        self.language_button.pack(anchor="e", padx=18)
        self.state = ttk.Label(body, foreground="#126459", wraplength=830)
        self.state.pack(anchor="w", padx=18)
        self.tabs = ttk.Notebook(body)
        self.panels = []
        self.buttons = []
        manage = ttk.Button(top, text=self.tr("历史与重置"), command=lambda: self.guard(self.manage))
        self.static_labels.append((manage, "历史与重置"))
        manage.pack(side="right")
        self.buttons.extend((manage, projects))
        bars = []
        for title in ("01    导入样本", "02    接口目录", "03    人工审核", "04    执行", "05    报告"):
            page = ttk.Frame(self.tabs)
            self.tabs.add(page, text=self.tr(title))
            self.tab_labels.append((page, title))
            bar = ttk.Frame(page)
            bar.pack(fill="x")
            bars.append(bar)
            header = ttk.Label(page, foreground="#155b91", wraplength=830)
            header.pack(fill="x", padx=8)
            self.headers.append(header)
            frame = ttk.Frame(page)
            self.frames.append(frame)
            table = ttk.Treeview(frame, show="headings", height=self.visible_rows, selectmode="browse")
            vertical = ttk.Scrollbar(frame, command=table.yview)
            horizontal = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
            table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
            horizontal.pack(side="bottom", fill="x")
            vertical.pack(side="right", fill="y")
            table.pack(fill="both", expand=True)
            table.tag_configure("good", foreground="#11614f", background="#e7f6f0")
            table.tag_configure("warn", foreground="#973518", background="#fff1e8")
            self.tables.append(table)
            panel = ScrolledText(page, height=10, relief="flat", padx=18, pady=14, wrap="word",
                                 bg="white", fg="#16364c", spacing2=4, spacing3=3)
            panel.pack(fill="both", expand=True)
            self.panels.append(panel)

        def button(i, label, action):
            widget = ttk.Button(bars[i], text=self.tr(label), command=lambda: self.guard(action))
            self.static_labels.append((widget, label))
            widget.pack(side="left", padx=3)
            self.buttons.append(widget)
            return widget

        button(0, "导入空气站样本", lambda: self.load("air"))
        button(0, "导入缺失样本", lambda: self.load("missing"))
        button(1, "创建 V1 审核单", self.draft)
        self.tables[2].bind("<ButtonRelease-1>", self.pick)
        button(2, "合同", self.contract)
        button(2, "批准合同", lambda: self.change("approve"))
        self.selector = ttk.Combobox(bars[2], state="readonly", width=11)
        self.selector.pack(side="left", padx=4)
        self.selector.bind("<<ComboboxSelected>>", lambda _: self.guard(self.preview))
        button(2, "确认此条", lambda: self.change("confirm"))
        button(2, "模拟建议", self.suggestions)
        button(2, "修订 V2", lambda: self.change("revise"))
        button(2, "错值 V2", lambda: self.change("mismatch"))
        button(3, "执行全部已确认并保存报告", self.start)
        self.cancel_button = button(3, "取消", self.cancel)
        self.cancel_button.state(["disabled"])
        button(4, "刷新历史", self.refresh)
        self.records = ttk.Combobox(bars[4], state="readonly", width=38)
        self.records.pack(side="left")
        self.records.bind("<<ComboboxSelected>>", lambda _: self.guard(self.open_report))
        self.notice = ttk.Label(body, wraplength=830)
        self.notice.pack(side="bottom", fill="x", padx=18, pady=8)
        self.tabs.pack(fill="both", expand=True, padx=16)
        self.reset()
        self.show(4, "刷新历史可读取本机已保存的报告。")
        self.guard(self.refresh)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def tr(self, value):
        return i18n.text(value, self.language)

    def label(self, widget, text):
        self.static_labels.append((widget, text))
        widget.configure(text=self.tr(text))

    def show_state(self, text):
        self.state_value = text
        self.state.configure(text=self.tr(text))

    def toggle_language(self):
        """Repaint cached UI only; do not reload, confirm, execute or save."""
        self.language = i18n.EN if self.language == i18n.ZH else i18n.ZH
        self.root.title(self.tr("API Scout   /   本地工作台"))
        for widget, label in self.static_labels:
            widget.configure(text=self.tr(label))
        for page, title in self.tab_labels:
            self.tabs.tab(page, text=self.tr(title))
        self.mode.configure(text=self.tr("专业模式   ·   切换到新手模式" if self.pro else
                                         "新手模式   ·   切换到专业模式"))
        self.state.configure(text=self.tr(self.state_value))
        message, error = self.notice_value
        self.notice.configure(text=self.tr(message), foreground="#a73528" if error else "#155b91")
        for index in self.pages:
            self.render(index)

    def guard(self, action):
        try:
            action()
        except core.Rejected as exc:
            self.blocked(exc.args[0])
        except OSError:
            self.message("本地读写失败，请检查项目目录、文件和权限。", True)
        except Exception:
            self.message("操作异常，请检查本地数据并重新导入。", True)

    def message(self, text, error=False):
        self.last_error = None
        self.notice_value = (text, error)
        self.notice.configure(text=self.tr(text), foreground="#a73528" if error else "#155b91")

    def blocked(self, code):
        self.message("已拦截 · " + (code if self.pro else display.ERRORS.get(code, "请核对数据，切换专业模式查看原因")), True)
        self.last_error = code

    def toggle(self):
        # Render only cached projections. No callbacks into the controller.
        self.pro = not self.pro
        self.mode.configure(text=self.tr("专业模式   ·   切换到新手模式" if self.pro else "新手模式   ·   切换到专业模式"))
        for index in self.pages:
            self.render(index)
        if self.last_error:
            self.blocked(self.last_error)

    def page(self, index, title, projection, raw):
        columns, rows, details = projection
        self.pages[index] = title, columns, rows, details, raw
        self.render(index)

    def show(self, index, text):
        self.page(index, text, ((), [], ""), None)

    def render(self, index):
        title, columns, rows, details, raw = self.pages[index]
        self.headers[index].configure(text=self.tr(title))
        panel = self.panels[index]
        frame = self.frames[index]
        table = self.tables[index]
        frame.pack_forget()
        if rows and not self.pro:
            frame.pack(before=panel.frame, fill="x")
            for child in table.get_children():
                table.delete(child)
            keys = tuple(f"c{i}" for i in range(len(columns)))
            table.configure(columns=keys, height=min(self.visible_rows, len(rows)))
            for i, (key, name) in enumerate(zip(keys, columns)):
                table.heading(key, text=self.tr(name))
                width = max(105, min(480, max(len(str(self.tr(row[i]))) for row in rows) * (9 if self.language == i18n.EN else 16) + 24))
                table.column(key, width=width, minwidth=width)
            for row in rows:
                tag = ""
                if any(x in row for x in ("失败", "不可执行", "异常", "取消", "跳过", "未绑定", "信息缺失")):
                    tag = "warn"
                elif any(x in row for x in ("通过", "已确认", "可用")):
                    tag = "good"
                item = table.insert("", "end", values=tuple(self.tr(cell) for cell in row), tags=(tag,) if tag else ())
                if index == 2 and row[0] == self.selector.get():
                    table.selection_set(item)
                    table.see(item)
        panel.configure(state="normal")
        panel.delete("1.0", "end")
        panel.insert("end", display.pretty(raw) if self.pro and raw is not None else self.tr(details))
        panel.configure(state="disabled")

    def pick(self, event):
        table = self.tables[2]
        item = table.identify_row(event.y)
        if item and not self.advice:
            self.selector.set(table.item(item, "values")[0])
            self.guard(self.preview)

    def reset(self):
        self.advice = False
        self.selector.configure(values=())
        self.selector.set("")
        self.show_state("仅本机   /   合成数据   /   未创建审核单")
        for i, text in enumerate(("选择内置样本开始。重新导入将切换当前批次，历史报告保留。\n\n"
                                  "空气站样本可完成全流程。缺失样本用于查看拒绝原因。",
                                  "请先导入样本。", "请从目录创建审核单。", "暂无已确认用例。")):
            self.show(i, text)

    def load(self, sample):
        self.session.load(sample)
        self.reset()
        data = self.session.directory
        note = display.imports(data)
        label = "空气站样本" if sample == "air" else "缺失样本"
        counts = data["imports"][0]["counts"]
        self.page(0, label + "   ·   " + note,
                  (("总数", "成功", "缺失", "拒绝"),
                   [tuple(display.value(counts.get(k)) for k in ("total", "accepted", "incomplete", "rejected"))],
                   "重新导入会切换当前批次，保留历史报告。"), data["imports"])
        self.page(1, f"共 {data['endpoint_count']} 个接口    " + note, display.directory(data), data)
        self.tabs.select(1)
        self.message(note)

    def draft(self):
        self.session.draft()
        self.update_review()
        self.tabs.select(2)

    def update_review(self):
        view = self.session.view
        ids = [c["case_id"] for c in view["cases"]]
        approved = view["contract_status"] == "approved"
        ready = [c["case_id"] for c in view["cases"] if c["review_status"] == "reviewed"]
        self.show_state(f"本机模拟   /   {view['sheet_id']}   /   修订 {view['revision']}   /   "
                             + ("合同已批准" if approved else "合同待审核") + f"   /   已确认 {len(ready)} 条")
        self.selector.configure(values=ids)
        self.selector.set("")
        plan = [c for c in view["cases"] if c["case_id"] in ready]
        self.page(3, f"已确认 {len(ready)} 条。请核对范围再执行。" if ready else "请先批准合同并逐条确认。",
                  (("编号", "场景", "预期"), [(k, display.scene(k), display.expected(c))
                                         for k, c in zip(ready, plan)], "只执行已确认的用例。"), plan)
        self.contract()
        self.message("已确认的用例可在执行页手动运行。" if ready else
                     "请逐条选择、核对并确认用例。" if approved else "请阅读合同，核对输入与预期后再批准。")

    def contract(self):
        self.selector.set("")
        view = self.session.view
        if not view:
            raise core.Rejected("draft_first")
        self.review_page(None)

    def review_page(self, key):
        self.advice = False
        view = self.session.view
        title = f"共 {len(view['cases'])} 条。点击行或下拉选择预览，核对后逐条确认。修订将清空批准及确认。"
        selected = next((case for case in view["cases"] if case["case_id"] == key), None)
        self.page(2, title, display.review(view, key), {"selected": selected, **view})

    def preview(self):
        self.review_page(self.selector.get())

    def change(self, action):
        if action == "confirm" and not self.selector.get():
            raise core.Rejected("preview_first")
        self.session.change(action, self.selector.get() if action == "confirm" else None)
        self.update_review()

    def suggestions(self):
        data = self.session.suggestions()
        self.selector.set("")
        self.advice = True
        self.page(2, f"模拟建议、只读   ·   {len(data['candidates'])} 条", display.suggestions(data), data)
        self.message("模拟建议不会改变合同或确认状态。")

    def start(self):
        if self.job:
            return
        self.stop.clear()
        self.steps = []
        self.show(3, "正在验证审核快照…")
        self.message("正在执行，取消将在当前用例结束后生效。")
        self.job = Thread(target=self.execute)
        try:
            self.job.start()
        except Exception:
            self.job = None
            raise
        for button in self.buttons:
            button.state(["disabled"])
        self.cancel_button.state(["!disabled"])
        self.root.after(40, self.poll)

    def execute(self):
        def progress(done, total, row):
            self.events.put(("progress", (done, total, row)))

        try:
            data = self.session.run(self.stop.is_set, on_result=progress)
        except core.Rejected as exc:
            self.events.put(("blocked", exc.args[0]))
        except Exception:
            self.events.put(("error", "执行或保存异常，请检查本机环境和报告目录。"))
        else:
            self.events.put(("done", data))

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                self.root.after(40, self.poll)
                return
            if kind == "progress":
                done, total, row = value
                self.steps.append(row)
                snapshot = {"done": done, "total": total, "results": list(self.steps)}
                title = f"进度 {done}/{total}    {row['case_id']}   {display.RESULT[row['outcome']]}"
                self.guard(lambda: self.page(3, title, display.report(snapshot), snapshot))
                continue
            self.job.join()
            self.job = None
            if self.closing:
                self.root.destroy()
                return
            for button in self.buttons:
                button.state(["!disabled"])
            self.cancel_button.state(["disabled"])
            if kind == "blocked":
                self.page(3, "未启动执行，请检查审核状态。", ((), [], display.ERRORS.get(value, "请检查审核单")), {"error": value})
                self.blocked(value)
            elif kind == "error":
                self.show(3, value)
                self.message(value, True)
            else:
                self.page(3, f"执行结束   ·   共 {value['total']} 条    " + display.counts(value, False) + "。请到报告页查看历史。",
                          display.report(value), value)
                self.message(display.counts(value, False), value["counts"]["pass"] != value["total"])
                self.guard(lambda: self.refresh(value["run_id"]))
            return

    def cancel(self):
        self.stop.set()
        self.message("已请求停止，等待当前用例清理。最终状态以报告为准。")

    def close(self):
        if self.job:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()

    def manage(self):
        from tkinter import messagebox
        messagebox = i18n.Dialogs(messagebox, self.language)
        if self.job or self.closing or core.runner.workers_alive():
            self.message("请等待执行及后台进程退出。", True)
            return
        try:
            plan = core.archive.preview()
        except Exception:
            self.message("无法核实历史。请检查审核单、报告配对、链接、权限及后台进程，未开始归档。", True)
            return
        records, ignored = plan
        sheets = sum(name.startswith("runtime/") for name in records)
        summary = (f"本副本 · 审核单 {sheets} 份，运行报告 {len(records)-sheets} 份。"
                   if records else "本副本暂无受管理历史。")
        details = ("仅移动 data/runtime 和 data/reports 中列出的记录至 data/archive，"
                   f"保留其他 {ignored} 项。重置五页和当前审核选择。保留通用项目、通用报告和内置样本。")
        if not messagebox.askokcancel("历史与重置", summary + "\n" + details +
                                      "\n继续查看清单并确认重置？", default="cancel", parent=self.root):
            return
        if not self.confirm_reset(records) or self.job or self.closing:
            return
        try:
            batch = core.archive.reset(plan)
        except Exception:
            messagebox.showerror("重置未核实", "工作台将关闭。可能仅移动了部分记录。请核对 "
                                 "data/.workbench/incomplete 指向的 data/archive 批次中的 "
                                 "manifest.json 与原目录。请勿覆盖文件。", parent=self.root)
            self.root.destroy()
            return
        self.session = core.Session()
        self.steps = []
        self.stop.clear()
        self.events = Queue()
        self.records.configure(values=())
        self.records.set("")
        for table in self.tables:
            for child in table.get_children():
                table.delete(child)
        self.reset()
        self.show(4, "暂无报告。请先在执行页手动运行已确认用例。")
        self.tabs.select(0)
        self.message(("已核对归档 · " + batch if batch else "无历史需要归档") +
                     "。工作台已重置，可重新选择内置样本。")

    def confirm_reset(self, records):
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("确认重置工作台"))
        dialog.transient(self.root)
        body = editor.viewport(dialog, 720, 440)
        ttk.Label(body, text=self.tr("以下记录将移入本副本 data/archive。恢复需离线核对清单。")).pack()
        listing = ScrolledText(body, width=56, height=12, wrap="char")
        listing.pack(fill="both", expand=True)
        listing.insert("end", "\n".join(records) or self.tr("暂无历史，仅重置当前会话。"))
        listing.configure(state="disabled")
        accepted = False

        def accept():
            nonlocal accepted
            accepted = True
            dialog.destroy()

        cancel = ttk.Button(body, text=self.tr("取消"), command=dialog.destroy)
        cancel.pack(side="right")
        ttk.Button(body, text=self.tr("确认归档并重置"), command=accept).pack(side="right")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.wait_visibility()
        dialog.grab_set()
        cancel.focus_set()
        dialog.wait_window()
        return accepted

    def refresh(self, key=None):
        keys = core.history()
        self.records.configure(values=keys)
        self.records.set(key or (keys[0] if keys else ""))
        if keys:
            self.open_report()
        else:
            self.show(4, "暂无报告。请先在执行页手动运行已确认用例。")

    def open_report(self):
        self.show(4, "正在读取报告。若读取失败，请检查本地文件。")
        data = core.read_report(self.records.get())
        self.page(4, f"共 {len(data['results'])} 条    {data['created_utc']}   ·   " + display.counts(data, False)
                  + "。可从上方切换历史。", display.report(data), data)


def main():
    language = i18n.initial_language()
    try:
        import tkinter as tk
    except ImportError:
        sys.exit(i18n.text("缺少 Tkinter，请使用包含 Tk 的 Python。", language))
    try:
        root = tk.Tk()
    except tk.TclError:
        sys.exit(i18n.text("图形界面不可用，请在本机桌面运行。", language))
    if core.portable.frozen():
        try:
            core.portable.worker()
            for name in core.FIXTURES:
                core.fixture(name)
            core.portable.data()
        except (OSError, core.Rejected):
            from tkinter import messagebox
            root.withdraw()
            i18n.Dialogs(messagebox, language).showerror("API Scout", "便携目录不可用或文件已改变，请检查完整副本。")
            root.destroy()
            raise SystemExit(1) from None
    try:
        with core.archive.exclusive():
            Window(root, language)
            root.mainloop()
    except (OSError, core.Rejected):
        from tkinter import messagebox
        i18n.Dialogs(messagebox, language).showerror("API Scout", "副本被占用或目录异常。请关闭其他实例，检查 data/.workbench 和归档清单。")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
