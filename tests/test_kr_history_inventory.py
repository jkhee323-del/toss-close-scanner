"""Membership must not be inferred from file count alone."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from src.kr_history_inventory import audit_inventory, main


class KoreanInventoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cache = root / "cache"
        self.cache.mkdir()
        self.expected = root / "expected.txt"
        self.expected.write_text("005930\n00088K\n", encoding="utf-8-sig")

    def rows(self, *codes):
        for code in codes:
            (self.cache / f"{code}.csv").write_bytes(b"not read by membership audit")

    def test_exact_match_keeps_leading_zero_and_preferred_code(self):
        self.rows("005930", "00088K")
        (self.cache / "README.md").touch()
        self.assertTrue(audit_inventory(self.cache, self.expected)["symbol_inventory_matches"])

    def test_equal_size_substitution_is_rejected(self):
        self.rows("005930", "000880")
        result = audit_inventory(self.cache, self.expected)
        self.assertEqual(result["observed"], result["expected"])
        self.assertEqual(result["missing"], ["00088K"])
        self.assertEqual(result["unexpected"], ["000880"])
        self.assertFalse(result["symbol_inventory_matches"])

    def test_invalid_expected_lists(self):
        for bad in ["", "005930\n005930\n", "5930\n", "00088k\n", "005930 \n", "005930\n\n"]:
            with self.subTest(bad=bad):
                self.expected.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    audit_inventory(self.cache, self.expected)

    def test_non_regular_csv_entries_cannot_replace_a_symbol(self):
        self.rows("005930")
        (self.cache / "00088K.csv").mkdir()
        (self.cache / "005930.CSV").touch()
        result = audit_inventory(self.cache, self.expected)
        self.assertEqual(result["missing"], ["00088K"])
        self.assertEqual(result["invalid_entries"], ["00088K.csv", "005930.CSV"])
        self.assertFalse(result["symbol_inventory_matches"])

    def test_cli_pass_mismatch_and_unreadable_are_distinct(self):
        args = ["--root", str(self.cache), "--expected", str(self.expected)]
        for code in [1, 0]:
            if code == 0:
                self.rows("005930", "00088K")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(args), code)
            self.assertEqual(json.loads(out.getvalue())["symbol_inventory_matches"], code == 0)
        self.expected.unlink()
        with self.assertRaises(SystemExit) as error, redirect_stderr(io.StringIO()):
            main(args)
        self.assertEqual(error.exception.code, 2)
