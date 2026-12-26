"""Local, append-only synthetic results. No import or replay API."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
from time import monotonic

from . import archive, projects as p

EARLY_US = 20_000  # Allow for platform timer resolution.
MAX = 256
SIZE = 16384
LABEL = {"PASS": "通过", "FAIL": "失败", "TIMEOUT": "失败 · 超时",
         "CANCELLED": "未执行断言 · 已取消"}


def begin(saved):
    raw, key, _ = saved
    doc = json.loads(raw)
    case = doc["cases"][key]
    return monotonic(), case, dict(
        schema="synthetic-result-v1", run_id=secrets.token_hex(16),
        project_id=doc["id"], case_id=key, snapshot_sha256=hashlib.sha256(raw).hexdigest(),
        started_utc=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        method=case["method"], path=case["path"], query=case["query"])


def interrupted(case):
    return dict(synthetic=True, passed=None,
                checks=[dict(field=k, expected=v, present=None, passed=None)
                        for k, v in case["rules"].items()],
                http=dict(expected=case["status"], actual=None, passed=None))


def validate(record, filename):
    from . import simulation as sim

    for key in ("run_id", "project_id", "case_id"):
        p.check(re.fullmatch(p.ID, record[key]))
    p.check(filename == record["run_id"] + ".json")
    p.check(re.fullmatch("[0-9a-f]{64}", record["snapshot_sha256"]))
    stamp = datetime.fromisoformat(record["started_utc"])
    p.check(stamp.tzinfo == timezone.utc and
            stamp.isoformat(timespec="microseconds") == record["started_utc"])
    elapsed = record["elapsed_us"]
    p.check(type(elapsed) is int and 0 <= elapsed < 10**16)
    case = dict(name="合成", method=record["method"], path=record["path"],
                query=record["query"], status=record["http"]["expected"],
                rules={c["field"]: c["expected"] for c in record["checks"]})
    delay, code, body = sim.route(sim.request(case))
    limit_us = sim.LIMIT * 1_000_000
    state = record["state"]
    if state in ("PASS", "FAIL"):
        p.check(delay < sim.LIMIT and delay * 1_000_000 - EARLY_US <= elapsed < limit_us)
        expected = sim.assertions(case, code, json.loads(body))[1]
        p.check(state == ("PASS" if expected["passed"] else "FAIL"))
    else:
        p.check(state in ("TIMEOUT", "CANCELLED"))
        if state == "TIMEOUT":
            p.check(elapsed >= limit_us - EARLY_US)
        expected = interrupted(case)
    base = {key: record[key] for key in (
        "run_id", "project_id", "case_id", "snapshot_sha256", "started_utc",
        "method", "path", "query", "elapsed_us", "state")}
    canonical = dict(schema="synthetic-result-v1", **base, **expected)
    p.check(p.dump(canonical) == p.dump(record))


def folder():
    root = archive._locked() / "generic_reports"
    root.mkdir(mode=0o700, exist_ok=True)
    return root, archive._check(root)


def read(path):
    identity = archive._check(path, False)
    raw = archive.cli._regular_read(path, SIZE)
    p.check(identity == archive._check(path, False))
    record = p.parse(raw.decode(), "报告", SIZE)
    validate(record, path.name)
    p.check(p.dump(record).encode() == raw)
    return record


def history(project, *, reserve=False):
    root, identity = folder()
    rows = []
    with os.scandir(root) as entries:
        for count, entry in enumerate(entries, 1):
            p.check(count <= MAX - int(reserve) and re.fullmatch(p.ID + r"\.json", entry.name))
            record = read(root / entry.name)
            if record["project_id"] == project:
                rows.append(record)
    p.check(folder() == (root, identity))
    return sorted(rows, key=lambda r: r["started_utc"], reverse=True)


def save(record):
    root, identity = folder()
    name = record["run_id"] + ".json"
    validate(record, name)
    payload = p.dump(record).encode()
    p.check(len(payload) <= SIZE)
    history(record["project_id"], reserve=True)
    p.check(folder() == (root, identity))
    target = root / name
    p.check(not os.path.lexists(target))
    temp = root / (record["run_id"] + ".pending")
    with temp.open("xb") as stream:
        p.check(stream.write(payload) == len(payload))
        stream.flush()
        os.fsync(stream.fileno())
    p.check(folder() == (root, identity) and archive._read(temp) == payload)
    archive._move(temp, target)
    p.check(folder() == (root, identity) and p.dump(read(target)) == p.dump(record))


def views(record):
    http = record["http"]
    lines = [LABEL[record["state"]] + " · 本机合成 " + record["state"],
             f"{record['started_utc']} · {record['elapsed_us']} 微秒 · {record['run_id']}",
             f"{record['method']} {record['path']} · 用例 {record['case_id']}",
             f"HTTP 预期 {http['expected']} · 实际 {http['actual'] or '未取得'}"]
    for check in record["checks"]:
        actual = "未检查" if check["present"] is None else (
            p.dump(check["actual"]) if check["present"] else "缺失")
        mark = {True: "✓", False: "✗", None: "—"}[check["passed"]]
        lines.append(f"{mark} {check['field']} 预期 {p.dump(check['expected'])} · 实际 {actual}")
    return "\n".join(lines), json.dumps(record, ensure_ascii=False, indent=2)
