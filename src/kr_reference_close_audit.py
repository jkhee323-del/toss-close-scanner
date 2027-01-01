"""Compare one completed session to an independently obtained local reference.

The caller supplies an already-authorized normalized CSV, not a provider
response or credentials. The venue and close-basis columns are assertions to
check, not proof of provenance or usage rights. This command cannot certify
an OHLCV row, infer volume scope, repair cache files, or pass a release gate.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

_SYMBOL = re.compile(r"[A-Z0-9]{6}", re.ASCII)
_REF_FIELDS = ("symbol", "date", "venue", "close_basis", "close", "volume")
_CACHE_FIELDS = ("date", "open", "high", "low", "close", "volume")


def _rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError("Unexpected CSV columns")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed CSV row")
            yield row


def _figures(row):
    try:
        close, volume = Decimal(row["close"]), Decimal(row["volume"])
        if (not close.is_finite() or close <= 0 or not volume.is_finite()
                or volume < 0 or volume != volume.to_integral_value()):
            raise ValueError("Invalid close or volume")
    except InvalidOperation as exc:
        raise ValueError("Invalid close or volume") from exc
    return close, volume


def audit(root: Path, reference: Path, session: date, symbols: list[str]) -> dict:
    """Return statuses only; do not fetch, persist reference rows, or emit quotes."""
    if not symbols or len(set(symbols)) != len(symbols) or any(not _SYMBOL.fullmatch(s) for s in symbols):
        raise ValueError("Provide distinct exact six-character codes")
    if session >= datetime.now(ZoneInfo("Asia/Seoul")).date() or session.weekday() >= 5:
        raise ValueError("Choose a prior completed weekday session")
    target = session.isoformat()
    references = {}
    for row in _rows(reference, _REF_FIELDS):
        symbol = row["symbol"]
        if not _SYMBOL.fullmatch(symbol) or row["date"] != target:
            raise ValueError("Reference must contain exact symbol codes for the requested session only")
        if (row["venue"], row["close_basis"]) != ("KRX", "regular_unadjusted"):
            raise ValueError("Reference must declare KRX regular unadjusted close")
        if symbol in references:
            raise ValueError("Duplicate reference symbol for the session")
        references[symbol] = _figures(row)
    if not references:
        raise ValueError("Empty reference")
    results = {}
    for symbol in symbols:
        if symbol not in references:
            results[symbol] = {"status": "reference_missing"}
            continue
        history = root / f"{symbol}.csv"
        if not history.is_file():
            results[symbol] = {"status": "cache_file_missing"}
            continue
        try:
            candidates = [_figures(r) for r in _rows(history, _CACHE_FIELDS) if r["date"] == target]
            if len(candidates) > 1:
                raise ValueError("Duplicate cache session")
        except (ValueError, csv.Error, UnicodeError, OSError):
            results[symbol] = {"status": "cache_invalid"}
            continue
        if not candidates:
            results[symbol] = {"status": "cache_session_missing"}
            continue
        close_matches = candidates[0][0] == references[symbol][0]
        volume_matches = candidates[0][1] == references[symbol][1]
        results[symbol] = {"status": "close_matches_reference" if close_matches else "close_mismatch",
                           "volume_numerically_matches": volume_matches}
    return {"session": target, "reference_provenance_verified": False,
            "counts": dict(Counter(r["status"] for r in results.values())), "symbols": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-root", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True,
                        help="Authorized normalized CSV: " + ",".join(_REF_FIELDS))
    parser.add_argument("--session", type=date.fromisoformat, required=True)
    parser.add_argument("--symbol", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        result = audit(args.cache_root, args.reference, args.session, args.symbol)
    except (ValueError, OSError, csv.Error, UnicodeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["counts"].get("close_matches_reference") == len(args.symbol) else 1


if __name__ == "__main__":
    raise SystemExit(main())
