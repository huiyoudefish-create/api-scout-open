"""Inspect one synthetic HAR in memory. Never keep the source document in a report."""
from .limits import MAX_BYTES, MAX_ENTRIES, MAX_SHAPE_NODES, Rejected, decode
from .sanitize import project

UNCERTAIN = frozenset(("body_unknown", "status_unknown", "empty_array", "mixed_array"))


def inspect(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise Rejected("file_limit")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Rejected("bad_utf8") from None
    if not text.strip():
        raise Rejected("empty_file")
    document = decode(text)
    if not isinstance(document, dict) or document.get("_apiScoutSynthetic") is not True:
        raise Rejected("synthetic_only")
    log = document.get("log")
    if not isinstance(log, dict) or log.get("version") != "1.2":
        raise Rejected("bad_log")
    entries = log.get("entries")
    if not isinstance(entries, list) or not entries:
        raise Rejected("missing_entries")
    if len(entries) > MAX_ENTRIES:
        raise Rejected("entry_limit")

    counts = dict(total=len(entries), accepted=0, incomplete=0, rejected=0)
    rows = []
    remaining = [MAX_SHAPE_NODES]
    for number, entry in enumerate(entries, 1):
        row = {"source_id": f"obs-{number:04d}"}
        try:
            data = project(entry, remaining)
        except Rejected as exc:
            code = exc.args[0]
            # No partial report after hitting a resource limit.
            if code.endswith("_limit"):
                raise
            row.update(state="rejected", reason=code)
        else:
            state = "incomplete" if UNCERTAIN.intersection(data["flags"]) else "accepted"
            row.update(state=state, **data)
        counts[row["state"]] += 1
        rows.append(row)
    return {"format": "api-scout.r1.v1", "source": "synthetic-har-1.2",
            "counts": counts, "observations": rows}
