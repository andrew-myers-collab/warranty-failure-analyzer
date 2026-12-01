import unittest
from datetime import date

from helpers import CLEAN, checked, hits


class JoinTests(unittest.TestCase):
    def test_latest_claim_on_or_before_repair_date(self):
        _, chk = checked(
            claims=[("C1", "S1", "2026-03-01"), ("C2", "S1", "2026-05-01")],
            lines=[("S1", "P", "1", "2026-05-10")],
        )
        self.assertEqual([c.claim_id for _, c, _ in chk.kept_lines], ["C2"])

    def test_same_day_repair_matches_the_claim(self):
        _, chk = checked(lines=[("S1", "P", "1", "2026-03-01")])
        self.assertEqual(len(chk.kept_lines), 1)

    def test_line_before_every_claim_is_unmatched(self):
        self.assertEqual(hits(lines=[("S1", "P", "1", "2026-02-01")]),
                         {"JOIN001": ["S1/P/2026-02-01"], "JOIN002": ["C1"]})

    def test_two_claims_one_serial(self):
        self.assertEqual(hits(claims=[("C1", "S1", "2026-03-01"), ("C2", "S1", "2026-05-01")]),
                         {"JOIN002": ["C2"]})


class CheckTests(unittest.TestCase):
    def test_clean_data_is_silent(self):
        self.assertEqual(hits(), {})

    def test_join001(self):
        self.assertIn("JOIN001", hits(lines=[("S1", "P", "1", "2026-03-05"), ("S1", "P", "1", "2026-02-01")]))

    def test_join002(self):
        self.assertEqual(hits(lines=[]), {"JOIN002": ["C1"]})

    def test_join003_claim_and_line(self):
        found = hits(claims=[("C1", "S1", "2026-03-01"), ("C9", "X1", "2026-03-01")],
                     lines=[("S1", "P", "1", "2026-03-05"), ("X1", "P", "1", "2026-03-06")])
        self.assertEqual(found, {"JOIN003": ["C9", "X1/P/2026-03-06"]})

    def test_data001_keeps_first(self):
        data, chk = checked(claims=[("C1", "S1", "2026-03-01"), ("C2", "S1", "2026-03-01")])
        self.assertEqual(chk.hits["DATA001"], ["C2"])
        self.assertEqual([c.claim_id for c, _ in chk.kept_claims], ["C1"])

    def test_data002(self):
        self.assertEqual(hits(lines=[("S1", "Q", "1", "2026-03-05")]), {"DATA002": ["S1/Q/2026-03-05"]})

    def test_data003(self):
        for qty in ("0", "x", "1.5", "-1", ""):
            with self.subTest(qty=qty):
                self.assertEqual(list(hits(lines=[("S1", "P", qty, "2026-03-05")])), ["DATA003"])

    def test_date001(self):
        found = hits(claims=[("C1", "S1", "2025-12-01")], lines=[("S1", "P", "1", "2025-12-05")])
        self.assertEqual(found, {"DATE001": ["C1"]})

    def test_warr001_and_boundary(self):
        late = hits(claims=[("C1", "S1", "2027-01-02")], lines=[("S1", "P", "1", "2027-01-05")])
        self.assertEqual(late, {"WARR001": ["C1"]})  # day 366
        edge = hits(claims=[("C1", "S1", "2027-01-01")], lines=[("S1", "P", "1", "2027-01-05")])
        self.assertEqual(edge, {})  # day 365 is inside the warranty

    def test_warranty_days_option(self):
        _, chk = checked(warranty_days=30)
        self.assertEqual(chk.hits["WARR001"], ["C1"])

    def test_lines_of_dropped_claims_are_counted_not_flagged(self):
        _, chk = checked(claims=[("C1", "S1", "2027-06-01")], lines=[("S1", "P", "1", "2027-06-02")])
        self.assertEqual(chk.dropped_with_claim, 1)
        self.assertEqual(chk.hits["JOIN001"], [])

    def test_order_duplicate_on_unknown_serial_is_data001_only(self):
        found = hits(claims=[("C1", "S1", "2026-03-01"), ("C8", "X1", "2026-03-01"), ("C9", "X1", "2026-03-01")])
        self.assertEqual(found, {"JOIN003": ["C8"], "DATA001": ["C9"]})

    def test_join002_is_computed_before_line_drops(self):
        found = hits(lines=[("S1", "Q", "1", "2026-03-05")])
        self.assertNotIn("JOIN002", found)

    def test_kept_claim_days(self):
        _, chk = checked()
        self.assertEqual(chk.kept_claims[0][1], (date(2026, 3, 1) - date(2026, 1, 1)).days)


if __name__ == "__main__":
    unittest.main()
