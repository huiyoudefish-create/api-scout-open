"""Offline structural comparison and data-only export for synthetic fixtures."""
import hashlib
import re

from . import policy, review
from .catalog import catalog
from .limits import Rejected
from .sanitize import FIELDS, ROUTES

SAMPLES = {
    "air": "98221ac872ea88fab74a050b778747267031f1f3c5442ac57aa901f3ba466996",
    "arrays": "2fb3164b3538af7a6551b6cbc6ce8254e912283ef78794ed222505cb0e397ce5",
    "missing": "797feca142a404fe955d7098436a835d8147114bc5756f43873c1a86b4ced643",
}
STATION = "/api/stations/{id}"
SCALARS = ("boolean", "integer", "number", "string")


def dataset(sheet, revision, selected):
    if not selected:
        raise Rejected("select_cases")
    rows = []
    for case in policy.select(sheet, revision, selected):
        spec = policy.request_spec(case)
        rows.append({"case_id": case["case_id"], "method": "GET", "route": policy.ROUTE,
                     "inputs": spec["inputs"], "assertion_kind": spec["assertion_kind"],
                     "expected": spec["expected"]})
    return {"format": "api-scout.dataset.v1", "revision": sheet["revision"],
            "contract_version": sheet["contract"]["version"], "cases": rows}


def _require(condition):
    if not condition:
        raise Rejected("unsupported_openapi")


def _object(value, *keys):
    _require(isinstance(value, dict) and set(value) == set(keys))


def _mapping(value, maximum):
    _require(isinstance(value, dict) and 1 <= len(value) <= maximum)
    return value.items()


def _schema(node, allow_null, depth=0):
    _require(depth <= 6 and isinstance(node, dict))
    kind = node.get("type")
    if kind == "object":
        _object(node, "type", "properties")
        for name, child in _mapping(node["properties"], 24):
            _require(name in FIELDS)
            _schema(child, allow_null, depth + 1)
    elif kind == "array":
        _object(node, "type", "items")
        _schema(node["items"], allow_null, depth + 1)
    else:
        _object(node, "type")
        _require(kind in SCALARS or (allow_null and kind == "null"))


def _operation(op, station, allow_null):
    _object(op, "parameters", "responses")
    params = op["parameters"]
    _require(isinstance(params, list) and len(params) <= 12)
    path_id = False
    query = {}
    for param in params:
        _object(param, "name", "in", "required", "schema")
        name = param["name"]
        _require(isinstance(name, str) and name in FIELDS and type(param["required"]) is bool)
        _object(param["schema"], "type")
        kind = param["schema"]["type"]
        _require(kind in SCALARS)
        if param["in"] == "path":
            _require(station and not path_id and name == "id" and param["required"] and kind == "string")
            path_id = True
        else:
            _require(param["in"] == "query" and name not in query)
            query[name] = (kind, param["required"])
    _require(path_id == station)
    statuses = {}
    for status, response in _mapping(op["responses"], 8):
        _require(re.fullmatch("[1-5][0-9]{2}", status))
        _object(response, "description", "content")
        _require(response["description"] == "synthetic")
        _object(response["content"], "application/json")
        media = response["content"]["application/json"]
        _object(media, "schema")
        _schema(media["schema"], allow_null)
        statuses[int(status)] = media["schema"]
    return query, statuses


def _parse(raw):
    doc = review.json_input(raw)
    _object(doc, "openapi", "info", "paths")
    version = doc["openapi"]
    _require(isinstance(version, str) and re.fullmatch(r"3\.[01]\.[0-9]", version))
    info = doc["info"]
    _object(info, "title", "version")
    label = info["version"]
    _require(info["title"] == "air-demo" and isinstance(label, str)
             and re.fullmatch("[1-9][0-9]{0,5}", label))
    endpoints = {}
    for route, methods in _mapping(doc["paths"], 4):
        _require(route in ROUTES or route == STATION)
        for method, op in _mapping(methods, 2):
            _require(method in ("get", "post"))
            endpoints[method.upper() + " " + route] = _operation(
                op, route == STATION, version.startswith("3.1."))
    return {"sample": "air-demo", "openapi": version, "version": label,
            "sha256": hashlib.sha256(raw).hexdigest()}, endpoints


def _fields(schema, seen, path, emit):
    kind, actual = schema["type"], seen["type"]
    if actual == "unknown":
        emit("field_unknown", path)
    elif kind == "number" and actual == "integer":
        return
    elif kind != actual:
        emit("field_type", path, kind, actual)
    elif kind == "array":
        _fields(schema["items"], seen["items"], path + "[]", emit)
    elif kind == "object":
        props, fields = schema["properties"], seen["fields"]
        for name in sorted(props.keys() | fields.keys()):
            child = path + "." + name
            if name not in fields:
                emit("field_unobserved", child)
            elif name not in props:
                emit("field_undeclared", child)
            else:
                _fields(props[name], fields[name], child, emit)


def _compare_operation(operation, variants, emit):
    query, statuses = operation
    observed = set()
    for variant in variants:
        actual = variant["query"]
        for name in sorted(query.keys() | actual.keys()):
            if name not in query:
                emit("query_undeclared", name)
            elif name not in actual:
                emit("query_missing" if query[name][1] else "query_unobserved", name)
            elif query[name][0] != "string":
                # HAR query strings do not establish the logical parameter type.
                emit("query_type_unknown", name, query[name][0], "string")
        status = variant["observed_status"]
        if status is None:
            emit("status_unknown")
        elif status not in statuses:
            emit("status_undeclared", str(status))
        else:
            observed.add(status)
            _fields(statuses[status], variant["response"], str(status), emit)
    for status in sorted(statuses.keys() - observed):
        emit("status_unobserved", str(status))


def compare(raw, sample, observations):
    source, declared = _parse(raw)
    digest = hashlib.sha256(observations.replace(b"\r\n", b"\n")).hexdigest()
    if digest != SAMPLES.get(sample):
        raise Rejected("unknown_sample")
    result = catalog("0" * 16, [observations])
    seen = {e["endpoint_id"]: e["variants"] for e in result["endpoints"]}
    differences, unknown = [], []
    for endpoint in sorted(declared.keys() | seen.keys()):
        def emit(code, field=None, expected=None, actual=None):
            item = {"endpoint": endpoint, "code": code, "field": field,
                    "declared_type": expected, "observed_type": actual}
            bucket = unknown if code.endswith(("_unknown", "_unobserved")) else differences
            bucket.append(item)

        if endpoint not in declared:
            emit("endpoint_undeclared")
        elif endpoint not in seen:
            emit("endpoint_unobserved")
        else:
            _compare_operation(declared[endpoint], seen[endpoint], emit)
    return {"format": "api-scout.comparison.v1", "source": source, "observations": sample,
            "counts": result["imports"][0]["counts"], "differences": differences,
            "unknown": unknown}
