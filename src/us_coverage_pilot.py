"""Bounded US missing-history research pilot; no publication or production writes."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

import pandas as pd

from .long_term_scanner import get_recommendations_with_coverage, analyze_stock
from .market_freshness import estimated_last_completed_session
from .price_history import normalize_yahoo_chart


def missing_symbols(root: Path, limit: int) -> list[str]:
    if not 1 <= limit <= 12:
        raise ValueError("Pilot limit must be 1-12")
    roster = pd.read_csv(root / "us_universe.csv", dtype=str)
    symbols = sorted(set(roster["ticker"].dropna()))
    missing = [s for s in symbols if re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", s)
               and not (root / "global_history" / (s + ".csv")).exists()]
    n = min(limit, len(missing))
    return [missing[i * len(missing) // n] for i in range(n)] if n else []


def validate_pilot(raw: pd.DataFrame, symbol: str, session: pd.Timestamp) -> pd.DataFrame:
    # Require explicit symbol identity; no fallback to unlabeled price frames.
    if raw is None or raw.empty:
        raise ValueError("empty_response")
    if not isinstance(raw.columns, pd.MultiIndex) or set(raw.columns.get_level_values(-1)) != {symbol}:
        raise ValueError("ticker_identity_unverified")
    frame = normalize_yahoo_chart(raw, symbol)
    frame = frame.loc[frame["date"] <= session].reset_index(drop=True)
    if len(frame) < 241 or frame["date"].iloc[-1] != session:
        raise ValueError("insufficient_or_stale_history")
    if analyze_stock(Path(symbol + ".csv"), 240, history_frame=frame) is None:
        raise ValueError("technical_eligibility_failed")
    return frame


def download(symbol):
    import yfinance as yf
    return yf.download(symbol, period="2y", interval="1d", auto_adjust=False,
                       progress=False, threads=False, timeout=12, multi_level_index=True)


def pilot(root: Path, limit=12, fetch=download, *, now=None, delay=1.0):
    chosen = missing_symbols(root, limit)
    _, before = get_recommendations_with_coverage("4", "US", data_dir=root)
    # Compare against the same observed cached ranking date; weekday estimate
    # is merely a conservative upper cutoff, not an exchange calendar proof.
    if before["ranking_session"] is None:
        raise ValueError("No baseline ranking session")
    session = pd.Timestamp(before["ranking_session"])
    if session != estimated_last_completed_session("US", now=now):
        raise ValueError("Baseline does not match estimated completed session")
    records = []
    with tempfile.TemporaryDirectory(prefix="us-coverage-pilot-") as tmp:
        dest = Path(tmp)
        shutil.copytree(root / "global_history", dest / "global_history")
        shutil.copy2(root / "us_universe.csv", dest / "us_universe.csv")
        for symbol in chosen:
            try:
                raw = fetch(symbol)
            except Exception as exc:
                records.append({"symbol": symbol, "status": "provider_error_stop", "error_type": type(exc).__name__})
                break
            if raw is None or raw.empty:
                records.append({"symbol": symbol, "status": "empty_response_stop"})
                break
            try:
                frame = validate_pilot(raw, symbol, session)
                path = dest / "global_history" / (symbol + ".csv")
                if path.exists():
                    raise ValueError("existing_file")
                frame.to_csv(path, index=False)
                records.append({"symbol": symbol, "status": "eligible", "rows": len(frame)})
            except (ValueError, TypeError, KeyError, IndexError) as exc:
                records.append({"symbol": symbol, "status": "validation_rejected", "error_type": type(exc).__name__})
            if delay:
                time.sleep(delay)
        _, after = get_recommendations_with_coverage("4", "US", data_dir=dest)
        if after["ranking_session"] != before["ranking_session"]:
            raise RuntimeError("Ranking date changed; comparison invalid")
        added = sum(r["status"] == "eligible" for r in records)
        if after["ranked"] - before["ranked"] != added:
            raise RuntimeError("Coverage did not reconcile")
    return {"session": session.date().isoformat(), "roster": before["universe_size"],
            "missing_before": before["missing_history"], "planned": len(chosen),
            "attempted": len(records), "eligible": added, "ranked_before": before["ranked"],
            "ranked_after_temporary": after["ranked"], "records": records,
            "production_price_files_written": 0}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--limit", type=int, default=12)
    a = p.parse_args()
    print("US coverage pilot:", json.dumps(pilot(a.root, a.limit), ensure_ascii=False))


if __name__ == "__main__":
    main()
