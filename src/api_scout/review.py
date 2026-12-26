"""Local R2 review snapshots. No HTTP origin, credentials, or runnable code."""
import hashlib
import json
import re

from . import cases
from .catalog import DIMENSIONS, evidence
from .limits import MAX_ENTRIES, Rejected, decode
from .sanitize import METHODS, ROUTES

FORMAT = "api-scout.review.v1"
FLAGS = {"body_unknown", "status_unknown", "empty_array", "mixed_array",
         "fields_omitted", "metadata_omitted"}
ENDPOINTS = {f"{m} {p}" for m in METHODS for p in ROUTES | {"/api/stations/{id}"}}


def json_input(raw):
    try:
        return decode(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise Rejected("bad_utf8") from None


def create(result, contract):
    sheet = dict(format=FORMAT, sheet_id=result["batch_id"], evidence=evidence(result),
                 contract=None, revision=0, approved=False, confirmed=[])
    if contract is not None:
        cases.revise(sheet, contract)
    else:
        sheet["revision"] = 1
    return sheet


def _digest(sheet):
    # Detect accidental edits. This is not authentication of a local reviewer.
    canonical = json.dumps(sheet, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def freeze(sheet):
    return json.dumps({"sheet": sheet, "checksum": _digest(sheet)}, indent=2).encode("ascii")


def _require(ok):
    if not ok:
        raise Rejected("invalid_snapshot")


def _check_evidence(index, sheet_id):
    _require(isinstance(index, list) and 1 <= len(index) <= len(ENDPOINTS))
    seen, sources = set(), set()
    for entry in index:
        _require(isinstance(entry, dict) and set(entry) == {
            "endpoint_id", "source_ids", "accepted", "flags", "conflicts"
        })
        endpoint = entry["endpoint_id"]
        _require(isinstance(endpoint, str) and endpoint in ENDPOINTS and endpoint not in seen)
        seen.add(endpoint)
        for key, allowed in (("flags", FLAGS), ("conflicts", DIMENSIONS)):
            labels = entry[key]
            _require(isinstance(labels, list) and len(labels) <= len(allowed)
                     and all(isinstance(s, str) and s in allowed for s in labels))
        ids = entry["source_ids"]
        _require(isinstance(ids, list) and ids and cases.integer(entry["accepted"], 0, len(ids)))
        for ref in ids:
            _require(isinstance(ref, str) and re.fullmatch(sheet_id + r":F0[1-8]:obs-[0-9]{4}", ref)
                     and ref not in sources)
            sources.add(ref)
    _require(len(sources) <= MAX_ENTRIES)
    return seen


def restore(raw, sheet_id, *, legacy_snapshot=False):
    # Revalidate persisted labels before they can be printed. Only the CLI may
    # replace a review snapshot; a modified document is never auto-confirmed.
    envelope = json_input(raw)
    _require(isinstance(envelope, dict) and set(envelope) == {"sheet", "checksum"})
    sheet = envelope["sheet"]
    _require(isinstance(sheet, dict) and set(sheet) == {
        "format", "sheet_id", "evidence", "contract", "revision", "approved", "confirmed"
    })
    _require(envelope["checksum"] == _digest(sheet))
    _require(sheet["format"] == FORMAT and sheet["sheet_id"] == sheet_id)
    _require(cases.integer(sheet["revision"], 1, 1000000) and type(sheet["approved"]) is bool)
    seen = _check_evidence(sheet["evidence"], sheet_id)
    if sheet["contract"] is not None:
        cases.validate(sheet["contract"], legacy_snapshot=legacy_snapshot)
        _require(cases.AIR in seen)
    else:
        _require(not sheet["approved"])
    ids = sheet["confirmed"]
    _require(isinstance(ids, list) and len(ids) <= len(cases.RULES)
             and all(isinstance(item, str) for item in ids))
    reviewed = {c["case_id"] for c in cases.generate(sheet) if c["review_status"] == "reviewed"}
    _require(len(ids) == len(reviewed) and set(ids) == reviewed)
    return sheet


def view(sheet):
    contract = sheet["contract"]
    state = "missing" if not contract else ("approved" if sheet["approved"] else "proposal")
    if contract and cases.has_unpaired_rule(contract):
        state = "legacy_read_only"
    return {"format": "api-scout.cases.v1", "sheet_id": sheet["sheet_id"],
            "revision": sheet["revision"], "execution_enabled": False,
            "contract_status": state, "contract": contract, "evidence": sheet["evidence"],
            "cases": cases.generate(sheet)}
