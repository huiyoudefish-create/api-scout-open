"""R9 synthetic exercise. Only trusted in-process fixtures may call run()."""

_ROUTE = "/api/v1/aqi/trend"
_KEYS = frozenset(("aqi", "pm25", "pm10", "so2", "no2", "co", "o3_8h"))
# day, station, anonymous, status, number of points, AQI at midnight
_CASES = {
    "full": (1, "101", False, 200, 24, 60),
    "partial": (2, "101", False, 200, 18, 70),
    "empty": (3, "101", False, 200, 0, None),
    "invalid": (1, "invalid", False, 400, None, None),
    "anonymous": (1, "101", True, 401, None, None),
}


def _ids(values):
    if (type(values) not in (list, tuple) or not values
            or any(type(v) is not str or v not in _CASES for v in values)
            or len(set(values)) != len(values)):
        raise ValueError("invalid practice selection")
    return tuple(values)


def _query(day, station):
    date = f"2025-01-{day:02}"
    return dict(stationId=station, start=date, end=date,
                granularity="hour", includeMissing="1")


def export_cases(*, approved=False, confirmed=(), selected=()):
    """Export data only. run() never consumes caller-provided rows."""
    selection = _ids(selected)
    if approved is not True or not set(selection).issubset(_ids(confirmed)):
        raise ValueError("approval and individual confirmation required")
    rows = []
    for key in selection:
        day, station, anon, status, count, base = _CASES[key]
        rows.append(dict(case_id=key, method="GET", route=_ROUTE,
                         inputs=_query(day, station), anonymous=anon,
                         expected=dict(status=status, hours=count, base_aqi=base)))
    return dict(format="api-scout.trend.v1", cases=rows)


def _check(response, row, success_code):
    def result(reason, expected, actual, outcome="fail"):
        return dict(case_id=row["case_id"], outcome=outcome, reason=reason,
                    expected=expected, actual=actual)

    spec = row["expected"]
    status = response.status_code
    if type(status) is not int or status != spec["status"]:
        return result("HTTP", spec["status"], status if type(status) is int
                      and 100 <= status <= 599 else "invalid")
    body = response.get_json()
    if type(body) is not dict or "code" not in body or "data" not in body:
        return result("JSON", "code + data", "invalid")
    code, data = body["code"], body["data"]
    expected_code = success_code if status == 200 else status
    if type(code) is not int or code != expected_code:
        return result("code", expected_code, "mismatch")
    if status != 200:
        if data is not None:
            return result("data", "null", "non-null")
        return result("HTTP + code + null data", status, status, "pass")
    if type(data) is not dict:
        return result("data", "object", "invalid")
    for field in ("stationId", "granularity"):
        expected = row["inputs"][field]
        if type(data.get(field)) is not str or data[field] != expected:
            return result("data." + field, expected, "missing or different")
    points = data.get("points")
    if type(points) is not list:
        return result("points", "array", "invalid")
    if len(points) != spec["hours"]:
        return result("points.length", spec["hours"], len(points))
    for hour, point in enumerate(points):
        prefix = f"points[{hour}]."
        stamp = f'{row["inputs"]["start"]} {hour:02}:00'
        if type(point) is not dict or point.get("time") != stamp:
            return result(prefix + "time", stamp, "missing or different")
        gap = row["case_id"] == "partial" and hour == 8
        counts = point.get("missingCounts")
        if type(counts) is not dict:
            return result(prefix + "missingCounts", "object", "invalid")
        checks = {"aqi": spec["base_aqi"] + hour, "n": 1,
                  "n7": int(not gap), "sampleCount": 1}
        for name, expected in checks.items():
            value = point.get(name)
            numeric = type(value) is int or (name == "aqi" and type(value) is float)
            if not numeric or value != expected:
                return result(prefix + name, expected,
                              value if numeric and 0 <= value <= 500 else "invalid")
        if counts.keys() != _KEYS:
            return result(prefix + "missingCounts.keys", "seven required keys", "mismatch")
        for name, value in counts.items():
            expected = int(gap and name == "o3_8h")
            if type(value) is not int or value != expected:
                return result(prefix + "missingCounts." + name,
                              expected, value if type(value) is int
                              and value in (0, 1) else "invalid")
    return result("hourly sequence and values", spec["hours"], len(points), "pass")


def run(authenticated, anonymous, *, success_code, approved=False,
        confirmed=(), selected=()):
    """Caller attests the approval and confirms the fixed success code."""
    rows = export_cases(approved=approved, confirmed=confirmed, selected=selected)["cases"]
    if (authenticated is anonymous or any(
            not callable(getattr(client, "get", None)) or isinstance(client, dict)
            for client in (authenticated, anonymous))):
        raise ValueError("two distinct trusted test clients required")
    if type(success_code) is not int or success_code != 200:
        raise ValueError("success_code must be integer 200")
    results = []
    for row in rows:
        client = anonymous if row["anonymous"] else authenticated
        try:
            response = client.get(_ROUTE, query_string=row["inputs"].copy(),
                                  follow_redirects=False)
            results.append(_check(response, row, success_code))
        except Exception:
            results.append(dict(case_id=row["case_id"], outcome="error",
                                reason="client or JSON error", expected="response",
                                actual="unavailable"))
    return results
