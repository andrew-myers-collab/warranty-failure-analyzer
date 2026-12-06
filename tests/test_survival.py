import json
import math
import os
import tempfile
import unittest

from helpers import CLEAN, folder
from helpers2 import SAMPLES, run_cli
from warranty_failure_analyzer.timerisk import km_table, step_days

# Five units: events at days 10 and 20, censored at 15, 30 and 30.
HAND = [(10, True), (15, False), (20, True), (30, False), (30, False)]


def row(rows, day):
    return next(r for r in rows if r[0] == day)


class SurvivalTests(unittest.TestCase):
    def test_hand_example_survival(self):
        rows = km_table(HAND, [0, 10, 15, 20, 30])
        self.assertAlmostEqual(row(rows, 0)[3], 1.0)
        self.assertAlmostEqual(row(rows, 10)[3], 0.8)
        self.assertAlmostEqual(row(rows, 15)[3], 0.8)
        self.assertAlmostEqual(row(rows, 20)[3], 0.8 * 2 / 3)

    def test_censored_units_leave_the_risk_set(self):
        rows = km_table(HAND, [0, 10, 16, 21, 31])
        self.assertEqual([r[1] for r in rows], [5, 5, 3, 2, 0])
        self.assertEqual([r[2] for r in rows], [0, 1, 1, 2, 2])

    def test_event_and_censor_on_the_same_day_events_first(self):
        # Both units are at risk on day 10. The event gives S = 1/2, not 1/1.
        rows = km_table([(10, True), (10, False)], [10])
        self.assertEqual(row(rows, 10)[1], 2)
        self.assertAlmostEqual(row(rows, 10)[3], 0.5)

    def test_greenwood_interval_on_hand_example(self):
        s = 0.8 * 2 / 3
        var = s * s * (1 / (5 * 4) + 1 / (3 * 2))
        half = 1.96 * math.sqrt(var)
        _, _, _, _, low, high = row(km_table(HAND, [20]), 20)
        self.assertAlmostEqual(low, s - half)
        self.assertAlmostEqual(high, min(1.0, s + half))
        self.assertEqual(high, 1.0)  # clamped

    def test_sample_board_fails_earlier_on_model_b_than_c(self):
        def s330(model):
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "s.json")
                code, _ = run_cli("survival", "--dir", SAMPLES, "--part", "P-BOARD", "--model", model,
                                  "--step", "30", "--json", out)
                self.assertEqual(code, 0)
                with open(out, encoding="utf-8") as f:
                    return next(r for r in json.load(f) if r["day"] == 330)["survival"]
        self.assertLess(s330("MDL-B"), s330("MDL-C"))

    def test_unknown_part_or_model_exits_2(self):
        for part, model in (("P-NONE", "MDL-C"), ("P-BOARD", "MDL-NONE"), ("P-MOTOR", "MDL-C")):
            code, _ = run_cli("survival", "--dir", SAMPLES, "--part", part, "--model", model)
            self.assertEqual(code, 2, (part, model))

    def test_clean_unit_event_and_step_days(self):
        with folder(**CLEAN) as p:
            code, text = run_cli("survival", "--dir", p, "--part", "P", "--model", "M", "--step", "30")
        self.assertEqual(code, 0)
        days = [r.split()[0] for r in text.splitlines()[1:]]
        self.assertEqual(days[:3], ["0", "30", "60"])
        self.assertEqual(days[-1], "365")
        self.assertEqual(step_days(100, 365), [0, 100, 200, 300, 365])
        self.assertEqual(text.splitlines()[0].split(),
                         ["day", "at_risk", "events", "survival", "low", "high"])
        self.assertEqual(text.splitlines()[2].split()[3], "1.0000")   # day 30, before the event at day 59
        self.assertEqual(text.splitlines()[3].split()[3], "0.0000")   # day 60, the only unit failed


if __name__ == "__main__":
    unittest.main()
