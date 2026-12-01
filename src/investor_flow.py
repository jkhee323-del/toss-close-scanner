"""Optional KRX foreign/institutional net-purchase statistics.

The official daily investor breakdown is generally finalized after 18:00 KST.
These are real net-purchase amounts (KRW), NOT estimated CVD.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd


def validate_reference_sessions(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Validate the entire daily calendar before excluding unpublished dates."""
    if (
        not isinstance(sessions, pd.DatetimeIndex) or sessions.empty
        or sessions.tz is not None or sessions.hasnans or sessions.has_duplicates
        or not sessions.equals(sessions.normalize())
    ):
        raise ValueError("Invalid KRX reference calendar")
    return sessions.sort_values()


def latest_published_flow_date(now: pd.Timestamp | None = None) -> pd.Timestamp:
    local_now = pd.Timestamp.now(tz="Asia/Seoul") if now is None else pd.Timestamp(now)
    local_now = local_now.tz_localize("Asia/Seoul") if local_now.tzinfo is None else local_now.tz_convert("Asia/Seoul")
    cutoff = local_now.normalize().tz_localize(None)
    if local_now.hour < 18:
        cutoff -= pd.Timedelta(days=1)
    return cutoff


def summarize_investor_flows(
    raw: pd.DataFrame,
    end_date: pd.Timestamp,
    lookback: int = 20,
    *,
    expected_sessions: pd.DatetimeIndex | None = None,
) -> dict | None:
    if raw is None or raw.empty or lookback <= 0:
        return None
    if not {"기관합계", "외국인합계"}.issubset(raw.columns):
        return None
    frame = raw[["기관합계", "외국인합계"]].copy()
    frame.index = pd.to_datetime(frame.index, errors="coerce")
    frame = frame[~frame.index.isna()]
    for column in ["기관합계", "외국인합계"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.loc[frame.index.normalize() <= pd.Timestamp(end_date).normalize()]
    frame.index = frame.index.normalize()
    # Check duplicates before dropping invalid amounts.
    if frame.index.duplicated().any():
        return None
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna().sort_index()
    if expected_sessions is not None:
        try:
            expected_sessions = validate_reference_sessions(expected_sessions)
        except ValueError:
            return None
        cutoff = pd.Timestamp(end_date).normalize()
        required = expected_sessions[expected_sessions <= cutoff].sort_values()[-lookback:]
        if len(required) != lookback or required.has_duplicates or not required.isin(frame.index).all():
            return None
        frame = frame.loc[frame.index >= required[0]]
        if not frame.index.equals(required):
            return None
    else:
        frame = frame.tail(lookback)
    if len(frame) < 5 or (frame % 1 != 0).any().any():
        return None
    return {
        "as_of": frame.index[-1].strftime("%Y-%m-%d"),
        "sessions": len(frame),
        "foreign_net_krw": sum(int(value) for value in frame["외국인합계"]),
        "institution_net_krw": sum(int(value) for value in frame["기관합계"]),
    }


def fetch_investor_flows(
    ticker: str,
    scan_date: str,
    lookback: int = 20,
    *,
    expected_sessions: pd.DatetimeIndex | None = None,
) -> dict | None:
    """Fetch a bounded range and never use data after the scan's reference date."""
    # pykrx KRX investor endpoints require credentials on the current provider.
    # Never attempt anonymous login or report a missing response as zero flow.
    if not (os.getenv("KRX_ID") and os.getenv("KRX_PW")):
        raise RuntimeError("KRX investor flows require KRX_ID and KRX_PW environment secrets")
    from pykrx import stock

    if len(ticker) != 6 or not ticker.isdigit():
        raise ValueError("KRX ticker must be six digits")
    end = min(pd.Timestamp(scan_date).normalize(), latest_published_flow_date())
    start = end - pd.Timedelta(days=max(45, 3 * lookback))
    raw = stock.get_market_trading_value_by_date(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), ticker)
    return summarize_investor_flows(raw, end, lookback=lookback, expected_sessions=expected_sessions)
