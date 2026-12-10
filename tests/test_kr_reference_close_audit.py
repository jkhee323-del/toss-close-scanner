from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

from src.kr_reference_close_audit import audit, main


DAY = date(2020, 1, 6)
HEADER = "symbol,date,venue,close_basis,close,volume\n"
CACHE_HEADER = "date,open,high,low,close,volume\n"


class ReferenceCloseAudit(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.reference = self.root / "reference.csv"

    def reference_row(self, symbol="000150", day=DAY, venue="KRX", basis="regular_unadjusted",
                      close=636, volume=197):
        return f"{symbol},{day},{venue},{basis},{close},{volume}\n"

    def run_audit(self, *symbols):
        return audit(self.root, self.reference, DAY, list(symbols))

    def save(self, symbol, rows):
        p = self.root / f"{symbol}.csv"
        p.write_text(CACHE_HEADER + rows, encoding="utf-8-sig")
        return p

    def test_same_date_and_volume_are_not_close_evidence(self):
        self.reference.write_text(HEADER + self.reference_row())
        cache = self.save("000150", f"{DAY},650,700,590,643,197\n")
        before = cache.read_bytes()
        r = self.run_audit("000150")
        self.assertEqual(r["symbols"]["000150"], {"status": "close_mismatch", "volume_numerically_matches": True})
        self.assertFalse(r["reference_provenance_verified"])
        self.assertEqual(cache.read_bytes(), before)

    def test_match_is_only_close_comparison_and_volume_is_reported_separately(self):
        self.reference.write_text(HEADER + self.reference_row())
        self.save("000150", f"{DAY},650,700,590,636.0,198\n")
        self.assertEqual(self.run_audit("000150")["symbols"]["000150"],
                         {"status": "close_matches_reference", "volume_numerically_matches": False})

    def test_does_not_swap_share_classes_or_dates(self):
        self.reference.write_text(HEADER + self.reference_row() + self.reference_row("00088K"))
        self.save("00088K", "2020-01-07,650,700,590,636,197\n")
        self.assertEqual(self.run_audit("000155", "00088K", "000150")["counts"],
                         {"reference_missing": 1, "cache_session_missing": 1, "cache_file_missing": 1})

    def test_refuses_nxt_after_hours_and_wrong_session(self):
        for entry in (self.reference_row(venue="NXT"), self.reference_row(basis="final_trade"),
                      self.reference_row(day=date(2020, 1, 7))):
            with self.subTest(entry=entry):
                self.reference.write_text(HEADER + entry)
                with self.assertRaises(ValueError):
                    self.run_audit("000150")

    def test_duplicate_reference_invalid_number_and_invalid_symbol_fail(self):
        for rows in (self.reference_row() * 2, self.reference_row(close="NaN"),
                     self.reference_row(volume="-1"), self.reference_row(symbol="../../")):
            with self.subTest(rows=rows):
                self.reference.write_text(HEADER + rows)
                with self.assertRaises(ValueError):
                    self.run_audit("000150")
        with self.assertRaises(ValueError):
            self.run_audit("../x00")

    def test_duplicate_cache_date_and_noninteger_volume_report_invalid(self):
        self.reference.write_text(HEADER + self.reference_row())
        for rows in (f"{DAY},650,700,590,636,197\n" * 2, f"{DAY},650,700,590,636,197.5\n"):
            self.save("000150", rows)
            self.assertEqual(self.run_audit("000150")["counts"], {"cache_invalid": 1})

    def test_cli_returns_nonzero_on_mismatch_and_never_prints_quotes(self):
        self.reference.write_text(HEADER + self.reference_row())
        self.save("000150", f"{DAY},650,700,590,643,197\n")
        output = StringIO()
        args = ["--cache-root", str(self.root), "--reference", str(self.reference),
                "--session", str(DAY), "--symbol", "000150"]
        with redirect_stdout(output):
            self.assertEqual(main(args), 1)
        self.assertEqual(json.loads(output.getvalue())["counts"], {"close_mismatch": 1})
        self.assertNotIn("643", output.getvalue())
        self.assertNotIn("636", output.getvalue())
        self.reference.write_text(HEADER + self.reference_row(venue="NXT"))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            main(args)
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
