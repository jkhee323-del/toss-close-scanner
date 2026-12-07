"""Read-only Korean daily cache watchdog using an independently sourced session.

The watchdog distinguishes 'no completed new market day' from 'new independently
observed market session not yet cached'. It never uses a guessed holiday list,
and refuses to mutate prices when the independent price basis differs.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

import pandas as pd

from .kr_naver_provider import fetch_naver_ohlcv, validate_naver_overlap

REFERENCE_SYMBOLS = ("005930", "000660")
MIN_MATCHES = 3


def audit_session_coverage(history_dir: Path, confirmed: pd.Timestamp) -> dict:
    """Audit all saved session dates; no price edits or guessed missing candles.

    A current date is only a freshness observation, not a price-quality pass.
    """
    target = pd.Timestamp(confirmed).normalize()
    groups = {"current": [], "stale": [], "future": [], "invalid": []}
    for path in sorted(history_dir.glob("*.csv")):
        try:
            dates = pd.to_datetime(pd.read_csv(path, usecols=["date"])["date"],
                                   errors="coerce", utc=True).dt.tz_localize(None).dt.normalize()
            if dates.empty or dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
                groups["invalid"].append(path.stem)
                continue
            last = dates.iloc[-1]
            status = "future" if last > target else "stale" if last < target else "current"
            groups[status].append(path.stem)
        except (OSError, ValueError, TypeError, KeyError, pd.errors.ParserError):
            groups["invalid"].append(path.stem)
    counts = {key: len(symbols) for key, symbols in groups.items()}
    return {"confirmed_session": target.date().isoformat(), "total": sum(counts.values()),
            "counts": counts, "symbols": groups,
            "complete": counts["current"] > 0 and all(counts[key] == 0 for key in ("stale", "future", "invalid"))}


def probe(reference_dir: Path, cutoff: pd.Timestamp | None = None) -> dict:
    if cutoff is None:
        from .auto_update import _latest_complete_kr_date
        as_of = _latest_complete_kr_date()
    else:
        as_of = pd.Timestamp(cutoff).normalize()
    results = []
    for symbol in REFERENCE_SYMBOLS:
        file = reference_dir / f"{symbol}.csv"
        cached = pd.read_csv(file)
        cached["date"] = pd.to_datetime(cached["date"], errors="coerce").dt.normalize()
        if cached.empty or cached["date"].isna().any() or cached["date"].duplicated().any():
            raise ValueError(f"{symbol}: invalid cached session dates")
        last = cached["date"].max()
        start = (last - pd.Timedelta(days=28)).date().isoformat()
        end = (as_of + pd.Timedelta(days=1)).date().isoformat()
        live = fetch_naver_ohlcv(symbol, start, end)
        live = live.loc[live["date"] <= as_of].copy()
        if live.empty:
            raise ValueError(f"{symbol}: no completed independent market sessions")
        matches = validate_naver_overlap(cached.tail(25), live, minimum_matches=MIN_MATCHES)
        observed = live["date"].max()
        results.append({
            "symbol": symbol,
            "stored": last.date().isoformat(),
            "provider": observed.date().isoformat(),
            "overlap": matches,
            "missing": bool(observed > last),
        })
    # Both reference symbols must corroborate the same session before
    # treating the remaining universe as stale. Never guess a holiday.
    reference_missing = any(item["missing"] for item in results)
    agreed = len({row["provider"] for row in results}) == 1
    coverage = audit_session_coverage(reference_dir, pd.Timestamp(results[0]["provider"])) if agreed else None
    partial = bool(coverage and coverage["counts"]["stale"])
    return {
        "as_of_cutoff": as_of.date().isoformat(),
        "needs_refresh": reference_missing or partial,
        "reference_needs_refresh": reference_missing,
        "partial_refresh_needed": partial,
        "reference_agreement": agreed,
        "session_coverage": coverage,
        "reference_symbols": results,
        "provider_latest": max(row["provider"] for row in results),
        "cached_latest": max(row["stored"] for row in results),
    }


def _session_arg(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD for a completed KRX session") from exc
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/history"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh-if-needed", action="store_true")
    mode.add_argument("--audit-session", type=_session_arg,
                      help="read-only date coverage for an externally confirmed KRX session (YYYY-MM-DD)")
    parser.add_argument("--expected-symbol-count", type=int,
                        help="expected number of history files; required in exact-date audit mode")
    args = parser.parse_args(argv)
    if args.audit_session:
        if args.expected_symbol_count is None or args.expected_symbol_count <= 0:
            parser.error("--audit-session requires a positive --expected-symbol-count")
        audit = audit_session_coverage(args.root, pd.Timestamp(args.audit_session))
        ready = audit["complete"] and audit["total"] == args.expected_symbol_count
        summary = {"session": audit["confirmed_session"], "cache_files": audit["total"],
                   "expected_symbol_count": args.expected_symbol_count, "counts": audit["counts"],
                   "date_coverage_complete": ready}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0 if ready else 1
    if args.expected_symbol_count is not None:
        parser.error("--expected-symbol-count requires --audit-session")
    before = probe(args.root)
    print("Korea watchdog:", json.dumps(before, ensure_ascii=False), flush=True)
    if not args.refresh_if_needed:
        return 0
    if not before["needs_refresh"]:
        print("Korea watchdog: no stale-session retry requested; inspect coverage and reference agreement.")
        return 0
    from .auto_update import KR_HISTORY, update_korea
    if args.root.resolve() != KR_HISTORY.resolve():
        raise ValueError("Refresh root must match the updater history directory")
    # One bounded retry only. Existing overlap checks still gate every write.
    update_korea()
    after = probe(args.root)
    print("Korea watchdog after refresh:", json.dumps(after, ensure_ascii=False), flush=True)
    if after["reference_needs_refresh"]:
        raise RuntimeError("Korea reference cache still lacks a confirmed completed session")
    if not after["reference_agreement"] or not (after["session_coverage"] or {}).get("complete", False):
        print("WARNING: Korean universe is still incomplete; preserve verified updates, exclude stale symbols and review coverage.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
