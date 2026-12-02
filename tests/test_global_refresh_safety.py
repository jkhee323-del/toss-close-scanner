"""Global refresh validation must reject corrupt feeds without touching saved caches."""
import pandas as pd
import pytest

from src import auto_update as updater


def valid_frame():
    dates = pd.date_range(end=pd.Timestamp.now().normalize(), periods=100, freq="B")
    return pd.DataFrame({
        "date": dates,
        "open": [100.0] * 100,
        "high": [102.0] * 100,
        "low": [99.0] * 100,
        "close": [101.0] * 100,
        "volume": [1000] * 100,
    })


def test_global_valid_history():
    out = updater._validate_global_history(valid_frame(), "TEST")
    assert len(out) == 100
    assert out["date"].is_monotonic_increasing


@pytest.mark.parametrize("damage", ["duplicate", "negative", "bad_ohlc", "stale", "short", "future", "inf"])
def test_global_invalid_history(damage):
    df = valid_frame()
    if damage == "duplicate":
        df.loc[1, "date"] = df.loc[0, "date"]
    elif damage == "negative":
        df.loc[0, "volume"] = -1
    elif damage == "bad_ohlc":
        df.loc[0, "high"] = 90.0
    elif damage == "stale":
        df["date"] = df["date"] - pd.Timedelta(days=30)
    elif damage == "short":
        df = df.tail(10)
    elif damage == "future":
        df.loc[99, "date"] = pd.Timestamp.now() + pd.Timedelta(days=10)
    elif damage == "inf":
        df["volume"] = float("inf")
    with pytest.raises(ValueError):
        updater._validate_global_history(df, "TEST")


def test_global_partial_outage_preserves_candidate_cache(tmp_path, monkeypatch):
    history = tmp_path / "history"
    history.mkdir()
    existing = history / "AAA.csv"
    existing.write_text("original-history", encoding="utf-8")
    cache = tmp_path / "candidates.csv"
    cache.write_text("original-cache", encoding="utf-8")
    monkeypatch.setattr(updater, "GLOBAL_HISTORY", history)
    monkeypatch.setattr(updater, "GLOBAL_CACHE", cache)
    monkeypatch.setattr(updater, "GLOBAL_SCAN_UNIVERSE", [
        ("AAA", "AAA", "US"), ("BBB", "BBB", "US"),
        ("CCC", "CCC", "US"), ("DDD", "DDD", "US"),
    ])
    monkeypatch.setattr(updater, "_fetch_global", lambda ticker: valid_frame() if ticker == "AAA" else (_ for _ in ()).throw(ValueError("provider unavailable")))
    with pytest.raises(RuntimeError, match="Global feed incomplete"):
        updater.update_global()
    assert cache.read_text(encoding="utf-8") == "original-cache"
    assert existing.read_text(encoding="utf-8") == "original-history"


def test_global_download_preserves_tokyo_exchange_session_date(monkeypatch):
    import sys
    from types import SimpleNamespace

    session = pd.Timestamp("2026-11-13", tz="Asia/Tokyo")
    raw = pd.DataFrame({
        "Open": [100.0], "High": [105.0], "Low": [99.0],
        "Close": [101.0], "Volume": [1000],
    }, index=pd.DatetimeIndex([session], name="Date"))
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=lambda *args, **kwargs: raw))
    result = updater._fetch_global("7203.T")
    assert result["date"].iloc[0] == pd.Timestamp("2026-11-13")


def test_daytime_refresh_excludes_unfinished_us_bar():
    frame = valid_frame()
    last = frame["date"].max()
    # New York noon on the last observed weekday, long before the cutoff.
    now = last.tz_localize("America/New_York") + pd.Timedelta(hours=12)
    out = updater.completed_global_history(frame, "TEST", "미국", now=now)
    assert out["date"].max() == last - pd.offsets.BDay(1)
    closed = updater.completed_global_history(frame, "TEST", "미국", now=now + pd.Timedelta(hours=7))
    assert closed["date"].max() == last


def test_global_fetch_serializes_shared_provider_cache(tmp_path, monkeypatch):
    import threading
    calls = []
    monkeypatch.setattr(updater, "GLOBAL_HISTORY", tmp_path / "history")
    monkeypatch.setattr(updater, "GLOBAL_CACHE", tmp_path / "candidates.csv")
    monkeypatch.setattr(updater, "GLOBAL_SCAN_UNIVERSE", [("NVDA", "NVDA", "US"), ("AMZN", "AMZN", "US")])

    def fetch(ticker):
        assert threading.current_thread() is threading.main_thread()
        calls.append(ticker)
        return valid_frame()

    monkeypatch.setattr(updater, "_fetch_global", fetch)
    monkeypatch.setattr(updater, "completed_global_history", lambda frame, *args: frame)
    monkeypatch.setattr(updater, "_global_rows", lambda ticker, name, country, frame: [
        {"symbol": ticker, "day_offset": day, "candidate_score": 50, "trading_value": 100}
        for day in range(4)
    ])
    updater.update_global()
    assert calls == ["NVDA", "AMZN"]
    assert (tmp_path / "history" / "NVDA.csv").is_file()
    assert (tmp_path / "history" / "AMZN.csv").is_file()
