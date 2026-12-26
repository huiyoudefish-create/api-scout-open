"""Offline selection checks adapted from the development suite."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from api_scout import cases, catalog, policy, projects, review, runner, simulation
from api_scout.limits import Rejected


class Source(unittest.TestCase):
    def test_import(self):
        for name, counts in [("air", (3, 0, 0)), ("missing", (0, 1, 2))]:
            result = subprocess.run(
                [sys.executable, "-IB", "scout.py", "import", f"tests/fixtures/{name}.json"],
                cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, int(name == "missing"))
            data = json.loads(result.stdout)["counts"]
            self.assertEqual(tuple(data[k] for k in ("accepted", "incomplete", "rejected")), counts)

    def test_air(self):
        fixtures = ROOT / "tests/fixtures"
        batch = catalog.catalog("0123456789abcdef", [(fixtures / "air.json").read_bytes()])
        contract = json.loads((fixtures / "air_contract_v1.json").read_bytes())
        sheet = review.create(batch, cases.validate(contract))
        with self.assertRaises(Rejected):
            policy.select(sheet, "1", ["AIR-01"])
        cases.approve(sheet, "1")
        ids = [f"AIR-{number:02d}" for number in range(1, 9)]
        for key in ids:
            cases.confirm(sheet, key, "1")
        for key in ids:
            with self.subTest(case_id=key):
                plan = policy.select(sheet, "1", [key])
                self.assertEqual([item["case_id"] for item in plan], [key])
                result = runner.execute_case(plan[0])
                self.assertFalse(runner.workers_alive())
                self.assertFalse(result.get("cleanup_unconfirmed"))
                self.assertEqual(result["outcome"], "pass")
                self.assertEqual(result["requests_seen"], 1)
                self.assertTrue(result["checks"])
                self.assertTrue(all(check["passed"] for check in result["checks"]))

    def test_stock(self):
        case = projects.form(*next(row for row in projects.EXAMPLES if row[2] == "/stock"))
        _, response = simulation.respond(simulation.request(case))
        for expected, passed in [(True, True), (1, False)]:
            with self.subTest(expected_type=type(expected).__name__):
                case["rules"]["available"] = {"equals": expected}
                _, raw = simulation.evaluate(case, response, both=True)
                report = json.loads(raw)
                self.assertIs(report["passed"], passed)
                checks = {check["field"]: check for check in report["checks"]}
                self.assertIs(checks["available"]["actual"], True)
                self.assertIs(checks["available"]["passed"], passed)
                self.assertEqual(checks["stock"]["actual"], 7)


if __name__ == "__main__":
    unittest.main()
