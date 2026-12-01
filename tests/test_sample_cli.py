import contextlib
import io
import json
import os
import unittest

from helpers import CLEAN, folder
from warranty_failure_analyzer.analyze import find_flags, rank_rows, run_checks, tally
from warranty_failure_analyzer.cli import main, to_date
from warranty_failure_analyzer.load import load_data

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class SampleTests(unittest.TestCase):
    def test_sample_matches_expected_json(self):
        with open(os.path.join(SAMPLES, "expected.json"), encoding="utf-8") as f:
            exp = json.load(f)
        data = load_data(SAMPLES)
        chk = run_checks(data)
        self.assertEqual({k: len(v) for k, v in chk.hits.items()}, exp["counts"])
        self.assertEqual(chk.dropped_with_claim, exp["lines_dropped_with_claim"])
        t = tally(data, chk, to_date(exp["asof"]))
        hits, _ = find_flags(t)
        got = {}
        for h in hits:
            got.setdefault(h["id"], []).append(h["key"])
        self.assertEqual(got, exp["flags"])
        top = [{"rank": i, "key": r.key, "failed_units": r.failed, "exposed_units": r.exposed}
               for i, r in enumerate(rank_rows(t, "part-model")[:3], start=1)]
        self.assertEqual(top, exp["top_part_model"])


class CliTests(unittest.TestCase):
    def test_audit_exit_1_and_lists_all_ids(self):
        code, text = run_cli("audit", "--dir", SAMPLES)
        self.assertEqual(code, 1)
        for i in ("JOIN001", "JOIN002", "JOIN003", "DATA001", "DATA002", "DATA003", "DATE001", "WARR001"):
            self.assertIn(i, text)

    def test_audit_exit_0_on_clean_data(self):
        with folder(**CLEAN) as d:
            code, _ = run_cli("audit", "--dir", d)
        self.assertEqual(code, 0)

    def test_flags_exit_1_and_prints_both_ids_once(self):
        code, text = run_cli("flags", "--dir", SAMPLES)
        self.assertEqual(code, 1)
        self.assertEqual(text.count("RATE001"), 1)
        self.assertEqual(text.count("EARLY001"), 1)

    def test_rank_first_row(self):
        code, text = run_cli("rank", "--dir", SAMPLES, "--by", "part-model", "--top", "5")
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines()[1].split(), ["1", "P-BOARD", "/", "MDL-B", "36", "300",
                                                         "12.00%", "120.0", "8.8%", "16.2%"])


if __name__ == "__main__":
    unittest.main()
