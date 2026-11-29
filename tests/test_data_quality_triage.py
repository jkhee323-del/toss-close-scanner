"""Korean data repair inventory never modifies source candles."""
import pandas as pd
import pytest
from src.data_quality_triage import diagnose_file, run


def _frame():
    return pd.DataFrame({"date": pd.bdate_range("2026-11-02", periods=6),
                         "open": 100., "high": 101., "low": 99., "close": 100., "volume": 1000.})


@pytest.mark.parametrize("field", ["open", "high", "low", "close", "volume"])
def test_nonfinite_values_have_actionable_bad_dates(tmp_path, field):
    raw = _frame()
    raw.loc[2, field] = float("inf")
    path = tmp_path / "005930.csv"
    raw.to_csv(path, index=False)
    result = diagnose_file(path)
    assert result["bad_row_count"] == result["other_bad_rows"] == 1
    assert result["first_bad_date"] == "2026-11-04"
    assert "nonfinite" in result["issue_types"]


def test_zero_trade_pattern_does_not_reclassify_invalid_bar_as_trade(tmp_path):
    raw = _frame()
    raw.loc[2, ["open", "high", "low", "volume"]] = 0
    raw.loc[3, ["open", "high", "low"]] = 0  # Nonzero volume needs separate review.
    path = tmp_path / "005930.csv"
    raw.to_csv(path, index=False)
    before = path.read_bytes()
    result = diagnose_file(path)
    assert result["bad_row_count"] == 2
    assert result["zero_trade_pattern_rows"] == result["other_bad_rows"] == 1
    assert result["problem"] == "invalid OHLCV numbers"
    assert path.read_bytes() == before


def test_duplicate_sessions_have_nonzero_bad_row_count(tmp_path):
    raw = _frame()
    raw.loc[3, "date"] = raw.loc[2, "date"]
    path = tmp_path / "005930.csv"
    raw.to_csv(path, index=False)
    assert diagnose_file(path)["bad_row_count"] == 2


def test_mixed_columns_are_not_reported_as_zero_bad_rows(tmp_path):
    raw = _frame().assign(**{"close.1": 200})
    path = tmp_path / "005930.csv"
    raw.to_csv(path, index=False)
    report = diagnose_file(path)
    assert report["bad_row_count"] == len(raw)
    assert not report["safe_short_90_sessions"]


def test_legacy_zero_price_is_identified_and_recently_usable(tmp_path):
    days = pd.bdate_range("2024-01-01", periods=340)
    df = pd.DataFrame({
        "date": days, "open": [100.0] * 340,
        "high": [101.0] * 340, "low": [99.0] * 340,
        "close": [100.0] * 340, "volume": [5000] * 340,
    })
    df.loc[40, ["open", "high", "low", "close"]] = 0.0
    path = tmp_path / "001470.csv"
    df.to_csv(path, index=False)
    original = path.read_bytes()
    report = diagnose_file(path)
    assert report["bad_row_count"] == 1
    assert report["first_bad_date"] == days[40].date().isoformat()
    assert "nonpositive OHLC" in report["issue_types"]
    assert report["safe_short_90_sessions"]
    assert report["safe_long_241_sessions"]
    assert path.read_bytes() == original


def test_recent_source_failure_must_remain_quarantined(tmp_path):
    days = pd.bdate_range("2024-01-01", periods=340)
    df = pd.DataFrame({
        "date": days, "open": [100.0] * 340,
        "high": [101.0] * 340, "low": [99.0] * 340,
        "close": [100.0] * 340, "volume": [5000] * 340,
    })
    df.loc[339, "open"] = 0
    df.to_csv(tmp_path / "000650.csv", index=False)
    summary = run(tmp_path)
    assert summary["file"].tolist() == ["000650.csv"]
    assert not bool(summary.loc[0, "safe_short_90_sessions"])
    assert not bool(summary.loc[0, "safe_long_241_sessions"])
