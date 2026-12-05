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


# Roster labels are a conservative local filter, not an official security master.
_EQUITY_LABEL = re.compile(
    r"(?:(?:class\s+[a-z0-9]+\s+)?(?:common stock|common shares|ordinary shares)"
    r"|american depositary (?:shares|receipts))(?:\s*\([^)]*\))?", re.I)
_OTHER_LABEL = re.compile(
    r"\b(?:warrants?|units?|rights?|notes?|bonds?|debentures?|preferred|preference|fund|etf)\b", re.I)


def classify_missing(root: Path) -> dict[str, list[str]]:
    roster = pd.read_csv(root / "us_universe.csv", dtype=str)
    if not {"ticker", "name", "country"}.issubset(roster.columns):
        raise ValueError("Roster must include ticker, name and country")
    if roster["ticker"].isna().any() or roster["ticker"].duplicated().any():
        raise ValueError("Missing or duplicate ticker")
    groups = {"equity_label": [], "other_label": [], "unclassified": []}
    for row in roster.itertuples(index=False):
        symbol = str(row.ticker)
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", symbol):
            groups["unclassified"].append(symbol)
            continue
        if (root / "global_history" / (symbol + ".csv")).is_file():
            continue
        name = str(row.name)
        suffix = name.rsplit(" - ", 1)[-1] if " - " in name else ""
        status = "unclassified"
        if row.country == "미국" and suffix:
            if _OTHER_LABEL.search(suffix):
                status = "other_label"
            elif _EQUITY_LABEL.fullmatch(suffix):
                status = "equity_label"
        groups[status].append(symbol)
    return {key: sorted(value) for key, value in groups.items()}


def missing_symbols(root: Path, limit: int, exclude=()) -> list[str]:
    if not 1 <= limit <= 12:
        raise ValueError("Pilot limit must be 1-12")
    excluded = set(exclude)
    missing = [symbol for symbol in classify_missing(root)["equity_label"] if symbol not in excluded]
    n = min(limit, len(missing))
    return [missing[i * len(missing) // n] for i in range(n)] if n else []


def select_reviewed_symbols(root: Path, symbols) -> list[str]:
    """Recheck an explicit prior-pilot list without broadening discovery limits."""
    chosen = list(symbols)
    if not 1 <= len(chosen) <= 24 or len(chosen) != len(set(chosen)):
        raise ValueError("Reviewed list must contain 1-24 unique symbols")
    eligible = set(classify_missing(root)["equity_label"])
    if not set(chosen).issubset(eligible):
        raise ValueError("Reviewed list contains non-missing or ineligible symbols")
    return chosen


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


def pilot(root: Path, limit=12, fetch=download, *, now=None, delay=1.0, exclude=(), reviewed_symbols=None):
    groups = classify_missing(root)
    excluded = sorted(set(exclude))
    if reviewed_symbols is not None and excluded:
        raise ValueError("Explicit reviewed list cannot be combined with exclusions")
    chosen = (missing_symbols(root, limit, excluded) if reviewed_symbols is None
              else select_reviewed_symbols(root, reviewed_symbols))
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
            "missing_before": before["missing_history"], "missing_label_counts": {k: len(v) for k, v in groups.items()},
            "selection_mode": "reviewed" if reviewed_symbols is not None else "discovery",
            "excluded_prior_symbols": excluded, "planned_symbols": chosen, "planned": len(chosen),
            "attempted": len(records), "eligible": added, "ranked_before": before["ranked"],
            "ranked_after_temporary": after["ranked"], "records": records,
            "production_price_files_written": 0}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--exclude", nargs="*", default=[], help="Prior attempted tickers to omit from this bounded pilot")
    p.add_argument("--reviewed-symbols", nargs="+", help="Explicit bounded list from previously reviewed pilots")
    a = p.parse_args()
    print("US coverage pilot:", json.dumps(pilot(a.root, a.limit, exclude=a.exclude,
                                                 reviewed_symbols=a.reviewed_symbols), ensure_ascii=False))


if __name__ == "__main__":
    main()
