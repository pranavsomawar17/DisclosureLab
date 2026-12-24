"""Independent numeric oracles, export boundaries and scoring regressions."""
import csv
from dataclasses import asdict, replace
from io import StringIO
from itertools import product
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from exports import export
from model import (MAX_QUERY_LENGTH, MODES, Settings, analyze, assess, batch, intervals, margins, run)


class RangeTests(unittest.TestCase):
    def test_against_exhaustive_enumeration(self):
        # Verify every subset of totals and every nonempty 2x2 suppression mask.
        # Each bounded count is <= 3 (the largest line sum). A cell with both
        # margins free has no finite maximum. Enumerate the other counts directly.
        cells = [(0, 0), (0, 1), (1, 0), (1, 1)]
        counts = dict(zip(cells, (2, 0, 1, 1)))
        lines = margins(counts, "Both")
        for bits in product([False, True], repeat=4):
            hidden = {c for c, enabled in zip(cells, bits) if enabled}
            if not hidden:
                continue
            possibilities = [dict(zip(hidden, values)) for values in product(range(4), repeat=len(hidden))]
            for mask in product([False, True], repeat=4):
                selected = {k: lines[k] for k, enabled in zip(lines, mask) if enabled}
                sums = [(group & hidden, sum(counts[c] for c in group & hidden))
                        for group in selected.values()]
                valid = [p for p in possibilities
                         if all(sum(p[c] for c in group) == n for group, n in sums)]
                expected = {}
                for c in hidden:
                    bounded = any(c in group for group in selected.values())
                    expected[c] = min(p[c] for p in valid), max(p[c] for p in valid) if bounded else None
                self.assertEqual(intervals(counts, hidden, selected, hidden), expected, (bits, mask))

    def test_combined_constraints(self):
        r = run(Settings(seed=52))["results"][2]
        self.assertEqual((r["singletons"], r["risk"]), (0, 1))
        self.assertIn(dict(row=5, col=1, low=2, high=2), r["findings"])
        self.assertIsNone(r["published"][5][1])

    def test_only_one_axis_and_unbounded(self):
        table = [[1, 2, 8], [6, 0, 3]]
        primary = analyze(table, 5, "Rows")[1]
        self.assertEqual([(f["low"], f["high"]) for f in primary["findings"]],
                         [(0, 3), (0, 3), (3, 3)])
        self.assertEqual(primary["narrow"], 0)
        self.assertEqual(primary["colTotals"], [None] * 3)
        self.assertEqual(analyze(table, 5, "None")[1]["findings"][0]["high"], None)
        self.assertEqual(analyze([[0, 0], [0, 0]], 5, "Both")[1]["mass"], None)

    def test_shape_modes_and_monotonicity(self):
        for mode, seed in product(MODES, range(25)):
            report = run(Settings(mode=mode, rows=4, cols=8, seed=seed))
            raw, primary, extra, selective = report["results"]
            self.assertLessEqual(extra["risk"], primary["risk"])
            self.assertLessEqual(primary["risk"], raw["risk"])
            self.assertEqual(selective["risk"], 0)
            self.assertEqual(selective["published"], primary["published"])
            self.assertLessEqual(selective["totals"], primary["totals"])
            for result in report["results"]:
                for f in result["findings"]:
                    n = report["table"][f["row"]][f["col"]]
                    self.assertLessEqual(f["low"], n)
                    if f["high"] is not None:
                        self.assertGreaterEqual(f["high"], n)


class ExperimentTests(unittest.TestCase):
    def test_batch_matches_single_seeds(self):
        s = Settings(trials=25)
        report = batch(s)
        for trial in report["trials"]:
            single = run(replace(s, seed=trial["seed"], trials=1))
            for row, result in zip(trial["results"], single["results"]):
                self.assertEqual(row, {k: result[k] for k in row})
        self.assertEqual([r["risk"] for r in report["summary"]], [228, 150, 3, 0])
        self.assertEqual(report["summary"][2]["exposure"], 1.3)
        self.assertEqual(report["summary"][2]["affected"], 3)
        missed = report["checks"][2]["failures"]
        self.assertEqual([r["seed"] for r in missed if "exposure" in r["reasons"]], [52, 59, 61])

    def test_policy_per_table_and_exact_cutoffs(self):
        self.assertEqual([r["status"] for r in run(Settings())["checks"]],
                         ["missed", "missed", "met", "missed"])
        self.assertEqual(run(Settings(min_totals=75))["checks"][3]["status"], "met")
        self.assertEqual(run(Settings(mode="None"))["checks"][1]["status"], "met")
        # 95/144 rounds to 66.0 but is below 66%.
        s = Settings(rows=12, cols=12, min_detail=66)
        fake = dict(total=1, risk=0, retained=95, totals=0, requested=0)
        checks = assess(s, [dict(seed=0, results=[fake] * 4)])
        self.assertEqual(checks[0]["failures"][0]["reasons"], ["detail"])

    def test_no_flags(self):
        s = Settings(rows=2, cols=2, seed=5)
        self.assertTrue(all(x["status"] == "inconclusive" for x in run(s)["checks"]))
        self.assertIsNone(batch(s)["summary"][0]["exposure"])

    def test_masked_csv(self):
        report = run(Settings())
        rows = list(csv.reader(StringIO(export(report, "published", 3))))
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[2], ["Zone 2", "", "", "13", "", "0", "", ""])
        self.assertEqual(rows[-1], ["Total", "31", "", "52", "", "39", "43", ""])
        self.assertNotIn("seed", export(report, "published", 3).lower())
        self.assertEqual(json.loads(export(report, "json")), report)

    def test_metrics_csv(self):
        report = batch(Settings(trials=3))
        rows = list(csv.DictReader(StringIO(export(report, "metrics"))))
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[-1]["strategy"], "Selective totals")
        self.assertEqual(rows[-1]["seed"], "44")
        with self.assertRaises(ValueError):
            export(report, "published")

    def test_cli_status(self):
        for args, code in [([], 0), (["--seed", "52"], 1), (["--rows", "1"], 2),
                           (["--rows", "2", "--cols", "2", "--seed", "5"], 3)]:
            result = subprocess.run([sys.executable, "lab.py", "check"] + args, capture_output=True)
            self.assertEqual(result.returncode, code, result.stderr)
            if code != 2:
                self.assertIn("status", json.loads(result.stdout))

    def test_invalid_inputs(self):
        for query in ["rows=1", "rows=3&rows=4", "seed=", "seed=1.2", "scenario=Other",
                      "cols=1000", "trials=101", "seed=999999&trials=2", "min_detail=101",
                      "min_totals=-2", "max_exposed=145", "table=1"]:
            with self.assertRaises(ValueError, msg=query):
                Settings.parse(query)

    def test_raw_query_rejected_before_decoding(self):
        with patch("model.parse_qsl") as parse:
            for query in (None, b"seed=1", "a" * (MAX_QUERY_LENGTH + 1),
                          "scenario=" + "A" * 100000, "mode=Both%", "seed=%XZ", "seed=４"):
                with self.assertRaises(ValueError):
                    Settings.parse(query)
            parse.assert_not_called()

    def test_decoded_settings_are_strict(self):
        for query in ("mode=Both%00", "mode=%FF", "seed=%EF%BC%94", "seed=%2B1",
                      "rows=003", "seed=0000042", "mode=ColumnsX", "scenario=BalancedX",
                      "seed=1&%73eed=2", "seed%26mode=2", "scenario=Sparse&", "a=1&" * 11):
            with self.subTest(query=query), self.assertRaises(ValueError):
                Settings.parse(query)

    def test_full_encoded_settings_fit_budget(self):
        settings = Settings(mode="Columns", threshold=10, rows=12, cols=12, seed=999900,
                            trials=100, max_exposed=144, min_detail=100, min_totals=100)

        def encoded(value):
            return "".join(f"%{ord(c):02X}" for c in str(value))

        query = "&".join(f"{encoded(k)}={encoded(v)}" for k, v in asdict(settings).items())
        self.assertLessEqual(len(query), MAX_QUERY_LENGTH)
        self.assertEqual(Settings.parse(query), settings)
