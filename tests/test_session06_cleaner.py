import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from services.session06_cleaner import (
    clean_files, clean_folder, run_exception_tests, write_outputs,
)

ROOT = Path(__file__).resolve().parent.parent
HEADER = b"time,sensor_name,value\n"


class CleanerTests(unittest.TestCase):
    def test_mixed_fixture(self):
        # Synthetic fixture ONLY for automated validation; not a live input source.
        data = HEADER + b"2026-12-30 10:00:02,X,2\n2026-12-30 10:00:00,X,1\n2026-12-30 10:00:01,X,\n2026-02-30 10:00:01,X,2\n2026-12-30 10:00:01,X,abc\n2026-12-30 10:00:01,X,NaN\n2026-12-30 10:00:01,X,999\nbroken\n"
        r = clean_files([("fixture.csv", data)], ranges={"X":[0,10]})
        s = r["summary"]
        self.assertEqual((s["rows_read"], s["kept"], s["rejected"]), (8, 2, 6))
        self.assertTrue(all(x == 1 for x in s["errors"].values()))
        self.assertTrue(s["consistent_counts"])
        self.assertEqual([x["time"] for x in r["cleaned"]], sorted(x["time"] for x in r["cleaned"]))

    def test_required_exception_cases(self):
        tests = run_exception_tests()
        self.assertEqual(len(tests), 3)
        self.assertTrue(all(t["passed"] for t in tests), tests)

    def test_header_alias_order_and_bom(self):
        payload = b"\xef\xbb\xbfreading,sensor,timestamp\n4,Current,2026-12-30 10:00:00\n"
        r = clean_files([("a.csv", payload)])
        self.assertEqual(r["cleaned"][0]["value"], 4.0)
        self.assertEqual(r["summary"]["rows_read"], 1)

    def test_iso_utc_z_timestamp(self):
        payload=b"time,sensor_name,value\n2026-12-30T10:00:00Z,temperature_c,31.4\n"
        r=clean_files([("mqtt.csv",payload)],format_key="iso")
        self.assertEqual(r["cleaned"][0]["time"],"2026-12-30 10:00:00")
        self.assertEqual(r["summary"]["kept"],1)

    def test_header_only_empty_and_bad_utf8(self):
        r = clean_files([("header.csv", HEADER), ("bad.csv", HEADER+b"\xff\n")])
        self.assertEqual(r["summary"]["rows_read"], 1)
        self.assertEqual(r["summary"]["errors"]["broken_row"], 1)
        self.assertTrue(r["summary"]["issues"])

    def test_malformed_quote_recovery(self):
        data = HEADER+b'"broken\n2026-12-30 10:00:00,Current,1\n'
        r = clean_files([("a.csv", data)])
        self.assertEqual((r["summary"]["kept"], r["summary"]["rejected"]), (1, 1))

    def test_optional_ranges_and_gap(self):
        rows = HEADER+b"2026-12-30 10:00:00,X,9999\n2026-12-30 10:00:10,X,4\n"
        r = clean_files([("a.csv", rows)], expected_interval=1)
        self.assertEqual(r["summary"]["kept"], 2)
        self.assertEqual(r["summary"]["possible_gap_count"], 1)
        self.assertEqual(r["summary"]["range_not_checked"], {"X": 2})
        r = clean_files([("a.csv", rows)], ranges={"x":[0,100]})
        self.assertEqual(r["summary"]["errors"]["out_of_range"], 1)

    def test_invalid_settings(self):
        for settings in [{"format_key":"wrong"}, {"ranges":{"X":[2,1]}},
                         {"ranges":{"X":[True,2]}}, {"expected_interval":-1}]:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                clean_files([], **settings)

    def test_recursive_folder_and_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            inputs=root/"inputs"
            (inputs/"nested").mkdir(parents=True)
            p=inputs/"nested"/"a.csv"
            content=HEADER+b"2026-12-30 10:00:00,Current,2\n"
            p.write_bytes(content)
            r=clean_folder(inputs)
            self.assertEqual(r["cleaned"][0]["source_file"],"nested/a.csv")
            out=root/"output"
            write_outputs(r,out,run_exception_tests())
            self.assertEqual(p.read_bytes(),content)
            with ZipFile(out/"evidence.zip") as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(set(z.namelist()),{"cleaned_logs.csv","rejected_logs.csv","summary.json","exception_tests.json"})
                self.assertEqual(json.loads(z.read("summary.json"))["kept"],1)
                self.assertEqual(len(list(csv.DictReader(io.StringIO(z.read("cleaned_logs.csv").decode())))),1)

    def test_formula_neutralization(self):
        r=clean_files([("a.csv",HEADER+b"2026-12-30 10:00:00,=2+2,1\n")])
        with tempfile.TemporaryDirectory() as d:
            write_outputs(r,d)
            with (Path(d)/"cleaned_logs.csv").open() as f:
                self.assertEqual(next(csv.DictReader(f))["sensor_name"],"'=2+2")


if __name__ == "__main__":
    unittest.main()
