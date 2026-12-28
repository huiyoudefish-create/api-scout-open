"""One isolated worker owns a single ephemeral loopback mock and GET request."""
from contextlib import closing
import http.client
import json
from pathlib import Path
import sys
import threading
from urllib.parse import urlencode

# Standalone, isolated Python invocation; only the project's fixed source directory.
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api_scout import policy, mock_api  # noqa: E402


def read_response(conn, path):
    conn.request("GET", path, headers={"Connection": "close", "Accept": "application/json"})
    resp = conn.getresponse()
    if 300 <= resp.status <= 399:
        return {"status": "error", "error_class": "redirect_refused"}
    if resp.getheader("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        return {"status": "error", "error_class": "invalid_content_type"}
    if resp.length is not None and resp.length > policy.MAX_RESPONSE:
        return {"status": "error", "error_class": "response_limit"}
    raw = resp.read(policy.MAX_RESPONSE + 1)
    if len(raw) > policy.MAX_RESPONSE:
        return {"status": "error", "error_class": "response_limit"}
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        return {"status": "error", "error_class": "invalid_json"}
    if not isinstance(body, dict):
        return {"status": "error", "error_class": "invalid_response"}
    return {"status": "observed", "http_status": resp.status, "body": body}


def main():
    try:
        raw = sys.stdin.read(32769)
        if len(raw) > 32768:
            raise ValueError
        case = json.loads(raw)
        spec = policy.request_spec(case)
        # Port is chosen by the OS for this newly bound server, not supplied by any input.
        with mock_api.make_server(spec["target"]) as server:
            thread = threading.Thread(target=server.handle_request, daemon=True)
            thread.start()
            try:
                with closing(http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=policy.IO_SECONDS)) as conn:
                    query = urlencode(spec["inputs"])
                    result = read_response(conn, policy.ROUTE + ("?" + query if query else ""))
            finally:
                thread.join(timeout=3)
                if thread.is_alive():
                    print("mock_unfinished", file=sys.stderr)
            if thread.is_alive():
                return {"status": "error", "error_class": "mock_unfinished"}
            result["requests_seen"] = server.requests_seen
            return result
    except TimeoutError:
        return {"status": "error", "error_class": "timeout"}
    except (OSError, http.client.HTTPException):
        return {"status": "error", "error_class": "transport_error"}
    except Exception:
        return {"status": "error", "error_class": "worker_rejected"}


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixed-project"]:
        from api_scout.isolated import serve
        serve()
        raise SystemExit(0)
    if len(sys.argv) != 1:
        raise SystemExit(2)
    print(json.dumps(main(), ensure_ascii=True))
