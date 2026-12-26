"""R1 projection onto a closed vocabulary for a fictional air-quality API."""
import re
from urllib.parse import parse_qsl, urlsplit

from .limits import MAX_BODY, MAX_FIELDS, Rejected, decode

# These are the only source-dependent names allowed in an output schema.
FIELDS = frozenset((
    "stationId", "station", "date", "hour", "start", "end", "metric", "page",
    "size", "unit", "data", "items", "value", "aqi", "pm25", "pm10", "code",
    "status", "total", "available", "temperature", "humidity", "missing",
    "time", "error", "message", "name", "id", "limit", "offset", "city",
))
ROUTES = frozenset(("/api/air", "/api/stations", "/api/weather"))
METHODS = frozenset(("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"))
UNKNOWN = {"type": "unknown"}


def _destination(raw):
    if not isinstance(raw, str) or not raw:
        raise Rejected("missing_url")
    if len(raw) > 8192:
        raise Rejected("url_limit")
    if not raw.isascii() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
        raise Rejected("unsafe_url")
    try:
        parts = urlsplit(raw)
    except ValueError:
        raise Rejected("unsafe_url") from None
    if (not raw.startswith("https://api.scout.test/") or parts.scheme != "https"
            or parts.netloc != "api.scout.test" or "#" in raw or "\\" in raw):
        raise Rejected("unsafe_url")
    # Never emit a path fragment we have not explicitly approved.
    if parts.path in ROUTES:
        route = parts.path
    elif re.fullmatch(r"/api/stations/[0-9]{1,12}", parts.path):
        route = "/api/stations/{id}"
    else:
        raise Rejected("unsafe_path")
    if parts.query.count("&") + 1 > MAX_FIELDS:
        raise Rejected("query_limit")
    if re.search(r"%(?![0-9A-Fa-f]{2})", parts.query):
        raise Rejected("bad_query")
    try:
        names = {k for k, _ in parse_qsl(parts.query, keep_blank_values=True,
                                        max_num_fields=MAX_FIELDS, errors="strict")}
    except (ValueError, UnicodeError):
        raise Rejected("bad_query") from None
    return route, names


def _query(request, names, flags):
    pairs = request.get("queryString")
    if "queryString" in request:
        if not isinstance(pairs, list):
            raise Rejected("bad_query")
        if len(pairs) > MAX_FIELDS:
            raise Rejected("query_limit")
        declared = set()
        for pair in pairs:
            if not isinstance(pair, dict) or not isinstance(pair.get("name"), str):
                raise Rejected("bad_query")
            if not isinstance(pair.get("value"), str):
                raise Rejected("bad_query")
            declared.add(pair["name"])
        if declared != names:
            raise Rejected("query_mismatch")
    if names - FIELDS:
        flags.add("fields_omitted")
    # Wire values are strings. Do not guess domain types from a captured value.
    return {name: "string" for name in sorted(names & FIELDS)}


def _shape(value, flags, budget):
    budget[0] -= 1
    if budget[0] < 0:
        raise Rejected("schema_limit")
    if isinstance(value, dict):
        if len(value) > MAX_FIELDS:
            raise Rejected("schema_limit")
        if value.keys() - FIELDS:
            flags.add("fields_omitted")
        fields = {k: _shape(value[k], flags, budget) for k in sorted(value.keys() & FIELDS)}
        return {"type": "object", "fields": fields}
    if isinstance(value, list):
        if not value:
            flags.add("empty_array")
            return {"type": "array", "items": UNKNOWN}
        item = _shape(value[0], flags, budget)
        for child in value[1:]:
            if _shape(child, flags, budget) != item:
                flags.add("mixed_array")
                item = UNKNOWN
                break
        return {"type": "array", "items": item}
    return {"type": {type(None): "null", bool: "boolean", str: "string",
                     int: "integer", float: "number"}[type(value)]}


def _body(block, flags, remaining):
    if not isinstance(block, dict) or "text" not in block:
        flags.add("body_unknown")
        return UNKNOWN
    mime = block.get("mimeType")
    if (not isinstance(mime, str) or mime.partition(";")[0].strip().lower() != "application/json"
            or "encoding" in block):
        flags.add("body_unknown")
        return UNKNOWN
    text = block["text"]
    if not isinstance(text, str):
        raise Rejected("bad_body")
    if len(text) > MAX_BODY or len(text.encode("utf-8", errors="replace")) > MAX_BODY:
        raise Rejected("body_limit")
    try:
        obj = decode(text)
    except Rejected as exc:
        if exc.args[0] == "bad_json":
            raise Rejected("bad_body") from None
        raise
    # Bound work per body and across all embedded JSON texts in the same file.
    allowance = min(2048, remaining[0])
    budget = [allowance]
    try:
        return _shape(obj, flags, budget)
    finally:
        remaining[0] -= allowance - budget[0]


def project(entry, remaining):
    if not isinstance(entry, dict) or not isinstance(entry.get("request"), dict):
        raise Rejected("missing_request")
    req = entry["request"]
    method = req.get("method")
    if not isinstance(method, str) or method not in METHODS:
        raise Rejected("bad_method")
    route, names = _destination(req.get("url"))
    flags = set()
    query = _query(req, names, flags)
    body = _body(req["postData"], flags, remaining) if "postData" in req else None
    response = entry.get("response")
    if response is not None and not isinstance(response, dict):
        raise Rejected("bad_response")
    response = response or {}
    status = response.get("status")
    if type(status) is not int or not 100 <= status <= 599:
        status = None
        flags.add("status_unknown")
    result = _body(response.get("content"), flags, remaining)
    if "headers" in req or "cookies" in req or "headers" in response or "cookies" in response:
        flags.add("metadata_omitted")
    return dict(method=method, route_candidate=route, query=query, request_body=body,
                observed_status=status, response=result, flags=sorted(flags))
