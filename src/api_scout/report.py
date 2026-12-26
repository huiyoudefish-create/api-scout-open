"""Offline views of a trusted R3 result and its verified R2 snapshot."""
from datetime import datetime, timezone
from html import escape
import json
import platform
import re
import secrets
import stat

from . import cases
from .cli import _check, _project_root
from .limits import Rejected


def build(result, sheet):
    # Reuse only R3's fixed fields and summaries. Never serialize the sheet,
    # request, raw worker observations, diagnostic output or exception text.
    plan = {case["case_id"]: case for case in cases.generate(sheet)}
    rows = []
    for source in result["results"]:
        case = plan[source["case_id"]]
        outcome = source["outcome"]
        row = {key: case[key] for key in ("case_id", "revision", "assertion_kind", "expected")}
        checks = [{key: item[key] for key in ("field", "actual", "passed")}
                  for item in source.get("checks", [])]
        row.update(outcome=outcome, duration_ms=source.get("duration_ms"),
                   checks=checks, error_class=source.get("error_class"),
                   cleanup_unconfirmed=bool(source.get("cleanup_unconfirmed")))
        if outcome == "fail":
            row["error_class"] = "assertion_mismatch"
        if outcome == "cancelled":
            # R3 cannot certify worker cleanup when interrupted.
            row["cleanup_unconfirmed"] = True
        rows.append(row)
    counts = {kind: sum(r["outcome"] == kind for r in rows)
              for kind in ("pass", "fail", "error", "cancelled", "skipped")}
    if not rows or counts != result["counts"] or sum(counts.values()) != len(rows) or len(rows) != result["total"]:
        raise Rejected("invalid_report")
    return {
        "format": "api-scout.report.v1", "source_format": result["format"],
        "tool_version": "0.1.0.dev1",
        "run_id": secrets.token_hex(16), "created_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {"os": platform.system(), "python": platform.python_version()},
        **{k: result[k] for k in ("sheet_id", "revision", "contract_version",
                                  "contract_sha256", "fixture", "total")},
        "counts": counts, "results": rows,
    }


def render(data):
    def show(value):
        return escape(json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value)

    header = "".join(f"<dt>{show(k)}</dt><dd>{show(v)}</dd>"
                     for k, v in data.items() if k != "results")
    rows = []
    for row in data["results"]:
        warning = "资源清理未确认" if row["cleanup_unconfirmed"] else ""
        cells = (row["case_id"], row["revision"], row["outcome"], row["duration_ms"],
                 row["assertion_kind"], row["expected"], row["checks"] or "无结果",
                 row["error_class"] or "", warning)
        rows.append("<tr>" + "".join(f"<td>{show(v)}</td>" for v in cells) + "</tr>")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'">
<title>API Scout · 本地运行报告</title>
<h1>API Scout · 本地运行报告</h1><dl>{header}</dl>
<p>passed 为 false 表示该项与预期不符。耗时 null 表示未测量。</p>
<table border="1"><thead><tr><th>用例</th><th>修订</th><th>状态</th><th>毫秒</th>
<th>断言</th><th>预期</th><th>实际摘要与判断</th><th>原因</th><th>提示</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></html>"""


def save(data, *, desktop=False):
    key = data["run_id"]
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise Rejected("invalid_run_id")
    files = {"report.html": render(data),
             "report.json": json.dumps(data, ensure_ascii=False, indent=2) + "\n"}
    if desktop:
        from .archive import storage
        parent = storage() / "reports"
    else:
        parent = _project_root() / "reports"
    parent.mkdir(mode=0o700, exist_ok=True)
    _check(parent, stat.S_ISDIR)
    folder = parent / key
    folder.mkdir(mode=0o700)  # Exclusive reservation, including against dangling links.
    created = []
    try:
        _check(folder, stat.S_ISDIR)
        for name, content in files.items():
            path = folder / name
            with path.open("x", encoding="utf-8") as stream:
                created.append(path)
                stream.write(content)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return "reports/" + key
