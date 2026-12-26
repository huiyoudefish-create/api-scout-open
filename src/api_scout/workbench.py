"""Single-session desktop controller. Only bundled synthetic inputs are selectable."""
import hashlib
import re
import secrets
import stat

from . import archive, cases, catalog, cli, portable, report, review, runner
from .limits import Rejected
from .suggestions import suggest

FIXTURES = {
    "air": "98221ac872ea88fab74a050b778747267031f1f3c5442ac57aa901f3ba466996",
    "missing": "797feca142a404fe955d7098436a835d8147114bc5756f43873c1a86b4ced643",
    "air_contract_v1": "68f75681df7c5ea844b490c61b3ab6d4758d7645986661a2db2aef7e94e2c9a2",
    "air_contract_v2": "89471aec1a63b11a517759a417b3f7e2c47a3f5c3a787feb79d14c9c138932d0",
}


def fixture(name):
    if name not in FIXTURES:
        raise Rejected("unknown_fixture")
    root = portable.resources() if portable.frozen() else cli._project_root()
    data = cli._read(root, f"tests/fixtures/{name}.json")
    if hashlib.sha256(data if portable.frozen() else data.replace(b"\r\n", b"\n")).hexdigest() != FIXTURES[name]:
        raise Rejected("fixture_changed")
    return data


def history():
    parent = archive.storage() / "reports"
    try:
        cli._check(parent, stat.S_ISDIR)
    except FileNotFoundError:
        return []
    records = []
    for folder in parent.iterdir():
        if re.fullmatch("[a-f0-9]{32}", folder.name):
            info = cli._check(folder, stat.S_ISDIR)
            records.append((info.st_mtime_ns, folder.name))
    return [key for _, key in sorted(records, reverse=True)]


def read_report(key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise Rejected("invalid_run_id")
    parent = archive.storage() / "reports"
    cli._check(parent, stat.S_ISDIR)
    cli._check(parent / key, stat.S_ISDIR)
    raw = cli._regular_read(parent / key / "report.json", 256 * 1024)
    data = review.json_input(raw)
    if (not isinstance(data, dict) or data.get("format") != "api-scout.report.v1"
            or data.get("run_id") != key or not isinstance(data.get("results"), list)):
        raise Rejected("invalid_report")
    return data


class Session:
    directory = None
    view = None

    def load(self, sample):
        if sample not in ("air", "missing"):
            raise Rejected("unknown_fixture")
        result = catalog.catalog(secrets.token_hex(8), [fixture(sample)])
        self.directory = result
        self.view = None

    def draft(self):
        if not self.directory or self.view:
            raise Rejected("import_first")
        contract = cases.validate(review.json_input(fixture("air_contract_v1")))
        sheet = review.create(self.directory, contract)
        path = cli._snapshot(archive.storage(), sheet["sheet_id"], create=True)
        with path.open("xb") as stream:
            stream.write(review.freeze(sheet))
        self.view = review.view(sheet)

    def snapshot(self):
        if not self.view:
            raise Rejected("draft_first")
        key = self.view["sheet_id"]
        path = cli._snapshot(archive.storage(), key)
        raw = cli._regular_read(path, 256 * 1024)
        sheet = review.restore(raw, key)
        if review.view(sheet) != self.view:
            raise Rejected("stale_sheet")
        return path, raw, sheet

    def change(self, action, case_id=None):
        path, raw, sheet = self.snapshot()
        if action == "confirm":
            cases.confirm(sheet, case_id, str(self.view["revision"]))
        elif case_id is not None:
            raise Rejected("usage")
        elif action == "approve":
            cases.approve(sheet, str(self.view["contract"]["version"]))
        elif action == "revise":
            cases.revise(sheet, review.json_input(fixture("air_contract_v2")))
        elif action == "mismatch":
            contract = review.json_input(fixture("air_contract_v1"))
            contract["version"] = 2
            contract["rules"]["complete"]["expected"]["fields"]["total"] = 2
            cases.revise(sheet, contract)
        else:
            raise Rejected("usage")
        cli._replace_snapshot(path, raw, review.freeze(sheet))
        self.view = review.view(sheet)

    def suggestions(self):
        return suggest(self.snapshot()[2], str(self.view["revision"]))

    def run(self, cancelled, progress=None, *, on_result=None):
        sheet = self.snapshot()[2]
        result = runner.run_sheet(sheet, str(self.view["revision"]), [],
                                  cancelled=cancelled, progress=progress, on_result=on_result)
        data = report.build(result, sheet)
        report.save(data, desktop=True)
        return data
