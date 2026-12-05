"""Read-only, bounded Korean stale-cache diagnosis. Never publishes price data."""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path
import pandas as pd

from .kr_refresh_watchdog import probe
from .kr_naver_provider import fetch_naver_ohlcv
from .kr_recent_refresh_guard import verified_new_candles


def classify(path: Path, target: pd.Timestamp, fetch=fetch_naver_ohlcv) -> dict:
    """Use the existing append gate unchanged; distinguish data gaps from provider rejection."""
    target = pd.Timestamp(target).normalize()
    out = {"symbol": path.stem}
    try:
        saved = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
        if saved.empty or saved["date"].isna().any() or saved["date"].duplicated().any():
            return {**out, "status": "invalid_cache"}
        last = pd.Timestamp(saved["date"].max()).normalize()
        out["stored"] = last.date().isoformat()
        if last == target:
            return {**out, "status": "already_current"}
        if last > target:
            return {**out, "status": "future_cache"}
        if len(path.stem) != 6 or not path.stem.isdigit():
            return {**out, "status": "unsupported_naver_symbol"}
        raw = fetch(path.stem, (last - pd.Timedelta(days=21)).date().isoformat(),
                    (target + pd.Timedelta(days=1)).date().isoformat())
        additions = verified_new_candles(saved, raw, target)
        if additions.empty:
            return {**out, "status": "no_new_verified_session"}
        observed = pd.Timestamp(additions["date"].max()).normalize()
        # Even valid append-only observations are not proof of every intervening session.
        return {**out, "status": "append_candidate" if observed == target else "partial_candidate",
                "candidate_session": observed.date().isoformat(), "candidate_rows": len(additions)}
    except Exception as exc:
        message = str(exc).lower()
        if "adjustment bases disagree" in message:
            status = "price_basis_mismatch"
        elif "insufficient independent overlap" in message:
            status = "insufficient_overlap"
        elif "invalid provider ohlcv" in message or "invalid alternative provider feed" in message:
            status = "invalid_provider_prices"
        else:
            status = "provider_or_cache_error"
        return {**out, "status": status, "error_type": type(exc).__name__}


def diagnose(root: Path, limit: int = 20) -> dict:
    if not 1 <= limit <= 30:
        raise ValueError("Pilot limit must be between 1 and 30")
    observed = probe(root)
    if not observed["reference_agreement"] or observed["session_coverage"] is None:
        raise RuntimeError("Reference session not corroborated")
    coverage = observed["session_coverage"]
    stale = coverage["symbols"]["stale"]
    # Select deterministic spread across stale codes, prioritizing unsupported symbols
    # only for a separate local count; this is not a random/statistical sample.
    numeric = [s for s in stale if len(s) == 6 and s.isdigit()]
    unsupported = [s for s in stale if s not in numeric]
    n = min(limit, len(numeric))
    chosen = [numeric[i * len(numeric) // n] for i in range(n)] if n else []
    results = []
    for symbol in chosen:
        results.append(classify(root / (symbol + ".csv"), pd.Timestamp(coverage["confirmed_session"])))
        time.sleep(0.15)
    return {"confirmed_session": coverage["confirmed_session"], "coverage": coverage["counts"],
            "total": coverage["total"], "unsupported_stale_count": len(unsupported),
            "unsupported_stale_symbols": unsupported, "pilot_size": n,
            "pilot_counts": dict(Counter(row["status"] for row in results)), "pilot_rows": results,
            "price_files_written": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/history"))
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    print("KR refresh diagnostic:", json.dumps(diagnose(args.root, args.limit), ensure_ascii=False))


if __name__ == "__main__":
    main()
