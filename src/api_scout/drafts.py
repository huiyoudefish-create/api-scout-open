"""Local suggestions only. No case objects or executable output."""
from . import inventory, postman as collection
from .limits import Rejected


def _suggestions(operations, en):
    def tr(zh, english):
        return english if en else zh

    places = {"query": "查询参数", "path": "路径参数", "header": "请求头", "cookie": "Cookie"}
    kinds = {"integer": "整数", "number": "数值", "string": "字符串", "boolean": "布尔值"}
    rows = []
    for op in operations:
        evidence = (tr("声明", "declared") if op.source == "OpenAPI"
                    else tr("保存示例（未验证）", "saved examples (unverified)"))
        unknown = tr("未知，待人工补充", "unknown, review manually")
        codes = ", ".join(op.statuses).replace("?", unknown) or unknown
        risk = (tr("可能改变数据", "may change data") if op.method not in ("GET", "HEAD", "OPTIONS")
                else tr("可能泄露数据", "possible disclosure"))
        fields = []
        ideas = [tr("正常：核对业务前提和合法输入", "Normal: review prerequisites and valid inputs"),
                 tr("边界：人工确认允许范围及端点", "Boundary: identify permitted range and endpoints")]
        for i, field in enumerate(op.fields, 1):
            key = f"P{i}"
            required = unknown if field.required is None else (
                tr("必填", "required") if field.required else tr("可选", "optional"))
            place = field.place if en else places[field.place]
            kind = field.kind if en else kinds.get(field.kind)
            fields.append(f"{key} {place} {field.name} ({required}, {kind or unknown})")
            if field.required:
                ideas.append(tr("缺必填：核对缺少 ", "Missing required: review absence of ") + key)
            if field.kind:
                ideas.append(tr("无效类型：核对类型不符 ", "Invalid type: review mismatch for ") + key)
        for number, idea in enumerate(ideas, 1):
            inventory.check(len(rows) < 128, "limit")
            lines = (
                f"{op.source} #{op.index} {op.method} {op.template} · {risk}",
                idea, ", ".join(fields) or unknown,
                f"{evidence} HTTP {codes}",
            )
            rows.append((f"#{op.index} / {number}", lines))
    inventory.check(sum(len(key) + len("\n".join(lines)) + 2 for key, lines in rows) <= 65536, "limit")
    return tuple(rows)


def render(operations, en):
    return _render(_suggestions(operations, en), en)


def _render(suggestions, en):
    def tr(zh, english):
        return english if en else zh

    rows = ["\n".join((
        "DRAFT / UNREVIEWED / " + tr("不可执行", "NON-EXECUTABLE"),
        *lines,
        tr("预期HTTP码/响应正文：未知，待人工补充",
           "Expected HTTP code/response body: unknown, review manually"),
        tr("人工核对遗漏参数、引用和索引，证据不是预期",
           "Review omitted inputs, refs and indices manually. Evidence is not an expectation."),
    )) for _, lines in suggestions]
    result = "\n\n".join(rows) or tr("没有可用操作，待人工补充", "No operations, review manually")
    inventory.check(len(result) <= 65536, "limit")
    return result


def preview(filename, en, postman):
    try:
        parser = collection if postman else inventory
        return 0, render(parser.catalog(inventory.read(filename), en, structured=True), en)
    except (Rejected, ValueError, OSError, OverflowError):
        return 2, ("Invalid local input or draft limit exceeded" if en else "本地输入无效或草稿超限")


def dialog(root, en, postman):
    from tkinter import Toplevel, filedialog
    from tkinter.scrolledtext import ScrolledText

    title = ("Postman" if postman else "OpenAPI") + (" drafts" if en else " 草稿")
    filename = filedialog.askopenfilename(parent=root, title=title, filetypes=[("JSON", "*.json")])
    if filename:
        _, message = preview(filename, en, postman)
        window = Toplevel(root)
        window.title(title)
        from .editor import dialog_body
        box = ScrolledText(dialog_body(window, 900, 600), wrap="word", width=90, height=24)
        box.pack(fill="both", expand=True)
        box.insert("1.0", message)
        box.configure(state="disabled")
