"""Read-only, symbol-specific price loading for the public overseas chart."""
from pathlib import Path
import re

import pandas as pd

from .data_integrity_audit import check_ohlcv_quality


def validate_chart_history(raw: pd.DataFrame) -> pd.DataFrame:
    issue, _ = check_ohlcv_quality(raw)
    if issue:
        raise ValueError(f"Invalid chart history: {issue}")
    out = raw.copy()
    out["date"] = pd.to_datetime(out["date"]).dt.tz_localize(None).dt.normalize()
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(out[col])
    return out.reset_index(drop=True)


def normalize_yahoo_chart(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Never substitute a different ticker, even if it is the only response."""
    if raw is None or raw.empty:
        raise ValueError("Empty Yahoo response")
    if isinstance(raw.columns, pd.MultiIndex):
        if symbol not in raw.columns.get_level_values(-1):
            raise ValueError("Requested ticker missing from Yahoo response")
        raw = raw.xs(symbol, axis=1, level=-1)
    if raw.columns.duplicated().any():
        raise ValueError("Duplicate Yahoo OHLCV columns")
    out = raw.reset_index().rename(columns={
        "Date": "date", "Open": "open", "High": "high", "Low": "low",
        "Close": "close", "Volume": "volume",
    })
    return validate_chart_history(out[["date", "open", "high", "low", "close", "volume"]])


def load_overseas_chart(symbol: str, bars: int = 180, root: str | Path = "data/global_history") -> pd.DataFrame:
    """Prefer the audited saved history so recommendations and charts agree.

    Only search-only tickers need a network request. An invalid saved file is
    rejected; it is never silently replaced by a different live price series.
    """
    symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", symbol):
        raise ValueError("Invalid ticker")
    path = Path(root) / f"{symbol}.csv"
    if path.exists():
        return validate_chart_history(pd.read_csv(path)).tail(bars).reset_index(drop=True)
    import yfinance as yf

    try:
        raw = yf.download(symbol, period="1y", interval="1d", auto_adjust=False,
                          progress=False, threads=False, timeout=12)
        return normalize_yahoo_chart(raw, symbol).tail(bars).reset_index(drop=True)
    except Exception:
        # A second official Yahoo response is validated independently.
        import requests

        response = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
            params={"range": "1y", "interval": "1d", "events": "history"},
            headers={"User-Agent": "Mozilla/5.0"}, timeout=12,
        )
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
        if str(result["meta"]["symbol"]).upper() != symbol:
            raise ValueError("Requested ticker missing from Yahoo chart response")
        quotes = result["indicators"]["quote"][0]
        # Daily dates belong to the listing exchange, not the server timezone.
        dates = pd.to_datetime(result["timestamp"], unit="s", utc=True)
        dates = dates.tz_convert(result["meta"]["exchangeTimezoneName"]).tz_localize(None).normalize()
        frame = pd.DataFrame({"date": dates, **{key: quotes[key] for key in
                              ("open", "high", "low", "close", "volume")}})
        return validate_chart_history(frame).tail(bars).reset_index(drop=True)
