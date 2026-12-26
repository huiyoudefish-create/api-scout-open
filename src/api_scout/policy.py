"""R3 policy: synthetic reviewed GET cases only, never an external URL."""
import re
from . import cases
from .limits import Rejected

TARGETS = frozenset(("air-demo-a", "air-demo-b"))
ROUTE = "/api/air"
MAX_CASES = 30
MAX_RESPONSE = 64 * 1024
CASE_SECONDS = 8
IO_SECONDS = 2


def select(sheet, revision, selected):
    """Recompute the review state from the verified R2 snapshot."""
    if str(sheet["revision"]) != revision:
        raise Rejected("stale_revision")
    contract = sheet["contract"]
    if contract is None or not sheet["approved"]:
        raise Rejected("approve_contract_first")
    cases.validate(contract)
    generated = cases.generate(sheet)
    lookup = {c["case_id"]: c for c in generated}
    ids = selected or [c["case_id"] for c in generated if c["review_status"] == "reviewed"]
    if not ids:
        raise Rejected("no_reviewed_cases")
    if len(ids) > MAX_CASES or len(set(ids)) != len(ids):
        raise Rejected("case_selection_limit")
    result = []
    for key in ids:
        case = lookup.get(key)
        if case is None:
            raise Rejected("unknown_case")
        if case["review_status"] != "reviewed":
            raise Rejected("blocked_case")
        if case["endpoint_id"] != cases.AIR or case["target"] not in TARGETS:
            raise Rejected("unauthorized_target")
        result.append(case)
    return result


def request_spec(case):
    """Fixed, narrow schema; no supplied origin, address, port, paths or headers."""
    if case.get("review_status") != "reviewed":
        raise Rejected("blocked_case")
    if case.get("endpoint_id") != cases.AIR or case.get("target") not in TARGETS:
        raise Rejected("unauthorized_target")
    params = case.get("inputs")
    if not isinstance(params, dict) or not set(params) <= {"stationId", "hour"}:
        raise Rejected("unauthorized_parameters")
    for key, value in params.items():
        pattern = r"[1-9][0-9]{0,2}" if key == "stationId" else r"(?:[01][0-9]|2[0-4])"
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise Rejected("unauthorized_parameters")
    kind = case.get("assertion_kind")
    expected = case.get("expected")
    if kind not in ("status_values", "status_types") or expected is None:
        raise Rejected("unknown_expectation")
    cases._expected({"assertion_kind": kind, "expected": expected})
    return {"target": case["target"], "inputs": dict(params),
            "assertion_kind": kind, "expected": expected}
