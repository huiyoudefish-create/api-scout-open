"""Bounded Postman v2.1 inventory. Never resolve a URL or variable."""
import re

from . import inventory as inv
from .inventory import check
from .limits import Rejected, decode

SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
VAR = r"\{\{([A-Za-z_][A-Za-z0-9_.-]{0,79})\}\}"
HOST = rf"(?:{VAR}|[A-Za-z0-9_-]+)(?:\.(?:{VAR}|[A-Za-z0-9_-]+))*"


def array(value, limit=32):
    check(isinstance(value, list))
    check(len(value) <= limit, "limit")
    return value


def clean(value):
    check(isinstance(value, str) and value and value.isprintable() and " " not in value)
    check("\\" not in value and not re.search(r"%(?:0.|1.|7f|8.|9.|25)", value, re.I))
    return value


def split(raw):
    base, _, query = clean(raw).partition("#")[0].partition("?")
    if not base.startswith("/"):
        authority, sep, tail = base.partition("/")
        if authority.lower() in ("http:", "https:"):
            check(tail.startswith("/"))
            authority, sep, tail = tail[1:].partition("/")
            check(re.fullmatch(HOST + r"(?::[0-9]{1,5})?", authority))
        else:
            check(re.fullmatch(VAR, authority))
        check(sep)
        base = "/" + tail
    return base, query


def template(route):
    check(len(route) <= 240, "limit")
    check(route.startswith("/") and "//" not in route)
    parts = []
    for part in route[1:].split("/"):
        slot = re.fullmatch(VAR, part) or re.fullmatch(r":([A-Za-z_][A-Za-z0-9_.-]{0,79})", part)
        if slot:
            parts.append("{" + (slot[1] if slot[1] in inv.WORDS else "*") + "}")
        else:
            check(part not in (".", "..") and re.fullmatch(r"[A-Za-z0-9_.~-]*", part))
            parts.append(part if not part or part in inv.WORDS else "*")
    return "/" + "/".join(parts)


def endpoint(url):
    if isinstance(url, str):
        url = {"raw": url}
    check(isinstance(url, dict) and ("raw" in url or "path" in url))
    route, query = split(url["raw"]) if "raw" in url else (None, "")
    if "path" in url:
        path = url["path"]
        if isinstance(path, list):
            check(all(isinstance(p, str) and "/" not in p for p in path))
            path = "/" + "/".join(path)
        else:
            check(isinstance(path, str) and path)
            if not path.startswith("/"):
                path = "/" + path
        check(route is None or route == path)
        route = path
    if "query" in url:
        params = array(url["query"])
    else:
        params = [{"key": pair.partition("=")[0]} for pair in query.split("&")] if query else []
    return template(route), params


def fields(query, headers, en):
    facts = []
    result = []
    ignored = 0
    for location, entries in (("query", query), ("header", headers)):
        for entry in array(entries):
            check(isinstance(entry, dict) and type(entry.get("disabled", False)) is bool)
            key = entry.get("key")
            check(isinstance(key, str) and 0 < len(key) <= 80)
            if entry.get("disabled"):
                ignored += 1
                continue
            place = "cookie" if location == "header" and key.lower() == "cookie" else location
            name = key if location == "query" and key in inv.WORDS else "*"
            facts.append(inv.Field(place, name, None, None))
            if not en:
                place = {"query": "查询参数", "header": "请求头", "cookie": "Cookie"}[place]
            result.append(f"P{len(result)+1} {name} ({place})")
    check(len(result) <= 32, "limit")
    return ", ".join(result) or "-", ignored, tuple(facts)


def catalog(data, en, *, structured=False):
    check(len(data) <= inv.LIMIT, "limit")
    doc = decode(data.decode("utf8"))
    inv.inspect_tree(doc)
    check(isinstance(doc, dict) and isinstance(doc.get("info"), dict))
    info = doc["info"]
    check(info.get("schema") == SCHEMA and "_postman_variable_scope" not in doc, "schema")
    check(isinstance(info.get("name"), str) and info["name"].strip())
    rows = []
    total = skipped = 0

    def visit(group, depth):
        nonlocal total, skipped
        check(depth <= 8, "limit")
        skipped += len(group.keys() - {"info", "item", "name"})
        for item in array(group.get("item"), 512):
            total += 1
            check(total <= 512, "limit")
            check(isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip())
            if "item" in item:
                check("request" not in item and "response" not in item)
                visit(item, depth + 1)
                continue
            check(len(rows) < 200, "limit")
            req = item.get("request")
            check(isinstance(req, dict))
            method = req.get("method")
            check(isinstance(method, str) and method.isascii() and method.lower() in inv.METHODS)
            url = req.get("url")
            path, query = endpoint(url)
            params, disabled, facts = fields(query, req.get("header", []), en)
            skipped += disabled + len(item.keys() - {"name", "request", "response"})
            skipped += len(req.keys() - {"method", "url", "header"})
            if isinstance(url, dict):
                skipped += len(url.keys() - {"raw", "query", "path"})
            codes = []
            for response in array(item.get("response", [])):
                check(isinstance(response, dict))
                skipped += len(response.keys() - {"code"})
                code = response.get("code")
                if "code" in response:
                    check(type(code) is int and 100 <= code <= 599)
                codes.append(str(code) if code else "?")
            if structured:
                rows.append(inv.Operation("Postman", len(rows) + 1, method.upper(), path, facts, tuple(codes)))
                continue
            label = "Examples (unverified)" if en else "示例（未验证）"
            statuses = ", ".join(codes) or ("none" if en else "无")
            rows.append(f"#{len(rows)+1} {method.upper()} {path}\n    {params}\n    {label} HTTP {statuses}")

    visit(doc, 0)
    if structured:
        return tuple(rows)
    title = ("Preview only · no contract, test result, execution or approval · unsupported groups"
             if en else "仅预览 · 非合同或测试结果 · 未执行或审批 · 不支持项组")
    return "\n\n".join([f"{title} {skipped}", *rows])


def preview(filename, en):
    try:
        return 0, catalog(inv.read(filename), en)
    except Rejected as exc:
        code = exc.args[0]
    except UnicodeError:
        code = "json"
    except (ValueError, OSError, OverflowError):
        code = "file"
    schema = ("仅支持 Postman Collection v2.1", "Expected Postman Collection v2.1")
    return 2, (schema if code == "schema" else inv.ERRORS.get(code, inv.ERRORS["json"]))[int(en)]


def dialog(root, en):
    from tkinter import Toplevel, filedialog
    from tkinter.scrolledtext import ScrolledText

    title = "Postman preview" if en else "Postman 只读预览"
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
