"""FR-05/06. Pure rules for one fictional query contract. No execution semantics."""
from .limits import Rejected

AIR = "GET /api/air"
CONTRACT_FORMAT = "api-scout.air-contract.v1"
# Stable IDs are independent of JSON key order and the presence of other rules.
RULES = {
    "complete": ("AIR-01", "normal", "Query a complete hour"),
    "partial": ("AIR-02", "normal", "Distinguish partial data from an empty hour"),
    "empty": ("AIR-03", "normal", "Query an hour with no records"),
    "no_station": ("AIR-04", "abnormal", "Omit the required stationId"),
    "no_hour": ("AIR-05", "abnormal", "Omit the required hour"),
    "minimum": ("AIR-06", "boundary", "Use the lower inclusive hour bound"),
    "maximum": ("AIR-07", "boundary", "Use the upper inclusive hour bound"),
    "above_max": ("AIR-08", "boundary", "Use one hour above the upper bound"),
}
CODES = ("OK", "PARTIAL", "EMPTY", "MISSING_STATION", "MISSING_HOUR", "INVALID_HOUR")
FIELD_TYPES = {"code": "string", "total": "integer", "missing": "boolean", "data": "array"}


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def _require(ok):
    if not ok:
        raise Rejected("bad_contract")


def _expected(rule):
    kind = rule.get("assertion_kind")
    expected = rule.get("expected")
    _require(kind in (None, "status_values", "status_types"))
    if expected is None:
        return
    _require(isinstance(expected, dict) and set(expected) == {"status", "fields"})
    _require(integer(expected["status"], 100, 599))
    fields = expected["fields"]
    _require(isinstance(fields, dict) and fields and fields.keys() <= FIELD_TYPES.keys())
    for key, value in fields.items():
        if kind == "status_types":
            _require(value == FIELD_TYPES[key])
        elif key == "total":
            _require(integer(value, 0, 1000))
        elif key == "missing":
            _require(type(value) is bool)
        elif key == "code":
            _require(value in CODES)
        else:
            _require(value == [])


def _unpaired(rule):
    return (rule["assertion_kind"] is None) != (rule["expected"] is None)


def has_unpaired_rule(contract):
    return any(_unpaired(rule) for rule in contract["rules"].values())


def _require_paired(contract):
    if contract is not None and has_unpaired_rule(contract):
        raise Rejected("unpaired_expectation")


def validate(contract, *, legacy_snapshot=False):
    """Only finite fixture labels and synthetic business values may be echoed."""
    _require(isinstance(contract, dict) and set(contract) == {
        "format", "version", "target", "method", "route", "stationId", "hours", "rules"
    })
    _require(contract["format"] == CONTRACT_FORMAT and integer(contract["version"], 1, 999999))
    _require(contract["target"] in ("air-demo-a", "air-demo-b"))
    _require(contract["method"] == "GET" and contract["route"] == "/api/air")
    _require(integer(contract["stationId"], 1, 999))
    hours = contract["hours"]
    _require(isinstance(hours, list) and len(hours) == 2
             and all(integer(h, 0, 23) for h in hours) and hours[0] < hours[1])
    rules = contract["rules"]
    _require(isinstance(rules, dict) and rules and rules.keys() <= RULES.keys())
    requests = set()
    for name, rule in rules.items():
        fields = {"expected", "assertion_kind"}
        if name in ("complete", "partial", "empty", "no_station"):
            fields.add("hour")
        _require(isinstance(rule, dict) and set(rule) == fields)
        if "hour" in fields:
            _require(integer(rule["hour"], *hours))
        # Old snapshots still undergo all original field and value checks.
        if not legacy_snapshot and _unpaired(rule):
            raise Rejected("unpaired_expectation")
        _expected(rule)
        # Two business scenarios cannot give the same synthetic request two meanings.
        identity = tuple(sorted(_inputs(contract, name, rule).items()))
        if identity in requests:
            raise Rejected("duplicate_contract_input")
        requests.add(identity)
    return contract


def _inputs(contract, name, rule):
    low, high = contract["hours"]
    hour = {"minimum": low, "maximum": high, "above_max": high + 1}.get(name, rule.get("hour"))
    params = {}
    if name != "no_station":
        params["stationId"] = str(contract["stationId"])
    if name != "no_hour":
        params["hour"] = f"{hour:02d}"
    return params


def _status(sheet, case_id, endpoint, rule):
    if not endpoint["accepted"]:
        return "blocked", "incomplete_observations"
    if rule["expected"] is None or rule["assertion_kind"] is None:
        return "blocked", "unknown_expectation"
    if not sheet["approved"]:
        return "draft", "contract_pending"
    if case_id not in sheet["confirmed"]:
        return "draft", "case_pending"
    return "reviewed", None


def generate(sheet):
    """Derive current status on every read. No stored 'reviewed' field is trusted."""
    contract = sheet["contract"]
    cases = []
    for number, endpoint in enumerate(sheet["evidence"], 1):
        common = {"endpoint_id": endpoint["endpoint_id"], "revision": sheet["revision"]}
        if not contract or endpoint["endpoint_id"] != AIR:
            cases.append({**common, "case_id": f"UNBOUND-{number:02d}", "category": "unknown",
                          "target": None, "contract_version": None, "inputs": None,
                          "expected": None, "assertion_kind": None, "reason": "no_contract",
                          "review_status": "blocked", "blocked_by": "no_contract"})
            continue
        for name, (case_id, category, reason) in RULES.items():
            rule = contract["rules"].get(name)
            if rule is None:
                continue
            status, why = _status(sheet, case_id, endpoint, rule)
            cases.append({**common, "case_id": case_id, "category": category,
                          "target": contract["target"], "contract_version": contract["version"],
                          "rule": name, "reason": reason, "inputs": _inputs(contract, name, rule),
                          "expected": rule["expected"], "assertion_kind": rule["assertion_kind"],
                          "review_status": status, "blocked_by": why})
    return cases


def revise(sheet, contract):
    """A replacement proposal always invalidates both levels of review."""
    validate(contract)
    if not any(e["endpoint_id"] == AIR for e in sheet["evidence"]):
        raise Rejected("contract_mismatch")
    if sheet["contract"] and contract["version"] <= sheet["contract"]["version"]:
        raise Rejected("increase_contract_version")
    sheet.update(contract=contract, revision=sheet["revision"] + 1, approved=False, confirmed=[])


def approve(sheet, version):
    _require_paired(sheet["contract"])
    if not sheet["contract"] or str(sheet["contract"]["version"]) != version:
        raise Rejected("check_contract_version")
    if not any(c["review_status"] != "blocked" for c in generate(sheet)):
        raise Rejected("nothing_reviewable")
    sheet["approved"] = True


def confirm(sheet, case_id, revision):
    _require_paired(sheet["contract"])
    if str(sheet["revision"]) != revision:
        raise Rejected("stale_revision")
    case = next((c for c in generate(sheet) if c["case_id"] == case_id), None)
    if case is None:
        raise Rejected("unknown_case")
    if case["review_status"] == "blocked":
        raise Rejected("blocked_case")
    if not sheet["approved"]:
        raise Rejected("approve_contract_first")
    if case_id not in sheet["confirmed"]:
        sheet["confirmed"].append(case_id)
