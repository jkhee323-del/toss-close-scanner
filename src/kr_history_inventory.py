"""Compare Korean cache filenames to an independently pinned symbol list.

This is an offline membership check, not validation of prices or dates.
Give it a trusted baseline (one exact symbol per line), not a list generated
from the directory being checked. No ticker is normalized or mapped.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

_SYMBOL = re.compile(r"[0-9][A-Z0-9]{5}")


def audit_inventory(history_dir: Path, expected_file: Path) -> dict:
    expected_rows = expected_file.read_text(encoding="utf-8-sig").splitlines()
    if not expected_rows or any(not _SYMBOL.fullmatch(code) for code in expected_rows):
        raise ValueError("expected list must contain one exact Korean symbol per line")
    expected = set(expected_rows)
    if len(expected) != len(expected_rows):
        raise ValueError("expected list repeats a symbol")

    observed, invalid_entries = set(), []
    for path in history_dir.iterdir():
        if path.suffix.lower() != ".csv":
            continue
        if path.suffix != ".csv" or path.is_symlink() or not path.is_file():
            invalid_entries.append(path.name)
        else:
            observed.add(path.stem)
    missing = sorted(expected - observed)
    unexpected = sorted(observed - expected)
    return {
        "expected": len(expected),
        "observed": len(observed),
        "missing": missing,
        "unexpected": unexpected,
        "invalid_entries": sorted(invalid_entries),
        "symbol_inventory_matches": not (missing or unexpected or invalid_entries),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="directory of Korean history CSVs")
    parser.add_argument("--expected", type=Path, required=True, help="trusted baseline, one symbol per line")
    args = parser.parse_args(argv)
    try:
        result = audit_inventory(args.root, args.expected)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["symbol_inventory_matches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
