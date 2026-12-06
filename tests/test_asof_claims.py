import unittest

from helpers import CLEAN, checked, folder
from helpers2 import SAMPLES, d, expected_extra, run_cli
from warranty_failure_analyzer.analyze import run_checks
from warranty_failure_analyzer.load import load_data

TWO = dict(
    claims=[("C1", "S1", "2026-03-01"), ("C2", "S1", "2026-06-01")],
    lines=[("S1", "P", "1", "2026-03-05"), ("S1", "P", "1", "2026-06-05")],
)


class AsofClaimsTests(unittest.TestCase):
    def test_asof001_counts_on_hand_case(self):
        data, _ = checked(**TWO)
        chk = run_checks(data, 365, d("2026-04-01"))
        self.assertEqual(chk.hits["ASOF001"], ["C2", "S1/P/2026-06-05"])
        self.assertEqual(list(chk.hits)[0], "ASOF001")  # runs first
        self.assertEqual(len(chk.kept_claims), 1)
        self.assertEqual(len(chk.kept_lines), 1)

    def test_lines_of_dropped_claim_are_not_join001(self):
        data, _ = checked(**TWO)
        chk = run_checks(data, 365, d("2026-04-01"))
        self.assertEqual(chk.hits["JOIN001"], [])
        self.assertEqual(chk.dropped_with_claim, 0)

    def test_flag_off_gives_todays_audit_on_sample(self):
        code, text = run_cli("audit", "--dir", SAMPLES)
        self.assertEqual(code, 1)
        self.assertEqual(text.splitlines()[:9],
                         ["JOIN001  3", "JOIN002  4", "JOIN003  3", "DATA001  3", "DATA002  2",
                          "DATA003  2", "DATE001  2", "WARR001  5", "lines_dropped_with_claim  7"])
        self.assertNotIn("ASOF001", text)
        # With the flag but the default asof (latest claim), nothing is dropped.
        _, flagged = run_cli("audit", "--dir", SAMPLES, "--asof-claims")
        self.assertEqual(flagged.splitlines()[0], "ASOF001  0")

    def test_audit_exit_1_when_asof001_fires(self):
        with folder(**CLEAN) as p:
            self.assertEqual(run_cli("audit", "--dir", p)[0], 0)
            self.assertEqual(run_cli("audit", "--dir", p, "--asof", "2026-02-01", "--asof-claims")[0], 1)
            self.assertEqual(run_cli("audit", "--dir", p, "--asof", "2026-02-01")[0], 0)

    def test_sample_asof001_matches_expected_extra(self):
        extra = expected_extra()["asof_claims"]
        chk = run_checks(load_data(SAMPLES), 365, d(extra["asof"]))
        self.assertEqual(len(chk.hits["ASOF001"]), extra["ASOF001"])


if __name__ == "__main__":
    unittest.main()
