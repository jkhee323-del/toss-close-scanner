"""Read-only third-feed cross-check of isolated Korean close disagreements.

Yahoo is a corroborating vendor, not proof of official KRX settlement or
corporate actions. No repair or historical overwrite is authorized here.
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .kr_naver_provider import fetch_naver_ohlcv
from .kr_refresh_diagnostic import describe_price_basis
from .price_history import normalize_yahoo_chart
from .search import load_kr_listing
from .data_integrity_audit import check_ohlcv_quality

SYMBOLS = ("000155", "000500", "000880", "003120", "006120", "010130")
SUFFIX = {"KOSPI": ".KS", "KOSDAQ": ".KQ", "KOSPI GLOBAL": ".KS", "KOSDAQ GLOBAL": ".KQ"}


def close_series(frame, cutoff):
    issue, _ = check_ohlcv_quality(frame)
    if issue:
        raise ValueError(issue)
    if not np.isfinite(frame[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric)).all().all():
        raise ValueError("Nonfinite OHLCV")
    dates = pd.to_datetime(frame["date"]).dt.normalize()
    values = pd.Series(pd.to_numeric(frame["close"]).to_numpy(), index=dates)
    return values.loc[values.index <= cutoff]


def compare(saved, naver, yahoo, cutoff):
    cutoff = pd.Timestamp(cutoff).normalize()
    if describe_price_basis(saved, naver, cutoff)["pattern"] != "isolated_disagreement":
        return {"status": "not_isolated"}
    a = close_series(saved, cutoff)
    b = close_series(naver, cutoff)
    c = close_series(yahoo, cutoff)
    ab = pd.concat([a.rename("saved"), b.rename("naver")], axis=1, join="inner").tail(20)
    bad = ab.loc[(ab.saved / ab.naver - 1).abs().gt(.01)]
    if len(bad) != 1:
        return {"status": "not_isolated"}
    day = bad.index[0]
    out = {"disputed_session": day.date().isoformat()}
    joined = ab.join(c.rename("yahoo"), how="inner")
    if day not in joined.index:
        return {**out, "status": "third_feed_missing_session"}
    anchors = joined.drop(index=day)
    # Strict one-KRW corroboration on all three feeds, not a fitted scale.
    matches = (anchors.saved.sub(anchors.naver).abs().le(1) &
               anchors.saved.sub(anchors.yahoo).abs().le(1) &
               anchors.naver.sub(anchors.yahoo).abs().le(1))
    out["matching_anchor_sessions"] = int(matches.sum())
    if len(anchors) < 3 or not matches.all():
        return {**out, "status": "anchor_basis_unverified"}
    row = joined.loc[day]
    n = abs(row.yahoo - row.naver) <= 1
    s = abs(row.yahoo - row.saved) <= 1
    status = ("naver_corroborated" if n and not s else
              "stored_corroborated" if s and not n else "unresolved")
    return {**out, "status": status}


def fetch_yahoo(ticker, start, end):
    import yfinance as yf
    raw = yf.download(ticker, start=start, end=end, interval="1d", auto_adjust=False,
                      progress=False, threads=False, timeout=12, multi_level_index=True)
    if raw is None or raw.empty or not isinstance(raw.columns, pd.MultiIndex):
        raise ValueError("Missing labelled third-feed prices")
    if set(raw.columns.get_level_values(-1)) != {ticker}:
        raise ValueError("Unverified ticker")
    return normalize_yahoo_chart(raw, ticker)


def pilot(root, cutoff, symbols=SYMBOLS):
    cutoff = pd.Timestamp(cutoff).normalize()
    if not 1 <= len(symbols) <= 6 or len(set(symbols)) != len(symbols):
        raise ValueError("Pilot must contain 1-6 unique symbols")
    # Listing resolver may cache names; confine that side effect to temporary storage.
    with tempfile.TemporaryDirectory() as tmp:
        listing = load_kr_listing(tmp, online=True)
    records = []
    for symbol in symbols:
        if not re.fullmatch(r"[0-9]{6}", symbol):
            raise ValueError("Invalid Korean symbol")
        market = listing.loc[listing.Code.eq(symbol), "market"]
        suffix = SUFFIX.get(market.iloc[0]) if len(market) == 1 else None
        if suffix is None:
            records.append({"symbol": symbol, "status": "market_unverified"})
            continue
        try:
            saved = pd.read_csv(root / (symbol + ".csv"), parse_dates=["date"])
            last = saved.date.max()
            start = (last - pd.Timedelta(days=21)).date().isoformat()
            end = (cutoff + pd.Timedelta(days=1)).date().isoformat()
            naver = fetch_naver_ohlcv(symbol, start, end)
            yahoo = fetch_yahoo(symbol + suffix, start, end)
            records.append({"symbol": symbol, **compare(saved.tail(20), naver, yahoo, cutoff)})
        except Exception as exc:
            records.append({"symbol": symbol, "status": "unavailable", "error_type": type(exc).__name__})
        time.sleep(1)
    return {"cutoff": cutoff.date().isoformat(), "records": records,
            "counts": dict(Counter(r["status"] for r in records)),
            "price_files_written": 0, "official_settlement_verified": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--cutoff", required=True)
    args = parser.parse_args()
    print("KR third-feed audit:", json.dumps(pilot(args.root, args.cutoff), ensure_ascii=False))


if __name__ == "__main__":
    main()
