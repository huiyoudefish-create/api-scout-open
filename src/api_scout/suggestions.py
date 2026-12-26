"""R6.0 offline test double. Only canonical R2 projections may leave this module."""
import json
from threading import Thread
from time import monotonic

from . import cases
from .limits import Rejected, decode

MAX_BYTES = 4096
TIMEOUT = 0.25


def _simulate(request):
    return request


def _check_depth(node, depth=0):
    if isinstance(node, (list, dict)):
        if depth >= 3:
            raise Rejected("depth")
        for child in node.values() if isinstance(node, dict) else node:
            _check_depth(child, depth + 1)


def _validate(raw, allowed):
    if type(raw) is not bytes:
        raise Rejected("type")
    if len(raw) > MAX_BYTES:
        raise Rejected("size")
    if not raw.strip():
        raise Rejected("empty")
    try:
        rows = decode(raw.decode("utf8"))
    except UnicodeDecodeError:
        raise Rejected("bad_json") from None
    _check_depth(rows)
    if type(rows) is not list or len(rows) > len(cases.RULES):
        raise Rejected("schema")
    if not rows:
        raise Rejected("empty")
    selected = {}
    for row in rows:
        if type(row) is not dict or type(row.get("rule")) is not str:
            raise Rejected("schema")
        name = row["rule"]
        if name not in allowed:
            raise Rejected("unsupported")
        # All reference leaves are strings. Equality checks exact keys,
        # sorted field names, category and fixed rationale together.
        if row != allowed[name]:
            raise Rejected("mismatch")
        if name in selected:
            raise Rejected("duplicate")
        selected[name] = allowed[name]
    return list(selected.values())


def _query(request):
    replies = []

    def invoke():
        try:
            replies.append(_simulate(request))
        except Exception:
            return  # Never expose provider exceptions.

    worker = Thread(target=invoke, daemon=True)
    worker.start()
    worker.join(TIMEOUT)
    if worker.is_alive():
        raise Rejected("timeout")
    if not replies:
        raise Rejected("provider")
    return replies[0]


def suggest(sheet, revision):
    """Called only after strict review.restore. No writable handles or runner."""
    if revision != str(sheet["revision"]):
        raise Rejected("stale_revision")
    if not sheet["approved"]:
        raise Rejected("approve_contract_first")
    allowed = {
        c["rule"]: {"category": c["category"], "rule": c["rule"],
                    "fields": sorted(c["expected"]["fields"]), "reason": c["reason"]}
        for c in cases.generate(sheet) if c["review_status"] != "blocked"
    }
    if not allowed:
        raise Rejected("no_evidence")
    start = monotonic()
    failure = None
    try:
        rows = _validate(_query(json.dumps(list(allowed.values())).encode()), allowed)
    except (Rejected, RuntimeError) as exc:
        failure = exc.args[0] if isinstance(exc, Rejected) else "provider"
        rows = list(allowed.values())
    return {"format": "api-scout.suggestions.v1", "simulated": True,
            "provider": "echo-v1", "attempts": 1, "simulated_cost": 0,
            "elapsed_ms": round((monotonic() - start) * 1000, 3),
            "source": "r2-rules" if failure else "simulated",
            "revision": sheet["revision"], "contract_version": sheet["contract"]["version"],
            "rejected": bool(failure), "failure": failure, "review_required": True,
            "execution_enabled": False, "candidates": rows}
