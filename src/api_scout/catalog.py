"""FR-04. Group R1 projections without merging incompatible observations."""
import json

from .ingest import inspect
from .limits import MAX_BYTES, MAX_ENTRIES, Rejected

DIMENSIONS = ("query", "request_body", "observed_status", "response")
MAX_IMPORTS = 8


def catalog(batch, sources):
    """Consume raw *synthetic* files through R1, one at a time. No source paths."""
    groups = {}
    imports, rejected = [], []
    byte_count = count = shape_bytes = 0
    for number, raw in enumerate(sources, 1):
        byte_count += len(raw)
        if byte_count > MAX_BYTES or number > MAX_IMPORTS:
            raise Rejected("batch_limit")
        report = inspect(raw)
        count += report["counts"]["total"]
        if count > MAX_ENTRIES:
            raise Rejected("entry_limit")
        prefix = f"{batch}:F{number:02d}"
        imports.append({"import_id": prefix, "counts": report["counts"]})
        for row in report["observations"]:
            source = prefix + ":" + row["source_id"]
            if row["state"] == "rejected":
                rejected.append({"source_id": source, "reason": row["reason"]})
                continue
            key = row["method"], row["route_candidate"]
            variants = groups.setdefault(key, {})
            shape = {name: row[name] for name in DIMENSIONS}
            identity = json.dumps(shape, sort_keys=True, separators=(",", ":"))
            shape_bytes += len(identity)
            if shape_bytes > MAX_BYTES:
                raise Rejected("batch_shape_limit")
            variant = variants.setdefault(identity, {**shape, "observations": []})
            variant["observations"].append(
                {"source_id": source, "state": row["state"], "flags": row["flags"]}
            )

    endpoints = []
    for method, route in sorted(groups):
        variants = list(groups[method, route].values())
        differences = [name for name in DIMENSIONS
                       if any(v[name] != variants[0][name] for v in variants[1:])]
        endpoints.append({
            "endpoint_id": f"{method} {route}", "method": method, "route": route,
            "count": sum(len(v["observations"]) for v in variants),
            "conflicts": differences, "variants": variants,
        })
    return {"format": "api-scout.catalog.v1", "batch_id": batch, "imports": imports,
            "total": count, "endpoint_count": len(endpoints), "endpoints": endpoints,
            "rejected": rejected}


def evidence(result):
    """Small, value-free index for review. Never use observed responses as expectations."""
    if result["rejected"]:
        raise Rejected("rejected_entries")
    if not result["endpoints"]:
        raise Rejected("no_endpoints")
    index = []
    for endpoint in result["endpoints"]:
        rows = [row for variant in endpoint["variants"] for row in variant["observations"]]
        index.append({
            "endpoint_id": endpoint["endpoint_id"],
            "source_ids": [row["source_id"] for row in rows],
            "accepted": sum(row["state"] == "accepted" for row in rows),
            "flags": sorted({flag for row in rows for flag in row["flags"]}),
            "conflicts": endpoint["conflicts"],
        })
    return index
