"""Wrong-symbol and invalid-price responses must never become public charts."""
import numpy as np
import pandas as pd
import pytest

from src.price_history import load_overseas_chart, normalize_yahoo_chart


def prices():
    return pd.DataFrame({"date": pd.date_range("2026-11-23", periods=3),
                         "open": [100] * 3, "high": [110] * 3, "low": [90] * 3,
                         "close": [105] * 3, "volume": [1000] * 3})


def yahoo(symbol):
    raw = prices().set_index("date").rename(columns=str.title)
    raw.index.name = "Date"
    raw.columns = pd.MultiIndex.from_product([raw.columns, [symbol]])
    return raw


def test_chart_selects_requested_ticker_and_rejects_another_ticker():
    raw = pd.concat([yahoo("AAPL"), yahoo("MSFT") * 2], axis=1)
    pd.testing.assert_frame_equal(normalize_yahoo_chart(raw, "AAPL"), prices())
    with pytest.raises(ValueError, match="ticker missing"):
        normalize_yahoo_chart(yahoo("MSFT"), "AAPL")


def test_saved_chart_works_offline_without_cache_writes(tmp_path, monkeypatch):
    import yfinance as yf
    def forbidden(*args, **kwargs):
        pytest.fail("Cached chart attempted a network request")
    monkeypatch.setattr(yf, "download", forbidden)
    path = tmp_path / "AAPL.csv"
    prices().to_csv(path, index=False)
    before = path.read_bytes()
    pd.testing.assert_frame_equal(load_overseas_chart("aapl", 2, tmp_path), prices().tail(2).reset_index(drop=True))
    assert path.read_bytes() == before


@pytest.mark.parametrize("problem", ["inf", "duplicate", "negative", "ohlc"])
def test_corrupt_saved_chart_is_not_replaced_or_displayed(tmp_path, monkeypatch, problem):
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda *args, **kwargs: pytest.fail("Corrupt cache hidden by live fetch"))
    frame = prices()
    if problem == "inf":
        frame["volume"] = np.inf
    elif problem == "duplicate":
        frame.loc[1, "date"] = frame.loc[0, "date"]
    elif problem == "negative":
        frame.loc[1, "close"] = -1
    else:
        frame.loc[1, "high"] = 50
    frame.to_csv(tmp_path / "AAPL.csv", index=False)
    with pytest.raises(ValueError, match="Invalid chart history"):
        load_overseas_chart("AAPL", root=tmp_path)


def test_yahoo_fallback_checks_symbol_before_using_quotes(tmp_path, monkeypatch):
    import requests
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda *args, **kwargs: yahoo("MSFT"))
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"chart": {"result": [{"meta": {"symbol": "MSFT"}}]}}
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="ticker missing"):
        load_overseas_chart("AAPL", root=tmp_path)
