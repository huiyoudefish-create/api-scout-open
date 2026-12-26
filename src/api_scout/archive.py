"""Desktop only. A stale lease deliberately requires offline inspection."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets

from . import catalog, cli, portable, report, review, runner
from .limits import Rejected

_lease = None


def require(valid):
    if not valid:
        raise Rejected("unsafe_history")


def _data():
    if portable.frozen():
        return portable.data()
    source = cli._project_root()
    for folder in (*reversed(source.parents), source):
        portable._check(folder, True)
    root = source / "data"
    root.mkdir(mode=0o700, exist_ok=True)
    portable._check(root, True)
    return root


def _identity(path, directory=True):
    info = portable._check(path, directory)
    require(info.st_ino and not os.path.ismount(path))
    return info.st_dev, info.st_ino


@contextmanager
def exclusive():
    global _lease
    require(_lease is None)
    root = _data()
    identity = _identity(root)
    require(identity[0] == root.parent.stat().st_dev)
    lock = root / ".workbench"
    lock.mkdir(mode=0o700)
    _lease = (root, identity, _identity(lock))
    try:
        yield
    finally:
        try:
            _locked()
            require(not runner.workers_alive())
            if not any(lock.iterdir()):
                lock.rmdir()
        finally:
            _lease = None


def _locked():
    require(_lease is not None)
    root, identity, token = _lease
    require(root == _data() and identity == _identity(root)
            and token == _identity(root / ".workbench"))
    return root


def storage():
    # CLI and standalone controller callers retain their original layout.
    return _locked() if _lease else cli._project_root()


def _check(path, directory=True):
    identity = _identity(path, directory)
    require(identity[0] == _lease[1][0])
    return identity


def _read(path):
    identity = _check(path, False)
    data = cli._regular_read(path, 256 * 1024)
    require(identity == _check(path, False))
    return data


def _desktop_sheet(raw, key):
    from .workbench import fixture
    sheet = review.restore(raw, key)
    base = review.create(catalog.catalog(key, [fixture("air")]),
                         review.json_input(fixture("air_contract_v1")))
    require(sheet["evidence"] == base["evidence"] and raw == review.freeze(sheet))
    allowed = [base["contract"]]
    if sheet["revision"] == 2:
        mismatch = base["contract"]
        mismatch["version"] = 2
        mismatch["rules"]["complete"]["expected"]["fields"]["total"] = 2
        allowed.append(review.json_input(fixture("air_contract_v2")))
    require(sheet["revision"] in (1, 2) and sheet["contract"] in allowed)
    return sheet


def _validate_report(folder, sheets):
    require({p.name for p in folder.iterdir()} == {"report.json", "report.html"})
    raw = _read(folder / "report.json")
    html = _read(folder / "report.html")
    data = review.json_input(raw)
    sheet = sheets[data["sheet_id"]]
    if sheet["revision"] == 2 and data["revision"] == 1:
        from .workbench import fixture
        sheet = dict(sheet, revision=1, contract=review.json_input(fixture("air_contract_v1")))
    contract = json.dumps(sheet["contract"], sort_keys=True, separators=(",", ":"))
    require(data["revision"] == sheet["revision"]
            and data["contract_version"] == sheet["contract"]["version"]
            and data["contract_sha256"] == hashlib.sha256(contract.encode("ascii")).hexdigest()
            and data["fixture"] == runner.mock_api.FIXTURE_VERSION
            and datetime.fromisoformat(data["created_utc"]).tzinfo == timezone.utc)
    rows = data["results"]
    require(1 <= len(rows) <= 8 and len({r["case_id"] for r in rows}) == len(rows))
    for row in rows:
        require(row["duration_ms"] is None or
                (type(row["duration_ms"]) is int and row["duration_ms"] >= 0))
        require(row["error_class"] in (None, "assertion_mismatch", "worker_error",
                "mock_request_count", "overall_timeout", "redirect_refused", "invalid_content_type",
                "response_limit", "invalid_json", "invalid_response", "mock_unfinished",
                "timeout", "transport_error", "worker_rejected"))
        checks = row["checks"]
        if row["outcome"] in ("pass", "fail"):
            require([c["field"] for c in checks] == ["http_status", *row["expected"]["fields"]])
            require(all(type(c["passed"]) is bool for c in checks)
                    and all(c["passed"] for c in checks) == (row["outcome"] == "pass"))
            require(type(checks[0]["actual"]) is int)
            for check in checks[1:]:
                actual = check["actual"]
                require(actual in ({"type": "missing"}, {"type": "string"})
                        or actual == runner.summarize(actual.get("value"))
                        or (set(actual) == {"type", "length"} and actual["type"] == "array"
                            and type(actual["length"]) is int))
        else:
            require(checks == [])
    rebuilt = report.build(dict(data, format="api-scout.run.v1"), sheet)
    rebuilt.update(run_id=folder.name, created_utc=data["created_utc"])
    # A portable copy can be moved between machines.
    env = data["environment"]
    require(set(env) == {"os", "python"} and env["os"] in ("Windows", "Linux", "Darwin")
            and re.fullmatch(r"3\.\d+\.\d+", env["python"]))
    rebuilt["environment"] = env
    require(raw == (json.dumps(rebuilt, ensure_ascii=False, indent=2) + "\n").replace(
        "\n", os.linesep).encode() and html == report.render(rebuilt).replace("\n", os.linesep).encode())
    return {"report.json": raw, "report.html": html}


def preview():
    root = _locked()
    require(not runner.workers_alive())
    sheets, records, ignored = {}, {}, 0
    for name in ("runtime", "reports"):
        parent = root / name
        try:
            _check(parent)
        except FileNotFoundError:
            continue
        for path in sorted(parent.iterdir()):
            if name == "runtime" and (match := re.fullmatch(r"r2-([a-f0-9]{16})\.json", path.name)):
                raw = _read(path)
                sheets[match[1]] = _desktop_sheet(raw, match[1])
                files = {"": raw}
            elif name == "reports" and re.fullmatch("[a-f0-9]{32}", path.name):
                _check(path)
                files = _validate_report(path, sheets)
            else:
                require(not path.name.endswith(".pending"))
                ignored += 1
                continue
            records[path.relative_to(root).as_posix()] = {
                file: hashlib.sha256(content).hexdigest() for file, content in files.items()}
    return records, ignored


def _move(source, destination):
    if os.name == "nt":
        source.rename(destination)  # Windows refuses existing destinations.
    else:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        # Linux renameat2(RENAME_NOREPLACE). Fail closed on unsupported hosts.
        if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
            raise OSError(ctypes.get_errno(), "archive rename failed")


def _verify(path, files):
    if "" not in files:
        _check(path)
        require({p.name for p in path.iterdir()} == set(files))
    for name, digest in files.items():
        require(hashlib.sha256(_read(path / name)).hexdigest() == digest)


def reset(expected):
    root = _locked()
    records, ignored = preview()
    require((records, ignored) == expected)
    if not records:
        return None
    archive = root / "archive"
    archive.mkdir(mode=0o700, exist_ok=True)
    _check(archive)
    batch = archive / secrets.token_hex(16)
    batch.mkdir(mode=0o700)
    token = _check(batch)
    parents = {}
    for name in ("runtime", "reports"):
        (batch / name).mkdir(mode=0o700)
        parents[name] = _check(batch / name)
    plan = json.dumps(records, indent=2).encode()
    require(len(plan) <= 256 * 1024)
    with (batch / "manifest.json").open("xb") as stream:
        stream.write(plan)
        stream.flush()
        os.fsync(stream.fileno())
    require(_read(batch / "manifest.json") == plan)
    marker = root / ".workbench" / "incomplete"
    with marker.open("x", encoding="ascii") as stream:
        stream.write(batch.name)
    for relative, files in records.items():
        source, target = root / relative, batch / relative
        _locked()
        _check(source.parent)
        _check(archive)
        require(token == _check(batch) and parents[source.parent.name] == _check(target.parent))
        _verify(source, files)
        _move(source, target)
        _verify(target, files)
    require(preview() == ({}, ignored))
    require(_read(batch / "manifest.json") == plan)
    for relative, files in records.items():
        _verify(batch / relative, files)
    require(_read(marker) == batch.name.encode())
    marker.unlink()
    return batch.relative_to(root.parent).as_posix()
