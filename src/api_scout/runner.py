"""Fixed, serial R3 execution; no generated code or user-specified destination."""
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from . import mock_api, policy, portable
from .limits import Rejected

TYPES = {str: "string", int: "integer", bool: "boolean", list: "array",
         dict: "object", float: "number", type(None): "null"}


def summarize(value):
    # Only the fixture's bounded primitive values or array shape are retained.
    if type(value) is list:
        return {"type": "array", "length": len(value)}
    if type(value) in (int, bool, type(None)):
        return {"type": TYPES[type(value)], "value": value}
    if type(value) is str and value in ("OK", "PARTIAL", "EMPTY", "MISSING_STATION",
                                       "MISSING_HOUR", "INVALID_HOUR", "UNKNOWN_STATION",
                                       "UNKNOWN_ROUTE", "INVALID_QUERY"):
        return {"type": "string", "value": value}
    return {"type": TYPES.get(type(value), "unknown")}


def matches(value, expected):
    # Python's bool == int is not a correct JSON value assertion.
    return type(value) is type(expected) and value == expected


def compare(spec, observed):
    expected = spec["expected"]
    body = observed["body"]
    checks = [{"field": "http_status", "expected": expected["status"],
               "actual": observed["http_status"], "passed": observed["http_status"] == expected["status"]}]
    for key, wanted in expected["fields"].items():
        present = key in body
        value = body.get(key)
        ok = present and (TYPES.get(type(value)) == wanted if spec["assertion_kind"] == "status_types"
                          else matches(value, wanted))
        checks.append({"field": key, "expected": wanted,
                       "actual": summarize(value) if present else {"type": "missing"}, "passed": ok})
    return checks


_workers = []


def workers_alive():
    _workers[:] = [proc for proc in _workers if proc.poll() is None]
    return bool(_workers)


def execute_case(case):
    start = time.monotonic()
    spec = policy.request_spec(case)
    row = {"case_id": case["case_id"], "revision": case["revision"],
           "contract_version": case["contract_version"], "fixture": mock_api.FIXTURE_VERSION,
           "expected": spec["expected"], "assertion_kind": spec["assertion_kind"]}
    try:
        # Separate process permits an overall deadline even if a peer stalls.
        # stdin receives data only; argv is fixed; no shell, caller URLs or proxy.
        if portable.frozen():
            command, options = portable.worker()
        else:
            command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("worker.py"))]
            options = {}
        with ExitStack() as pipes:
            p = subprocess.Popen(command, **options,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, bufsize=0)
            _workers.append(p)
            pipes.callback(workers_alive)
            try:
                pipes.callback(p.stdin.close)
                pipes.callback(p.stdout.close)
                pipes.callback(p.stderr.close)
                output, diagnostics = p.communicate(
                    json.dumps(case).encode("ascii"), timeout=policy.CASE_SECONDS)
                if b"mock_unfinished" in diagnostics.splitlines():
                    row["cleanup_unconfirmed"] = True
            finally:
                # Popen's context manager can wait indefinitely on exit.
                if p.poll() is None:
                    try:
                        p.kill()
                    except OSError:
                        # Still check for exit without masking cancellation.
                        pass
                    try:
                        p.wait(timeout=1)
                        _workers.remove(p)
                    except (OSError, subprocess.TimeoutExpired):
                        row["cleanup_unconfirmed"] = True
                        if sys.stderr is not None:
                            print("worker cleanup unconfirmed", file=sys.stderr)
        if p.returncode or len(output) > policy.MAX_RESPONSE + 1024:
            row.update(outcome="error", error_class="worker_error")
        else:
            observed = json.loads(output)
            if observed.get("status") != "observed":
                allowed = {"redirect_refused", "invalid_content_type", "response_limit", "invalid_json",
                           "invalid_response", "mock_unfinished", "timeout", "transport_error", "worker_rejected"}
                error = observed.get("error_class")
                row.update(outcome="error", error_class=error if error in allowed else "worker_error")
            elif observed.get("requests_seen") != 1:
                row.update(outcome="error", error_class="mock_request_count")
            else:
                checks = compare(spec, observed)
                row.update(outcome="pass" if all(x["passed"] for x in checks) else "fail",
                           requests_seen=1, checks=checks)
    except subprocess.TimeoutExpired:
        row.update(outcome="error", error_class="overall_timeout")
    except (OSError, ValueError, KeyError, TypeError):
        row.update(outcome="error", error_class="worker_error")
    row["duration_ms"] = round((time.monotonic() - start) * 1000)
    return row


def run_sheet(sheet, revision, selected, *, cancelled=None, progress=None, on_result=None):
    plan = policy.select(sheet, revision, selected)
    rows = []
    for index, case in enumerate(plan):
        try:
            # Finish and reap any active worker before honouring a UI stop.
            if cancelled and cancelled():
                raise KeyboardInterrupt
            rows.append(execute_case(case))
        except KeyboardInterrupt:
            rows.append({"case_id": case["case_id"], "outcome": "cancelled"})
            rows.extend({"case_id": c["case_id"], "outcome": "skipped"} for c in plan[index + 1:])
            break
        if progress:
            progress(index + 1, len(plan), case["case_id"], rows[-1]["outcome"])
        if on_result:
            # A desktop preview must not be able to mutate final results.
            on_result(index + 1, len(plan), deepcopy(rows[-1]))
    totals = {kind: sum(row["outcome"] == kind for row in rows)
              for kind in ("pass", "fail", "error", "cancelled", "skipped")}
    return {"format": "api-scout.run.v1", "sheet_id": sheet["sheet_id"], "revision": sheet["revision"],
            "contract_version": sheet["contract"]["version"], "fixture": mock_api.FIXTURE_VERSION,
            "contract_sha256": hashlib.sha256(json.dumps(sheet["contract"], sort_keys=True,
              separators=(",", ":")).encode("ascii")).hexdigest(), "total": len(plan),
            "counts": totals, "results": rows}
