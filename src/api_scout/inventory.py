"""Read-only OpenAPI inventory. Only fixed vocabulary reaches presentation."""
from typing import NamedTuple
import os
from pathlib import Path
import re
import stat

from .limits import Rejected, decode

LIMIT = 524288
WORDS = set("air hour api v1 v2 v3 books authors orders items products users stores pets flights tickets rooms bookings inventory shipments tasks projects customers status search list id bookId orderId userId petId productId page size limit offset sort category name q filter sku".split())
METHODS = "get put post delete options head patch trace".split()
ERRORS = {
    "file": ("请选择本地普通 JSON 文件的绝对路径，禁止链接", "Select an absolute local regular JSON file without links"),
    "limit": ("文件、字段或目录超限", "File, field or catalog limit exceeded"),
    "version": ("仅支持 OpenAPI 3.0.x 或 3.1.x", "Expected OpenAPI 3.0.x or 3.1.x"),
    "shape": ("路径、参数或响应结构无效", "Invalid document, path, parameter or response"),
    "json": ("JSON 编码、重复键、数值或深度错误", "Invalid JSON encoding, duplicate key, number or depth"),
}


def check(ok, code="shape"):
    if not ok:
        raise Rejected(code)


def windows_read(path):
    import ctypes as c
    from ctypes import wintypes as w
    from contextlib import ExitStack

    kernel = c.WinDLL("kernel32", use_last_error=True)

    def api(name, result, *args):
        fn = getattr(kernel, name)
        fn.argtypes, fn.restype = args, result
        return fn

    handle, ptr, word = w.HANDLE, c.c_void_p, w.DWORD
    query = api("QueryDosDeviceW", word, w.LPCWSTR, w.LPWSTR, word)
    drive_type = api("GetDriveTypeW", word, w.LPCWSTR)
    create = api("CreateFileW", handle, w.LPCWSTR, word, word, ptr, word, word, handle)
    close = api("CloseHandle", w.BOOL, handle)
    kind = api("GetFileType", word, handle)
    details = api("GetFileInformationByHandle", w.BOOL, handle, ptr)
    fetch = api("ReadFile", w.BOOL, handle, ptr, word, ptr, ptr)
    device = c.create_unicode_buffer(1024)
    check(query(path.drive, device, len(device)), "file")
    check(re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+", device.value), "file")
    check(drive_type(path.anchor) == 3, "file")

    def identity(h, directory):
        # BY_HANDLE_FILE_INFORMATION consists of 13 DWORDs including three FILETIMEs.
        info = (word * 13)()
        check(kind(h) == 1 and details(h, info), "file")
        # Reject reparse points, devices, offline and recall-on-access entries.
        check(not info[0] & 0x441440 and bool(info[0] & 16) == directory, "file")
        check(info[11] or info[12], "file")
        if not directory:
            check(info[10] == 1, "file")
            check(not info[8] and info[9] <= LIMIT, "limit")
        return tuple(info[:3]) + tuple(info[5:])

    with ExitStack() as locks:
        for i in range(1, len(path.parts) + 1):
            directory = i < len(path.parts)
            name = str(Path(*path.parts[:i]))
            # SHARE_READ only, OPEN_EXISTING, OPEN_REPARSE_POINT, BACKUP_SEMANTICS.
            h = create(name, 0x80000000, 1, None, 3, 0x02200000, None)
            check(h not in (None, ptr(-1).value), "file")
            locks.callback(close, h)
            before = identity(h, directory)
        buf = c.create_string_buffer(LIMIT + 1)
        count = word()
        check(fetch(h, buf, len(buf), c.byref(count), None), "file")
        check(count.value == before[7] and identity(h, False) == before, "file")
        return buf.raw[:count.value]


def snapshot(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read(filename):
    check(isinstance(filename, str) and 0 < len(filename) <= 4096, "file")
    check(not filename.startswith(("//", "\\")) and "\0" not in filename, "file")
    path = Path(filename)
    check(path.is_absolute() and path.suffix.lower() == ".json" and ".." not in path.parts, "file")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    parent = None
    if os.name == "nt":
        check(not filename.startswith(("/", "\\")) and re.fullmatch("[A-Za-z]:", path.drive) and ":" not in filename[2:], "file")
        for part in path.parts[1:]:
            check(not Path(part).is_reserved() and not part.endswith((" ", ".")), "file")
        return windows_read(path)
    else:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
        parent = os.open("/", flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(path.parts[1:], 2):
            target = Path(*path.parts[:i]) if parent is None else part
            info = os.lstat(target, dir_fd=parent)
            check(not getattr(info, "st_file_attributes", 0) & 0x400, "file")
            if i < len(path.parts):
                check(stat.S_ISDIR(info.st_mode), "file")
                if parent is not None:
                    child = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
                    os.close(parent)
                    parent = child
                    check(os.path.samestat(info, os.fstat(parent)), "file")
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "file")
        check(info.st_size <= LIMIT, "limit")
        with os.fdopen(os.open(target, flags, dir_fd=parent), "rb") as stream:
            current = os.fstat(stream.fileno())
            check(snapshot(info) == snapshot(current), "file")
            data = stream.read(LIMIT + 1)
            check(len(data) <= LIMIT, "limit")
            check(len(data) == info.st_size and snapshot(info) == snapshot(os.fstat(stream.fileno())), "file")
            check(snapshot(info) == snapshot(os.lstat(target, dir_fd=parent)), "file")
            return data
    finally:
        if parent is not None:
            os.close(parent)


def inspect_tree(value):
    if isinstance(value, str):
        check(len(value) <= 4096, "limit")
        value.encode("utf8")
    if isinstance(value, list):
        check(len(value) <= 512, "limit")
        return sum(map(inspect_tree, value))
    if isinstance(value, dict):
        check(len(value) <= 512, "limit")
        if "$ref" in value:
            check(isinstance(value["$ref"], str) and value["$ref"])
        return int("$ref" in value) + sum(inspect_tree(k) + inspect_tree(v) for k, v in value.items())
    return 0


class Field(NamedTuple):
    place: str
    name: str
    required: bool | None
    kind: str | None


class Operation(NamedTuple):
    source: str
    index: int
    method: str
    template: str
    fields: tuple[Field, ...]
    statuses: tuple[str, ...]


def parameters(obj, slots):
    values = obj.get("parameters", [])
    check(isinstance(values, list))
    check(len(values) <= 32, "limit")
    result = {}
    for item in values:
        check(isinstance(item, dict))
        if "$ref" in item:
            continue
        name, place = item.get("name"), item.get("in")
        required = item.get("required", False)
        check(isinstance(name, str) and 0 < len(name) <= 80)
        check(place in ("query", "path", "header", "cookie") and type(required) is bool)
        check(place != "path" or (required and name in slots))
        check((name, place) not in result)
        schema = item.get("schema")
        kind = None
        if isinstance(schema, dict) and schema.keys() == {"type"} and "content" not in item:
            if schema["type"] in ("integer", "number", "string", "boolean"):
                kind = schema["type"]
        result[name, place] = required, kind
    return result


def catalog(data, en, *, structured=False):
    check(len(data) <= LIMIT, "limit")
    doc = decode(data.decode("utf8"))
    refs = inspect_tree(doc)
    check(isinstance(doc, dict))
    version = doc.get("openapi")
    check(isinstance(version, str) and re.fullmatch(r"3\.[01]\.(0|[1-9][0-9]?)", version), "version")
    info, paths = doc.get("info"), doc.get("paths")
    check(isinstance(info, dict) and all(isinstance(info.get(k), str) and info[k].strip() for k in ("title", "version")))
    check(isinstance(paths, dict))
    rows = []
    hidden = 0
    skipped = sum(k in doc for k in ("webhooks", "security", "servers", "components"))
    for route, item in paths.items():
        if route.startswith("x-"):
            skipped += 1
            continue
        check(isinstance(item, dict) and route.startswith("/") and "//" not in route)
        check(len(route) <= 240, "limit")
        slots = set()
        parts = []
        for part in route[1:].split("/"):
            slot = re.fullmatch(r"\{([^{}]+)\}", part)
            if slot:
                name = slot[1]
                slots.add(name)
                parts.append("{" + (name if name in WORDS else "*") + "}")
            else:
                check("{" not in part and "}" not in part and part not in (".", ".."))
                parts.append(part if not part or part in WORDS else "*")
        template = "/" + "/".join(parts)
        hidden += template.count("*")
        common = parameters(item, slots)
        for method, op in item.items():
            if method not in METHODS:
                check(method in ("summary", "description", "$ref", "parameters", "servers") or method.startswith("x-"))
                skipped += method == "servers" or method.startswith("x-")
                continue
            check(len(rows) < 200, "limit")
            check(isinstance(op, dict) and "$ref" not in op)
            skipped += sum(k in op for k in ("requestBody", "callbacks", "servers", "security"))
            params = common | parameters(op, slots)
            entries = item.get("parameters", []) + op.get("parameters", [])
            uncertain = "$ref" in item or any("$ref" in p for p in entries)
            if not uncertain:
                check(all((s, "path") in params for s in slots))
            facts = []
            fields = []
            for (name, place), (required, kind) in params.items():
                safe = name if place in ("path", "query") and name in WORDS else "*"
                hidden += safe == "*"
                facts.append(Field(place, safe, None if uncertain else required, None if uncertain else kind))
                label = ("optional", "required") if en else ("可选", "必填")
                if not en:
                    place = {"path": "路径参数", "query": "查询参数", "header": "请求头", "cookie": "Cookie"}[place]
                fields.append(f"P{len(fields) + 1} {safe} ({place}, {label[required]})")
            responses = op.get("responses")
            check(isinstance(responses, dict) and 0 < len(responses) <= 32)
            codes = []
            for code, response in responses.items():
                if code.startswith("x-"):
                    skipped += 1
                    continue
                check(re.fullmatch(r"default|[1-5](?:[0-9]{2}|XX)", code))
                check(isinstance(response, dict) and ("$ref" in response or isinstance(response.get("description"), str)))
                codes.append(code)
            check(codes)
            if structured:
                rows.append(Operation("OpenAPI", len(rows) + 1, method.upper(), template, tuple(facts), tuple(codes)))
                continue
            rows.append(f"#{len(rows) + 1} {method.upper()} {template}  ->  {', '.join(codes)}\n    {', '.join(fields) or '-'}")
    if structured:
        return tuple(rows)
    title = (f"Preview only · no execution or approval · unsupported groups {skipped} · masked (*) {hidden} · unresolved refs (review) {refs}"
             if en else f"仅预览 · 未执行或确认 · 不支持项组 {skipped} · 已隐藏 (*) {hidden} · 引用未解析（需审核）{refs}")
    return "\n\n".join([title, *rows])


def preview(filename, en):
    try:
        return 0, catalog(read(filename), en)
    except Rejected as exc:
        code = exc.args[0]
    except UnicodeError:
        code = "json"
    except (ValueError, OSError, OverflowError):
        code = "file"
    return 2, ERRORS.get(code, ERRORS["json"])[int(en)]


def dialog(root, en):
    from tkinter import Toplevel, filedialog
    from tkinter.scrolledtext import ScrolledText

    title = "OpenAPI preview" if en else "OpenAPI 只读预览"
    filename = filedialog.askopenfilename(parent=root, title=title, filetypes=[("JSON", "*.json")])
    if filename:
        _, message = preview(filename, en)
        window = Toplevel(root)
        window.title(title)
        from .editor import dialog_body
        box = ScrolledText(dialog_body(window, 900, 600), wrap="word", width=90, height=24)
        box.pack(fill="both", expand=True)
        box.insert("1.0", message)
        box.configure(state="disabled")
