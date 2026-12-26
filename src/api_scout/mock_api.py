"""Deterministic fictional fixture. No database, real data, or external address."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import TCPServer
import json
from urllib.parse import urlsplit, parse_qs
from .policy import TARGETS, ROUTE

FIXTURE_VERSION = "air-fiction-v1"
FIXTURES = {
    "air-demo-a": ("101", "08"),
    "air-demo-b": ("102", "07"),
}


def answer(target, query):
    station, complete_hour = FIXTURES[target]
    if "stationId" not in query:
        return 400, {"code": "MISSING_STATION"}
    if "hour" not in query:
        return 400, {"code": "MISSING_HOUR"}
    if query["hour"] not in {f"{h:02d}" for h in range(24)}:
        return 400, {"code": "INVALID_HOUR"}
    if query["stationId"] != station:
        return 404, {"code": "UNKNOWN_STATION"}
    hour = query["hour"]
    if hour == "09":
        return 200, {"code": "PARTIAL", "total": 1, "missing": True, "data": [{"aqi": None}]}
    if hour in ("00", "23", complete_hour):
        return 200, {"code": "OK", "total": 1, "missing": False, "data": [{"aqi": 23}]}
    return 200, {"code": "EMPTY", "total": 0, "missing": False, "data": []}


class LoopbackHTTPServer(HTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind calls getfqdn(), which may attempt reverse
        # resolution. The mock binds a known literal IPv4 loopback address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_server(target):
    if target not in TARGETS:
        raise ValueError("unknown synthetic fixture")
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *_):
            pass

        def do_GET(self):
            self.server.requests_seen += 1
            parts = urlsplit(self.path)
            if parts.path != ROUTE or parts.scheme or parts.netloc or parts.fragment:
                status, body = 404, {"code": "UNKNOWN_ROUTE"}
            else:
                query = parse_qs(parts.query, keep_blank_values=True)
                if not set(query) <= {"stationId", "hour"} or any(len(v) != 1 for v in query.values()):
                    status, body = 400, {"code": "INVALID_QUERY"}
                else:
                    status, body = answer(target, {k: v[0] for k, v in query.items()})
            payload = json.dumps(body, separators=(",", ":")).encode("ascii")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            try:
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The single client may have timed out before the reply.
                return

    server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 3
    server.requests_seen = 0
    return server
