from hashlib import sha256
from pathlib import Path
import contextlib
import io
import tempfile
import unittest

from src.kr_dart_name_fallback import inspect_names, main


class DartNameFallbackTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.hist = self.root / "history"
        self.hist.mkdir()
        self.export = self.root / "CORPCODE.xml"

    def rows(self, codes):
        for code in codes:
            (self.hist / f"{code}.csv").write_bytes(b"unchanged")

    def write(self, body):
        self.export.write_text(body, encoding="utf8")
        return sha256(self.export.read_bytes()).hexdigest()

    def test_exact_code_without_inferred_preferred_name(self):
        self.rows(["000880", "00088K", "032350"])
        digest = self.write("<result><list><stock_code>000880</stock_code><corp_name>회사 가</corp_name></list><list><stock_code>032350</stock_code><corp_name>회사 나</corp_name></list></result>")
        out = inspect_names(self.export, self.hist, digest)
        self.assertEqual(out["names"], {"000880": "회사 가", "032350": "회사 나"})
        self.assertEqual(out["missing"], ["00088K"])
        self.assertEqual(out["non_numeric_symbols_unmapped"], ["00088K"])

    def test_ambiguous_name_cannot_win(self):
        self.rows(["032350"])
        digest = self.write("<result><list><stock_code>032350</stock_code><corp_name>회사 가</corp_name></list><list><stock_code>032350</stock_code><corp_name>회사 나</corp_name></list></result>")
        out = inspect_names(self.export, self.hist, digest)
        self.assertEqual(out["names"], {})
        self.assertEqual(out["ambiguous"], ["032350"])

    def test_cli_is_preview_only(self):
        self.rows(["032350"])
        digest = self.write("<result><list><stock_code>032350</stock_code><corp_name>회사 가</corp_name></list></result>")
        out, err = io.StringIO(), io.StringIO()
        args = ["--export", str(self.export), "--history", str(self.hist), "--approved-sha256", digest, "--preview-csv"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(args), 0)
        self.assertIn("032350,회사 가", out.getvalue())
        self.assertEqual((self.hist / "032350.csv").read_bytes(), b"unchanged")
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_unreviewed_or_error_exports_rejected(self):
        self.rows(["032350"])
        digest = self.write("<result><status>010</status></result>")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            inspect_names(self.export, self.hist, "0" * 64)
        with self.assertRaisesRegex(ValueError, "error response"):
            inspect_names(self.export, self.hist, digest)
        digest = self.write("<!DOCTYPE result><result/>")
        with self.assertRaisesRegex(ValueError, "Unexpected XML"):
            inspect_names(self.export, self.hist, digest)
