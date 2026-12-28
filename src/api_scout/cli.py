"""Local-only R1 import and R2 review commands. Emit JSON to stdout, fixed diagnostics to stderr."""
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys

from .ingest import inspect
from .limits import MAX_BYTES, Rejected

USAGE = """scout.py import {tests/fixtures|samples}/NAME.{json|har} [--save]
scout.py draft-openapi|draft-postman [--lang zh|en] ABSOLUTE_FILE.json
scout.py postman [--lang zh|en] ABSOLUTE_FILE.json
scout.py openapi [--lang zh|en] ABSOLUTE_FILE.json
scout.py catalog FILE [FILE ...]
scout.py draft [--contract FILE] FILE [FILE ...]
scout.py suggest SHEET REVISION
scout.py show SHEET
scout.py edit SHEET NEW_CONTRACT_FILE
scout.py approve SHEET CONTRACT_VERSION
scout.py confirm SHEET CASE_ID REVISION
scout.py run SHEET REVISION [CASE_ID ...] [--report]
scout.py compare OPENAPI_FILE [air|arrays|missing]
scout.py export SHEET REVISION CASE_ID [CASE_ID ...]"""
INPUT = re.compile(r"(tests/fixtures|samples)/([a-zA-Z0-9_-]{1,64})\.(json|har)")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])", re.I)


def _check(path, kind):
    info = path.lstat()
    if (not kind(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise Rejected("unsafe_file")
    return info


def _project_root():
    from . import portable
    if portable.frozen():
        return portable.data()
    # R1 runs from a source checkout: <root>/src/api_scout/cli.py.
    # Never use a caller-supplied working directory to locate samples or reports.
    root = Path(__file__).resolve(strict=True).parents[2]
    cwd = Path.cwd()
    if os.name == "nt" and (str(root).startswith("\\\\") or str(cwd).startswith("\\\\")):
        raise Rejected("unsafe_file")
    if cwd != root or not cwd.samefile(root):
        raise Rejected("wrong_directory")
    _check(root, stat.S_ISDIR)
    _check(root / "scout.py", stat.S_ISREG)
    return root


def _read(root, name, limit=MAX_BYTES):
    # Only direct children under these local directories. Reject UNC, drives,
    # alternate streams, device names, traversal and reparse points before open.
    match = INPUT.fullmatch(name.replace("\\", "/"))
    if not match or DEVICE.fullmatch(match[2]):
        raise Rejected("unsafe_file")
    folder = root
    for part in match[1].split("/"):
        folder = folder / part
        _check(folder, stat.S_ISDIR)
    path = folder / (match[2] + "." + match[3])
    return _regular_read(path, limit)


def _regular_read(path, limit):
    info = _check(path, stat.S_ISREG)
    # A hard link is an ordinary file even when checked with lstat().
    if info.st_nlink != 1:
        raise Rejected("unsafe_file")
    if info.st_size > limit:
        raise Rejected("file_limit")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if opened.st_nlink != 1 or not stat.S_ISREG(opened.st_mode):
            raise Rejected("unsafe_file")
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Rejected("file_limit")
    return raw


def _save(root, payload):
    folder = root / "reports"
    folder.mkdir(exist_ok=True)
    _check(folder, stat.S_ISDIR)
    name = "r1-" + secrets.token_hex(8) + ".json"
    path = folder / name
    with path.open("xb") as out:
        out.write(payload)
    return "reports/" + name


def _contract(root, name):
    from . import cases, review

    return cases.validate(review.json_input(_read(root, name, 32 * 1024)))


def _snapshot(root, key, create=False):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise Rejected("bad_sheet_id")
    folder = root / "runtime"
    if create:
        folder.mkdir(exist_ok=True)
    _check(folder, stat.S_ISDIR)
    return folder / f"r2-{key}.json"


def _replace_snapshot(path, old, payload):
    # Serialize writers and detect a stale read before replacing the old snapshot.
    temp = path.with_suffix(".pending")
    try:
        stream = temp.open("xb")
    except FileExistsError:
        raise Rejected("sheet_busy") from None
    try:
        with stream:
            if _regular_read(path, 256 * 1024) != old:
                raise Rejected("stale_sheet")
            stream.write(payload)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _review_command(root, args):
    from . import cases, review
    from .catalog import MAX_IMPORTS, catalog

    command, *parts = args
    if command in ("catalog", "draft"):
        contract = None
        if command == "draft" and parts[:1] == ["--contract"]:
            if len(parts) < 3:
                raise Rejected("usage")
            contract = _contract(root, parts[1])
            parts = parts[2:]
        if not 1 <= len(parts) <= MAX_IMPORTS:
            raise Rejected("usage")
        key = secrets.token_hex(8)
        result = catalog(key, (_read(root, name) for name in parts))
        if command == "catalog":
            return result, int(any(i["counts"]["incomplete"] or i["counts"]["rejected"]
                                   for i in result["imports"]))
        sheet = review.create(result, contract)
        path = _snapshot(root, key, create=True)
        with path.open("xb") as stream:
            stream.write(review.freeze(sheet))
        return {**review.view(sheet), "catalog": result}, 0

    arity = {"suggest": 2, "show": 1, "edit": 2, "approve": 2, "confirm": 3}
    if len(parts) != arity.get(command):
        raise Rejected("usage")
    key = parts[0]
    path = _snapshot(root, key)
    old = _regular_read(path, 256 * 1024)
    sheet = review.restore(old, key, legacy_snapshot=command in ("show", "edit"))
    if command == "suggest":
        from .suggestions import suggest
        return suggest(sheet, parts[1]), 0
    if command == "edit":
        cases.revise(sheet, _contract(root, parts[1]))
    elif command == "approve":
        cases.approve(sheet, parts[1])
    elif command == "confirm":
        cases.confirm(sheet, parts[1], parts[2])
    if command != "show":
        _replace_snapshot(path, old, review.freeze(sheet))
    return review.view(sheet), 0


def _run(args):
    if args and args[0] in ("openapi", "postman", "draft-openapi", "draft-postman"):
        if args[0].startswith("draft-"):
            from functools import partial
            from . import drafts
            preview = partial(drafts.preview, postman=args[0] == "draft-postman")
        elif args[0] == "postman":
            from .postman import preview
        else:
            from .inventory import preview
        lang = "en"
        if args[1:2] == ["--lang"]:
            lang = args[2] if len(args) > 2 else ""
            args = args[:1] + args[3:]
        if lang not in ("zh", "en") or len(args) != 2:
            print(f"用法 / Usage: scout.py {args[0]} [--lang zh|en] ABSOLUTE_FILE.json", file=sys.stderr)
            return 2
        status, message = preview(args[1], lang == "en")
        print(message, file=sys.stderr if status else sys.stdout)
        return status
    if args in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    if args and args[0] in ("compare", "export"):
        from . import exchange, review
        root = _project_root()
        if args[0] == "compare":
            if len(args) not in (2, 3) or not args[1].endswith(".json"):
                raise Rejected("usage")
            sample = args[2] if len(args) == 3 else "air"
            if sample not in exchange.SAMPLES:
                raise Rejected("unknown_sample")
            result = exchange.compare(_read(root, args[1], 64 * 1024), sample,
                                      _read(root, f"tests/fixtures/{sample}.json"))
        else:
            if len(args) < 4:
                raise Rejected("usage")
            key = args[1]
            raw = _regular_read(_snapshot(root, key), 256 * 1024)
            result = exchange.dataset(review.restore(raw, key), args[2], args[3:])
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0
    if args and args[0] in ("catalog", "draft", "suggest", "show", "edit", "approve", "confirm", "run"):
        root = _project_root()
        reporting = args[0] == "run" and args[-1] == "--report"
        if args[0] == "run":
            from . import review
            from .runner import run_sheet
            parts = args[1:-1] if reporting else args[1:]
            if len(parts) < 2:
                raise Rejected("usage")
            key, revision, *selected = parts
            sheet = review.restore(_regular_read(_snapshot(root, key), 256 * 1024), key)
            result = run_sheet(sheet, revision, selected)
            code = int(result["counts"]["pass"] != result["total"])
        else:
            result, code = _review_command(root, args)
        # Stream the pretty-printed catalog rather than allocating a second large string.
        json.dump(result, sys.stdout, ensure_ascii=True, indent=2)
        print()
        if reporting:
            from . import report
            print("saved:", report.save(report.build(result, sheet)), file=sys.stderr)
        return code
    if (len(args) not in (2, 3) or args[0] != "import"
            or (len(args) == 3 and args[2] != "--save")):
        raise Rejected("usage")
    root = _project_root()
    report = inspect(_read(root, args[1]))
    counts = report["counts"]
    payload = (json.dumps(report, ensure_ascii=True, indent=2) + "\n").encode("ascii")
    if len(args) == 3:
        if counts["rejected"]:
            print("not_saved: rejected_entries", file=sys.stderr)
        else:
            print("saved:", _save(root, payload), file=sys.stderr)
    sys.stdout.buffer.write(payload)
    return 1 if counts["rejected"] or counts["incomplete"] else 0


def main():
    # Never echo argv, file paths, exception messages or fragments of a JSON input.
    try:
        return _run(sys.argv[1:])
    except Rejected as exc:
        print("error:", exc.args[0], file=sys.stderr)
        if exc.args[0] == "usage":
            print(USAGE, file=sys.stderr)
    except OSError:
        print("error: local_io", file=sys.stderr)
    except Exception:
        print("error: internal", file=sys.stderr)
    return 2
