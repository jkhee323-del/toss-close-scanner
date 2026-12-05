import pandas as pd
from src.kr_refresh_diagnostic import classify, describe_price_basis


def bars(days):
    return pd.DataFrame({"date": days, "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10})


def test_verified_append_is_read_only(tmp_path):
    dates = pd.bdate_range("2026-11-20", periods=10)
    path = tmp_path / "005930.csv"
    bars(dates[:-1]).to_csv(path, index=False)
    before = path.read_bytes()
    result = classify(path, dates[-1], fetch=lambda *args: bars(dates))
    assert result["status"] == "append_candidate"
    assert result["candidate_rows"] == 1
    assert path.read_bytes() == before


def test_basis_mismatch_rejected(tmp_path):
    dates = pd.bdate_range("2026-11-20", periods=10)
    path = tmp_path / "005930.csv"
    bars(dates[:-1]).to_csv(path, index=False)
    replacement = bars(dates)
    replacement[["open", "high", "low", "close"]] *= 2
    before = path.read_bytes()
    result = classify(path, dates[-1], fetch=lambda *args: replacement)
    assert result["status"] == "price_basis_mismatch"
    assert result["basis_diagnostic"]["pattern"] == "consistent_scale_difference"
    assert result["basis_diagnostic"]["median_saved_to_provider_ratio"] == 0.5
    assert path.read_bytes() == before


def test_no_new_session_is_not_success(tmp_path):
    dates = pd.bdate_range("2026-11-20", periods=10)
    path = tmp_path / "005930.csv"
    bars(dates[:-1]).to_csv(path, index=False)
    assert classify(path, dates[-1], fetch=lambda *args: bars(dates[:-1]))["status"] == "no_new_verified_session"


def test_unsupported_code_never_calls_provider(tmp_path):
    dates = pd.bdate_range("2026-11-20", periods=10)
    path = tmp_path / "00088K.csv"
    bars(dates[:-1]).to_csv(path, index=False)
    def unexpected(*args):
        raise AssertionError("should not fetch")
    assert classify(path, dates[-1], fetch=unexpected)["status"] == "unsupported_naver_symbol"


def test_partial_candidate_not_counted_as_current(tmp_path):
    dates = pd.bdate_range("2026-11-20", periods=10)
    path = tmp_path / "005930.csv"
    bars(dates[:-2]).to_csv(path, index=False)
    assert classify(path, dates[-1], fetch=lambda *args: bars(dates[:-1]))["status"] == "partial_candidate"


def test_overlap_patterns_distinguish_isolated_and_mixed():
    dates = pd.bdate_range("2026-11-20", periods=10)
    saved = bars(dates[:-1])
    incoming = bars(dates)
    incoming.loc[2, "close"] = 150
    out = describe_price_basis(saved, incoming, dates[-1])
    assert out["pattern"] == "isolated_disagreement"
    assert out["mismatched_sessions"] == 1
    assert out["worst_session"] == dates[2].date().isoformat()
    incoming.loc[3, "close"] = 80
    assert describe_price_basis(saved, incoming, dates[-1])["pattern"] == "mixed_disagreement"


def test_overlap_ignores_future_and_invalid_values():
    dates = pd.bdate_range("2026-11-20", periods=10)
    saved = bars(dates)
    incoming = bars(dates)
    incoming.loc[0, "close"] = float("inf")
    incoming.loc[1, "close"] = 0
    incoming.loc[9, "close"] = 300
    out = describe_price_basis(saved, incoming, dates[8])
    assert out["pattern"] == "within_tolerance"
    assert out["overlap"] == 7
    assert describe_price_basis(saved.iloc[:3], incoming, dates[8])["pattern"] == "insufficient_overlap"
