"""Review an authorized OpenDART corporate-code XML export for offline names.

Only match exact numeric codes already present in this scanner's cache.
Formal corporate names are fallback names, not verified exchange display names.
No fetch, price lookup, automatic installation, or historical write.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

_LIMIT = 48_000_000
_NUMERIC = re.compile(r"[0-9]{6}")


def inspect_names(export: Path, history_dir: Path, expected_digest: str) -> dict:
    if export.is_symlink() or not export.is_file():
        raise ValueError("Use a regular, extracted CORPCODE.xml file")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("Use the reviewed export's SHA-256 digest")
    with export.open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT or sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Export size or reviewed digest mismatch")
    xml = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        raise ValueError("Unexpected XML declaration")
    root = ElementTree.fromstring(xml)
    if root.tag != "result" or not root.findall("list"):
        raise ValueError("Expected an OpenDART corporate-code export, not an error response")
    expected = {p.stem for p in history_dir.iterdir() if p.suffix == ".csv" and p.is_file() and not p.is_symlink()}
    if not expected:
        raise ValueError("No cached histories to match")
    observations: dict[str, set[str]] = {}
    for row in root.findall("list"):
        code = (row.findtext("stock_code") or "").strip()
        if code not in expected or not _NUMERIC.fullmatch(code):
            continue
        name = (row.findtext("corp_name") or "").strip()
        if (not name or len(name) > 120 or any(ord(c) < 32 for c in name)
                or name.isdecimal() or name.startswith(("=", "+", "-", "@"))):
            continue
        observations.setdefault(code, set()).add(name)
    ambiguous = sorted(k for k, v in observations.items() if len(v) != 1)
    names = {k: next(iter(v)) for k, v in sorted(observations.items()) if len(v) == 1}
    return {"names": names, "expected_count": len(expected),
            "missing": sorted(expected - set(names) - set(ambiguous)), "ambiguous": ambiguous,
            "non_numeric_symbols_unmapped": sorted(k for k in expected if not _NUMERIC.fullmatch(k))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export", type=Path, required=True)
    p.add_argument("--history", type=Path, required=True)
    p.add_argument("--approved-sha256", required=True)
    p.add_argument("--preview-csv", action="store_true", help="print reviewed candidates, never install them")
    args = p.parse_args(argv)
    try:
        result = inspect_names(args.export, args.history, args.approved_sha256)
    except (ValueError, OSError, ElementTree.ParseError) as exc:
        p.error(str(exc))
    names = result.pop("names")
    print(json.dumps({"matched_count": len(names), **result}, ensure_ascii=False),
          file=sys.stderr if args.preview_csv else sys.stdout)
    if args.preview_csv:
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(["Code", "Name", "market"])
        w.writerows((code, name, "OpenDART 법인명") for code, name in names.items())
    return 0 if not result["missing"] and not result["ambiguous"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
