"""Transient manual review. Only immutable display data leaves the closure."""
from . import drafts, inventory, postman


def open_review(filename, en, pm):
    try:
        parser = postman if pm else inventory
        ops = parser.catalog(inventory.read(filename), en, structured=True)
        rows = drafts._suggestions(ops, en)
        drafts._render(rows, en)  # Apply the full preview budget before opening.
        if not rows:
            raise ValueError
    except (ValueError, OSError, OverflowError, drafts.Rejected):
        raise ValueError("Invalid draft") from None

    return _review(rows)


def _review(rows):
    # Each tuple holds the HTTP choice, body choice and a private approval marker.
    approved = object()
    states = [(None, "unset", None) for _ in rows]
    index = 0
    pending = None

    def action(command="view", value=None):
        nonlocal index, pending
        code, body, mark = states[index]
        if type(command) is str and command == "keys" and value is None:
            return tuple(key for key, _ in rows)
        if type(command) is str and command == "view" and value is None:
            key, lines = rows[index]
            return key, lines, code, body, mark is approved
        pending = None
        if (type(command) is str and command == "select"
                and type(value) is int and 0 <= value < len(rows)):
            index = value
            return
        states[index] = code, body, None
        if type(command) is str:
            if command == "cancel" and value is None:
                return
            if command == "edit" and type(value) is tuple and len(value) == 2:
                http, assertion = value
                if ((http is None or type(http) is int and 100 <= http <= 599)
                        and type(assertion) is str and assertion in ("unset", "present", "object", "array")):
                    states[index] = http, assertion, None
                    return
            if command == "review" and callable(value) and code is not None and body != "unset":
                token = pending = object()
                try:
                    if value(action()) is True and pending is token:
                        states[index] = code, body, approved
                    return
                finally:
                    pending = None
        raise ValueError("Invalid draft")

    return action


def practice(filename, pm):
    """One bounded read. Keep only masked display rows and private review state."""
    ops = (postman if pm else inventory).catalog(inventory.read(filename), False, structured=True)
    views = tuple(drafts._suggestions(ops, en) for en in (False, True))
    for en, rows in enumerate(views):
        drafts._render(rows, en)
        if not rows:
            raise ValueError
    act = _review(views[0])
    translations = dict(views[1])

    def localized(en):
        def dispatch(command="view", value=None):
            if command == "review" and callable(value):
                return act("review", lambda snapshot: value(dispatch()))
            result = act(command, value)
            if command == "view" and en:
                return result[0], translations[result[0]], *result[2:]
            return result
        return dispatch
    return localized


def dialog(root, en, pm, *, project=None, panel=None, pro=False):
    from tkinter import TclError, Toplevel, filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText

    def tr(zh, english):
        return english if en else zh

    title = ("Postman" if pm else "OpenAPI") + tr(" 人工审核", " manual review")
    error = tr("输入无效、超限或预期不完整", "Invalid input, limit exceeded or incomplete expectations")
    if project is None:
        try:
            path = filedialog.askopenfilename(parent=root, title=title, filetypes=[("JSON", "*.json")])
            if not path:
                return
            act = open_review(path, en, pm)
        except (ValueError, OSError, TclError):
            messagebox.showerror(title, error, parent=root)
            return

        from .editor import dialog_body
        dialog_window = Toplevel(root)
        dialog_window.title(title)
        dialog_window.transient(root)
        win = dialog_body(dialog_window, 780, 690)
    else:
        act = project(en)
        win = panel
    warning = tr("仅合成练习 · 内存草稿 · 结构断言，不校验精确值。审核不会授权执行。核对遮盖项和未知前提。",
                 "Synthetic · Memory only · Structure checks, no exact values. Review grants no execution. Check masked inputs.") if project else tr("请人工核对遮盖字段与未知前提。证据不是预期。仅本次窗口有效，不是合同。",
                 "Check masked fields and unknown prerequisites. Evidence is not an expectation. Window only. No contract.")
    from .editor import scale_of
    warning_label = ttk.Label(win, text=warning, wraplength=round(480 * scale_of(win)))
    warning_label.pack()
    codes = (tr("未知", "Unknown"), *map(str, range(100, 600)))
    bodies = ("unset", "present", "object", "array")
    labels = (tr("未指定", "Unspecified"), tr("正文存在", "Body present"),
              tr("对象", "Object"), tr("数组", "Array"))

    def choice(label, values):
        ttk.Label(win, text=label).pack()
        widget = ttk.Combobox(win, state="readonly", values=values, width=32)
        widget.pack()
        return widget

    item = choice(tr("操作 / 建议", "Operation / suggestion"), act("keys"))
    evidence = ScrolledText(win, width=36, height=8, wrap="word")
    evidence.pack(fill="both", expand=True)
    http = choice(tr("预期 HTTP（必选）", "Expected HTTP (required)"), codes)
    body = choice(tr("响应断言（必选）", "Body assertion (required)"), labels)
    status = ttk.Label(win)
    status.pack()

    def resize(event):
        for label in (warning_label, status):
            label.configure(wraplength=max(200, event.width - 32))

    # The embedded review panel is reused across language and mode switches.
    binding = win.bind("<Configure>", resize, add="+")
    warning_label.bind("<Destroy>", lambda event: win.unbind("<Configure>", binding))

    def show():
        key, lines, code, assertion, done = act()
        item.set(key)
        evidence.configure(state="normal")
        evidence.delete("1.0", "end")
        if pro:
            import json
            evidence.insert("1.0", json.dumps(dict(item=key, evidence=lines, http=code,
                            assertion=assertion, reviewed=done), ensure_ascii=False, indent=2))
        else:
            evidence.insert("1.0", "\n".join(lines))
        evidence.configure(state="disabled")
        http.current(0 if code is None else code - 99)
        body.current(bodies.index(assertion))
        status.configure(text=tr("已人工审核 / 仍不可执行", "Manually reviewed / NON-EXECUTABLE")
                         if done else tr("DRAFT / UNREVIEWED / 不可执行", "DRAFT / UNREVIEWED / NON-EXECUTABLE"))

    def alive():
        # The panel can survive while its controls are replaced during a modal dialog.
        try:
            return bool(item.winfo_exists())
        except TclError:
            return False

    def confirm(snapshot):
        show()
        key, lines, code, assertion, _ = snapshot
        summary = f"{key} · {lines[0]}\n{lines[1]}\nHTTP {code} · {labels[bodies.index(assertion)]}"
        yes = messagebox.askyesno(title, summary + "\n" + warning + "\n" +
                                   tr("已人工核对并确认本条？", "Confirm manual review of this item?"),
                                   parent=root if project else win, default="no")
        return (yes is True and alive() and item.get() == key and http.get() == str(code)
                and body.get() == labels[bodies.index(assertion)])

    def handle(command):
        if not alive():
            return
        try:
            if command == "select":
                act("select", item.current())
            elif command == "cancel":
                act("cancel")
            else:
                if item.get() != act()[0]:
                    raise ValueError
                i = codes.index(http.get())
                values = (i + 99 if i else None, bodies[labels.index(body.get())])
                act("edit", values)
                if command == "review":
                    act("review", confirm)
        except (ValueError, TypeError, TclError):
            if not alive():
                return
            act("cancel")
            show()
            messagebox.showerror(title, error, parent=root if project else win)
            return
        if alive():
            show()

    item.bind("<<ComboboxSelected>>", lambda event: handle("select"))
    for widget in (http, body):
        widget.bind("<<ComboboxSelected>>", lambda event: handle("edit"))
    ttk.Button(win, text=tr("人工复核并确认", "Review and confirm"), command=lambda: handle("review")).pack()
    ttk.Button(win, text=tr("撤销审核", "Revoke review"), command=lambda: handle("cancel")).pack()
    show()
    if project:
        return item, http, body, status
    dialog_window.wait_visibility()
    dialog_window.grab_set()
