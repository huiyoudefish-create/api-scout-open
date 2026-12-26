"""Local draft definitions. No request construction or execution."""
import json
import math
import os
import re
import secrets

from . import archive

LIMIT = 65536
ID = r"[0-9a-f]{32}"
KEY = r"[A-Za-z_][A-Za-z0-9_]{0,31}"
TEXT = r"[-A-Za-z0-9_ 一-龥]{1,48}"
PRIVATE = re.compile(r"token|secret|password|passwd|auth|cookie|session|bearer|apikey|privatekey|credential", re.I)
TYPES = {"string": str, "integer": int, "boolean": bool, "null": type(None),
         "object": dict, "array": list, "number": (int, float)}
EXAMPLES = (
    ("库存查询", "GET", "/stock", '{"sku":"A-12","limit":5}', "200",
     '{"stock":{"type":"integer"},"available":{"equals":true}}'),
    ("图书目录", "GET", "/books", '{"category":"科学"}', "200",
     '{"items":{"type":"array"},"meta.total":{"exists":true}}'),
    ("座位预留", "PATCH", "/seats", '{"zone":"A"}', "201", '{"seat.free":{"equals":false}}'),
    ("超时练习", "GET", "/slow", '{}', "200", '{"ready":{"equals":true}}'),
)


class Invalid(ValueError):
    """Only fixed messages may be shown in the editor."""


def check(ok, message="项目格式异常或文件已改变，请关闭后核查。"):
    if not ok:
        raise Invalid(message)


def pairs(items):
    obj = dict(items)
    check(len(obj) == len(items), "JSON 中不能有重复字段。")
    return obj


def parse(raw, label, limit=4096):
    try:
        check(len(raw) <= limit and len(raw.encode()) <= limit, label + " 超出字节上限。")
        return json.loads(raw, object_pairs_hook=pairs)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid(label + " 的 JSON 无效或嵌套过深。") from None


def safe(value):
    return not PRIVATE.search(re.sub("[-_ .]", "", value))


def name(value):
    check(isinstance(value, str) and re.fullmatch(TEXT, value) and value.strip() == value
          and safe(value), "名称需为 1–48 位中英文、数字、内部空格、横线或下划线，请勿填写敏感信息。")
    return value


def scalar(value):
    return (value is None or type(value) is bool
            or type(value) in (int, float) and abs(value) <= 10**12 and math.isfinite(value)
            or isinstance(value, str) and (not value or re.fullmatch(TEXT, value)) and safe(value))


METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


def validate(case):
    check(type(case) is dict and case.keys() == {"name", "method", "path", "query", "status", "rules"})
    name(case["name"])
    check(case["method"] in METHODS,
          "请选择支持的方法。")
    path = case["path"]
    check(isinstance(path, str) and len(path) <= 160 and safe(path)
          and re.fullmatch(r"/(?:[-A-Za-z0-9_]+(?:/[-A-Za-z0-9_]+)*/?)?", path),
          "路径需以单个 / 开头，每段限英文字母、数字、横线、下划线。")
    check(type(case["status"]) is int and 100 <= case["status"] <= 599, "预期状态需为 100–599。")
    for key, label in (("query", "查询参数"), ("rules", "断言")):
        obj = case[key]
        check(type(obj) is dict and len(obj) <= 16 and len(dump(obj).encode(errors='replace')) <= 4096,
              label + " 需为最多 16 项、4096 字节的 JSON 对象。")
        for field, value in obj.items():
            if key == "query":
                check(re.fullmatch(KEY, field) and safe(field) and scalar(value) and value is not None,
                      "查询键需为英文标识符，值限短文本、布尔或有限数字，禁止敏感字段。")
            else:
                check(re.fullmatch(KEY + rf"(?:\.{KEY}){{0,3}}", field) and safe(field)
                      and type(value) is dict and len(value) == 1
                      and (value.get("exists") is True or value.get("type") in tuple(TYPES)
                           or "equals" in value and scalar(value["equals"])),
                      "断言需使用 1–4 层英文字段，每项仅用 exists:true、type 或 equals 标量。")
    check(case["rules"], "请至少填写一条断言。")
    return case


def form(title, method, path, query, status, rules):
    check(re.fullmatch("[1-5][0-9]{2}", status), "请填写预期 HTTP 状态 100–599。")
    return validate(dict(name=title, method=method, path=path, query=parse(query, "查询参数"),
                         status=int(status), rules=parse(rules, "断言")))


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def encode(doc):
    check(type(doc) is dict and doc.keys() == {"id", "name", "cases", "schema"}
          and doc["schema"] == "draft-v1" and type(doc["id"]) is str and re.fullmatch(ID, doc["id"]))
    name(doc["name"])
    cases = doc["cases"]
    check(type(cases) is dict and 1 <= len(cases) <= 32, "每个项目限 1–32 条用例。")
    for key, case in cases.items():
        check(re.fullmatch(ID, key))
        validate(case)
    raw = dump(doc).encode()
    check(len(raw) <= LIMIT, "项目超过 64 KiB。")
    return raw


def folder():
    root = archive._locked() / "projects"
    root.mkdir(mode=0o700, exist_ok=True)
    return root, archive._check(root)


def read(path):
    raw = archive._read(path)
    check(len(raw) <= LIMIT)
    try:
        doc = parse(raw.decode(), "项目", LIMIT)
        check(encode(doc) == raw and path.name == doc["id"] + ".json")
    except (UnicodeError, RecursionError):
        raise Invalid("项目编码或层级异常。") from None
    return doc


def projects():
    root, identity = folder()
    result = []
    for path in root.iterdir():
        check(re.fullmatch(ID + r"\.json", path.name), "项目目录有未知文件或上次写入未完成，请离线核查。")
        check(len(result) < 64, "最多支持 64 个项目。")
        result.append(read(path))
    check(folder() == (root, identity))
    return result


def save(previous, title, key, case):
    root, identity = folder()
    docs = projects()
    if previous is None:
        check(len(docs) < 64, "最多支持 64 个项目。")
        doc = dict(schema="draft-v1", id=secrets.token_hex(16), cases={})
        check(all(item["id"] != doc["id"] for item in docs))
    else:
        before = encode(previous)
        check(any(encode(item) == before for item in docs))
        doc = {**previous, "cases": previous["cases"].copy()}
    cases = doc["cases"]
    if key is None:
        key = secrets.token_hex(16)
        check(key not in cases)
    else:
        check(key in cases)
    cases[key] = case
    doc["name"] = title
    payload = encode(doc)
    target = root / (doc["id"] + ".json")
    check(folder() == (root, identity))
    temp = root / (doc["id"] + ".pending")
    with temp.open("xb") as stream:
        check(stream.write(payload) == len(payload))
        stream.flush()
        os.fsync(stream.fileno())
    check(folder() == (root, identity) and archive._read(temp) == payload)
    if previous is not None:
        check(archive._read(target) == before)
        os.replace(temp, target)
    else:
        archive._move(temp, target)
    return doc, key


def contract(raw):
    try:
        obj = parse(raw, "合同", 16384)
        check(type(obj) is dict and obj.keys() == {"schema", "project", "case"}
              and obj["schema"] == "case-v1", "仅接受 case-v1 单用例合同，请参考导出格式。")
        return name(obj["project"]), validate(obj["case"])
    except RecursionError:
        raise Invalid("合同层级过深。") from None
