import json
import os
import tempfile
import unittest
from datetime import date

from helpers import ASOF, CLEAN, checked, folder, scenario
from warranty_failure_analyzer.analyze import find_flags, rank_rows, tally, wilson
from warranty_failure_analyzer.cli import main

LATE = 150  # days_in_service outside the early window


class RateTests(unittest.TestCase):
    def test_exposed_units_for_part_used_by_two_models(self):
        t = scenario({"A": 10, "B": 5}, {"A": ["P"], "B": ["P", "Q"]}, {})
        rows = {r.key: r.exposed for r in rank_rows(t, "part")}
        self.assertEqual(rows, {"P": 15, "Q": 5})

    def test_failed_units_count_a_serial_once(self):
        data, chk = checked(claims=[("C1", "S1", "2026-03-01")],
                            lines=[("S1", "P", "1", "2026-03-05"), ("S1", "P", "2", "2026-03-06")])
        t = tally(data, chk, ASOF)
        self.assertEqual(t.pm_failed[("P", "M")], 1)
        self.assertEqual(t.model_failed["M"], 1)

    def test_wilson_5_of_100(self):
        low, high = wilson(5, 100)
        self.assertEqual((round(low, 4), round(high, 4)), (0.0215, 0.1118))

    def test_wilson_is_clamped(self):
        self.assertEqual(wilson(0, 10)[0], 0.0)
        self.assertEqual(wilson(10, 10)[1], 1.0)

    def test_zero_exposure_gives_no_row(self):
        data, chk = checked()
        t = tally(data, chk, date(2025, 12, 31))  # the only unit ships later
        for by in ("part", "model", "part-model"):
            self.assertEqual(rank_rows(t, by), [])

    def test_model_failed_counts_claim_without_valid_line(self):
        data, chk = checked(lines=[("S1", "Q", "1", "2026-03-05")])
        t = tally(data, chk, ASOF)
        self.assertEqual(t.model_failed["M"], 1)
        self.assertEqual(t.pm_failed[("P", "M")], 0)


class RankTests(unittest.TestCase):
    def setUp(self):
        self.t = scenario({"A": 100, "B": 100}, {"A": ["P", "Q"], "B": ["P"]},
                          {("P", "A"): [LATE] * 4, ("Q", "A"): [LATE] * 4, ("P", "B"): [LATE] * 6})

    def test_sort_order_and_tie_break(self):
        keys = [r.key for r in rank_rows(self.t, "part-model")]
        self.assertEqual(keys, ["P / B", "P / A", "Q / A"])  # rate, then key; P/A and Q/A tie

    def test_failed_units_break_a_rate_tie(self):
        t = scenario({"A": 100, "B": 200}, {"A": ["P"], "B": ["P"]},
                     {("P", "A"): [LATE] * 2, ("P", "B"): [LATE] * 4})
        self.assertEqual([r.key for r in rank_rows(t)], ["P / B", "P / A"])

    def test_by_model(self):
        rows = rank_rows(self.t, "model")
        self.assertEqual([(r.key, r.failed, r.exposed) for r in rows], [("A", 8, 100), ("B", 6, 100)])

    def test_top_and_json(self):
        with folder(**CLEAN) as d, tempfile.TemporaryDirectory() as out:
            path = os.path.join(out, "r.json")
            code = main(["rank", "--dir", d, "--by", "model", "--top", "1", "--json", path])
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["rank"], rows[0]["key"], rows[0]["failed_units"]), (1, "M", 1))


class FlagTests(unittest.TestCase):
    PARTS = {"A": ["P"], "B": ["P"]}

    def flags(self, a_failed, b_failed, early=0, units=1000):
        days_a = [20] * early + [LATE] * (a_failed - early)
        t = scenario({"A": units, "B": units}, self.PARTS, {("P", "A"): days_a, ("P", "B"): [LATE] * b_failed})
        return find_flags(t)

    def ids(self, hits):
        return [(h["id"], h["key"]) for h in hits]

    def test_rate001_hit(self):
        hits, _ = self.flags(50, 20)
        self.assertEqual(self.ids(hits), [("RATE001", "P / A")])

    def test_rate001_near_miss(self):
        hits, _ = self.flags(38, 20)  # 1.9 times the reference
        self.assertEqual(hits, [])

    def test_rate001_too_few_failures(self):
        hits, _ = self.flags(4, 1, units=20)  # 20% against 5%, but only 4 failures
        self.assertEqual(hits, [])

    def test_rate002_when_no_reference(self):
        t = scenario({"A": 100}, {"A": ["P"]}, {("P", "A"): [LATE] * 6})
        hits, notes = find_flags(t)
        self.assertEqual((hits, notes), ([], [{"id": "RATE002", "key": "P / A"}]))

    def test_early001_hit(self):
        t = scenario({"A": 100}, {"A": ["P"]}, {("P", "A"): [20] * 4 + [LATE] * 2})
        hits, _ = find_flags(t)
        self.assertEqual(self.ids(hits), [("EARLY001", "P / A")])
        self.assertAlmostEqual(hits[0]["share"], 4 / 6)

    def test_early001_share_exactly_half_does_not_fire(self):
        t = scenario({"A": 100}, {"A": ["P"]}, {("P", "A"): [20] * 3 + [LATE] * 3})
        hits, _ = find_flags(t)
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
