import pandas as pd
import pytest
from src.us_history_expansion_pilot import evaluate, select_missing


def bars(symbol="AAPL", n=250):
    dates = pd.bdate_range("2025-01-01", periods=n, name="Date")
    df = pd.DataFrame({"Open": 100., "High": 103., "Low": 99., "Close": 102., "Volume": 10000}, index=dates)
    df.columns = pd.MultiIndex.from_tuples([(col, symbol) for col in df.columns])
    return df


def test_missing_selection_excludes_existing_and_unsafe(tmp_path):
    (tmp_path / "global_history").mkdir()
    (tmp_path / "global_history" / "AAPL.csv").touch()
    pd.DataFrame({"ticker": ["AAPL", "MSFT", "ABC", "../X", "7203.T"], "country": ["미국"] * 4 + ["일본"]}).to_csv(tmp_path / "us_universe.csv", index=False)
    assert select_missing(tmp_path) == (3, 2, ["ABC", "MSFT"])


def test_identity_and_current_session():
    raw = bars()
    assert evaluate("AAPL", raw, raw.index[-1]) == ("technical_candidate", 250)
    assert evaluate("AAPL", raw, raw.index[-1] + pd.offsets.BDay(1))[0] == "older_session"
    with pytest.raises(ValueError, match="identity"):
        evaluate("MSFT", raw, raw.index[-1])


def test_short_history_and_incomplete_bar_excluded():
    raw = bars(n=240)
    assert evaluate("AAPL", raw, raw.index[-1])[0] == "insufficient_history"
    raw = bars()
    assert evaluate("AAPL", raw, raw.index[-2]) == ("technical_candidate", 249)
