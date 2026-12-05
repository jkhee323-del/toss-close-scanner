"""Bounded, read-only US history expansion feasibility pilot."""
from pathlib import Path
import argparse
from collections import Counter
import json
import re
import time

import numpy as np
import pandas as pd

from .price_history import normalize_yahoo_chart
from .market_freshness import estimated_last_completed_session
from .long_term_scanner import analyze_stock


def select_missing(root, limit=12):
    if not 1 <= limit <= 12:
        raise ValueError("Pilot limit must be 1–12")
    root = Path(root)
    roster = pd.read_csv(root / "us_universe.csv", dtype=str)
    symbols = sorted({s for s in roster.loc[roster["country"] == "미국", "ticker"].dropna()
                      if re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,11}", s)})
    missing = [s for s in symbols if not (root / "global_history" / f"{s}.csv").exists()]
    n = min(limit, len(missing))
    return len(symbols), len(missing), [missing[i * len(missing) // n] for i in range(n)] if n else []


def evaluate(symbol, raw, target):
    # Require explicit ticker identity, not a single unnamed Yahoo series.
    if not isinstance(raw.columns, pd.MultiIndex) or symbol not in raw.columns.get_level_values(-1):
        raise ValueError("Ticker identity unverified")
    history = normalize_yahoo_chart(raw, symbol)
    history = history.loc[history["date"] <= pd.Timestamp(target)].copy()
    if history.empty:
        return "no_completed_session", 0
    if not np.isfinite(history[["open", "high", "low", "close", "volume"]]).all().all():
        return "nonfinite_prices", len(history)
    if history["date"].iloc[-1] != pd.Timestamp(target):
        return "older_session", len(history)
    if len(history) < 241:
        return "insufficient_history", len(history)
    if analyze_stock(Path(symbol + ".csv"), 240, history_frame=history) is None:
        return "technical_validation_failed", len(history)
    return "technical_candidate", len(history)


def pilot(root, limit=12, fetch=None):
    root = Path(root)
    total, missing, chosen = select_missing(root, limit)
    # Cache reference sessions must agree; these are not official exchange-calendar proof.
    dates = [pd.to_datetime(pd.read_csv(root / "global_history" / (s + ".csv"))["date"]).max()
             for s in ("AAPL", "MSFT")]
    target = estimated_last_completed_session("US")
    if any(pd.isna(d) or d.normalize() != target for d in dates):
        raise RuntimeError("Cached reference session does not match estimated completed session")
    if fetch is None:
        import yfinance as yf
        def fetch(symbol):
            return yf.download(symbol, period="2y", interval="1d", auto_adjust=False,
                               progress=False, threads=False, timeout=12, multi_level_index=True)
    rows = []
    for symbol in chosen:
        try:
            status, count = evaluate(symbol, fetch(symbol), target)
            rows.append({"symbol": symbol, "status": status, "rows": count})
        except Exception as exc:
            rows.append({"symbol": symbol, "status": "provider_or_validation_failure", "error": type(exc).__name__})
        # Do not retry any failure or continue requests after a suspected provider denial.
        if rows[-1]["status"] == "provider_or_validation_failure":
            break
        time.sleep(0.5)
    return {"configured_safe_symbols": total, "missing_safe_symbols": missing,
            "selected": chosen, "tested": len(rows), "target": str(target.date()),
            "counts": dict(Counter(r["status"] for r in rows)), "results": rows,
            "price_files_written": 0,
            "note": "Technical eligibility only; no independent price or redistribution-rights verification."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=12)
    args = ap.parse_args()
    print("US expansion pilot:", json.dumps(pilot(args.root, args.limit), ensure_ascii=False))


if __name__ == "__main__":
    main()
