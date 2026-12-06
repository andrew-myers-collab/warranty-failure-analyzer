import unittest

from helpers2 import SAMPLES, near_case, run_cli
from warranty_failure_analyzer.analyze import bonferroni_z, find_flags, tested_pairs

README_LINES = [
    "RATE001  P-BOARD / MDL-B  rate 12.00%  ref 1.93%  wilson low 8.8%",
    "EARLY001  P-VALVE / MDL-C  share 83%",
]


class AdjustTests(unittest.TestCase):
    def test_z_for_one_test_is_1_96(self):
        self.assertAlmostEqual(bonferroni_z(1), 1.96, delta=1e-3)

    def test_z_grows_with_m(self):
        zs = [bonferroni_z(m) for m in (1, 2, 5, 20, 100)]
        self.assertEqual(zs, sorted(zs))
        self.assertEqual(len(set(zs)), len(zs))

    def test_sample_rate001_still_fires_with_bonferroni(self):
        code, text = run_cli("flags", "--dir", SAMPLES, "--adjust", "bonferroni")
        self.assertEqual(code, 1)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("RATE001  P-BOARD / MDL-B"))
        self.assertIn("adjusted z 2.838", lines[0])
        self.assertEqual(lines[1], README_LINES[1])

    def test_near_case_fires_without_and_not_with(self):
        t = near_case()
        self.assertEqual(tested_pairs(t), 4)
        plain, _ = find_flags(t)
        adjusted, _ = find_flags(t, "bonferroni")
        self.assertEqual([h["key"] for h in plain if h["id"] == "RATE001"], ["P1 / A"])
        self.assertEqual([h for h in adjusted if h["id"] == "RATE001"], [])

    def test_default_output_unchanged(self):
        code, text = run_cli("flags", "--dir", SAMPLES)
        self.assertEqual(code, 1)
        self.assertEqual(text.splitlines(), README_LINES)
        self.assertEqual(run_cli("flags", "--dir", SAMPLES, "--adjust", "none"), (code, text))


if __name__ == "__main__":
    unittest.main()
