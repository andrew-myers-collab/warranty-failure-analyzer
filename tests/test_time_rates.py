import json
import os
import tempfile
import unittest

from helpers import CLEAN, folder
from helpers2 import SAMPLES, d, expected_extra, run_cli
from warranty_failure_analyzer.analyze import run_checks
from warranty_failure_analyzer.load import Ship, load_data
from warranty_failure_analyzer.timerisk import byar, model_days, unit_years


class TimeRateTests(unittest.TestCase):
    def test_unit_shipped_at_asof_has_zero_unit_years(self):
        self.assertEqual(unit_years(Ship("S", "M", d("2026-06-01")), d("2026-06-01"), 365), 0)

    def test_unit_years_capped_at_warranty(self):
        ship = Ship("S", "M", d("2024-01-01"))
        self.assertAlmostEqual(unit_years(ship, d("2026-12-31"), 365), 365 / 365.25)
        self.assertAlmostEqual(unit_years(ship, d("2024-04-10"), 365), 100 / 365.25)

    def test_ships_after_asof_are_not_counted(self):
        with folder(**{**CLEAN, "ships": [("S1", "M", "2026-01-01"), ("S2", "M", "2026-09-01")]}) as p:
            data = load_data(p)
        days = model_days(run_checks(data), d("2026-03-01"), 365)
        self.assertEqual(days["M"], 59)

    def test_byar_matches_exact_poisson_limits(self):
        low, high = byar(5, 1)
        self.assertAlmostEqual(low, 1.62, delta=0.02)
        self.assertAlmostEqual(high, 11.67, delta=0.02)

    def test_byar_zero_events_has_low_zero(self):
        low, high = byar(0, 2.0)
        self.assertEqual(low, 0.0)
        self.assertGreater(high, 0)

    def test_rank_order_follows_time_rate(self):
        # LONG: 2 of 10 failed (20 %) over about 8 unit-years. SHORT: 1 of 10 (10 %) over 0.3.
        ships = ([(f"L{i}", "LONG", "2026-01-01") for i in range(10)]
                 + [(f"S{i}", "SHORT", "2026-06-01") for i in range(10)])
        claims = [("C1", "L0", "2026-03-01"), ("C2", "L1", "2026-03-01"), ("C3", "S0", "2026-06-11")]
        lines = [("L0", "Q", "1", "2026-03-02"), ("L1", "Q", "1", "2026-03-02"), ("S0", "P", "1", "2026-06-12")]
        with folder(ships, [("LONG", "Q"), ("SHORT", "P")], claims, lines) as p:
            code, text = run_cli("rank", "--dir", p, "--by", "model", "--exposure", "time")
            _, units = run_cli("rank", "--dir", p, "--by", "model")
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines()[0].split(),
                         ["rank", "key", "failed", "unit_years", "per_1000_unit_years", "low", "high"])
        self.assertEqual([r.split()[1] for r in text.splitlines()[1:]], ["SHORT", "LONG"])
        self.assertEqual([r.split()[1] for r in units.splitlines()[1:]], ["LONG", "SHORT"])

    def test_default_output_unchanged(self):
        _, default = run_cli("rank", "--dir", SAMPLES, "--by", "part-model", "--top", "5")
        _, units = run_cli("rank", "--dir", SAMPLES, "--by", "part-model", "--top", "5", "--exposure", "units")
        self.assertEqual(default, units)
        self.assertEqual(default.splitlines()[0].split(),
                         ["rank", "key", "failed", "exposed", "rate", "per_1000", "wilson_low", "wilson_high"])
        self.assertEqual(default.splitlines()[1].split()[1:4], ["P-BOARD", "/", "MDL-B"])

    def test_sample_unit_days_match_expected_extra(self):
        data = load_data(SAMPLES)
        days = model_days(run_checks(data), d("2026-11-15"), 365)
        self.assertEqual(dict(days), expected_extra()["unit_days_by_model"])

    def test_time_json_has_unit_years(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.json")
            code, _ = run_cli("rank", "--dir", SAMPLES, "--exposure", "time", "--top", "2", "--json", out)
            with open(out, encoding="utf-8") as f:
                rows = json.load(f)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 2)
        self.assertIn("per_1000_unit_years", rows[0])


if __name__ == "__main__":
    unittest.main()
