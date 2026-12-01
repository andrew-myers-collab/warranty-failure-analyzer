import os
import unittest

from helpers import CLEAN, folder
from warranty_failure_analyzer.cli import main
from warranty_failure_analyzer.load import SchemaError, load_data


class LoadTests(unittest.TestCase):
    def test_missing_column_is_schema001(self):
        raw = {"claims.csv": "claim_id,claim_date\nC1,2026-03-01\n"}
        with folder(**CLEAN, raw=raw) as d:
            with self.assertRaises(SchemaError) as cm:
                load_data(d)
        self.assertEqual(str(cm.exception), "SCHEMA001 claims.csv serial")

    def test_bad_date_is_schema002(self):
        raw = {"shipments.csv": "serial,model,ship_date\nS1,M,15/01/2026\n"}
        with folder(**CLEAN, raw=raw) as d:
            with self.assertRaises(SchemaError) as cm:
                load_data(d)
        self.assertTrue(str(cm.exception).startswith("SCHEMA002 shipments.csv row 2 ship_date"))

    def test_compact_date_is_rejected(self):
        raw = {"shipments.csv": "serial,model,ship_date\nS1,M,20260115\n"}
        with folder(**CLEAN, raw=raw) as d:
            with self.assertRaises(SchemaError):
                load_data(d)

    def test_header_only_file_gives_no_rows(self):
        with folder(ships=[], parts=CLEAN["parts"], claims=[], lines=[]) as d:
            data = load_data(d)
        self.assertEqual((data.ships, data.claims, data.lines), ([], [], []))

    def test_zero_byte_file_is_schema_error(self):
        with folder(**CLEAN, raw={"repair_lines.csv": ""}) as d:
            with self.assertRaises(SchemaError) as cm:
                load_data(d)
        self.assertTrue(str(cm.exception).startswith("SCHEMA001 repair_lines.csv"))

    def test_extra_columns_are_ignored(self):
        raw = {"model_parts.csv": "model,part,note\nM,P,hello\n"}
        with folder(**CLEAN, raw=raw) as d:
            data = load_data(d)
        self.assertEqual(data.model_parts, [("M", "P")])

    def test_missing_file_is_error(self):
        with folder(**CLEAN) as d:
            os.remove(os.path.join(d, "claims.csv"))
            with self.assertRaises(SchemaError):
                load_data(d)

    def test_cli_exit_2_on_bad_asof(self):
        with folder(**CLEAN) as d:
            self.assertEqual(main(["flags", "--dir", d, "--asof", "2026-13-01"]), 2)


if __name__ == "__main__":
    unittest.main()
