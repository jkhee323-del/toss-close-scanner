"""KR watchdog must verify newer price dates without mutating saved caches."""
import pandas as pd
import pytest
from src import kr_refresh_watchdog as watchdog


def _bars(dates):
    n = len(dates)
    return pd.DataFrame({
        "date": dates,
        "open": [100.0] * n,
        "high": [103.0] * n,
        "low": [99.0] * n,
        "close": [102.0] * n,
        "volume": [10000] * n,
    })


def _files(tmp_path):
    days = pd.bdate_range("2026-11-10", periods=9)
    cached = _bars(days[:-1])
    for symbol in watchdog.REFERENCE_SYMBOLS:
        cached.to_csv(tmp_path / f"{symbol}.csv", index=False)
    return cached, _bars(days), days


def test_watchdog_detects_new_completed_session_without_writes(tmp_path, monkeypatch):
    cached, live, days = _files(tmp_path)
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv", lambda *args: live.copy())
    original = (tmp_path / "005930.csv").read_bytes()
    out = watchdog.probe(tmp_path, cutoff=days[-1])
    assert out["needs_refresh"]
    assert all(row["missing"] and row["overlap"] == 8 for row in out["reference_symbols"])
    assert (tmp_path / "005930.csv").read_bytes() == original


def test_watchdog_no_refresh_when_prices_already_current(tmp_path, monkeypatch):
    cached, _, days = _files(tmp_path)
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv", lambda *args: cached.copy())
    out = watchdog.probe(tmp_path, cutoff=days[-1])
    assert not out["needs_refresh"]


def test_watchdog_rejects_different_adjusted_price_basis(tmp_path, monkeypatch):
    cached, live, days = _files(tmp_path)
    live[["open", "high", "low", "close"]] *= 2
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv", lambda *args: live.copy())
    with pytest.raises(ValueError, match="adjustment bases disagree"):
        watchdog.probe(tmp_path, cutoff=days[-1])


def test_watchdog_never_treats_future_session_as_completed(tmp_path, monkeypatch):
    cached, live, days = _files(tmp_path)
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv", lambda *args: live.copy())
    out = watchdog.probe(tmp_path, cutoff=days[-2])
    assert not out["needs_refresh"]
    assert out["provider_latest"] == days[-2].date().isoformat()


def test_watchdog_retries_partial_universe_even_when_reference_current(tmp_path, monkeypatch):
    cached, live, days = _files(tmp_path)
    for symbol in watchdog.REFERENCE_SYMBOLS:
        live.to_csv(tmp_path / f"{symbol}.csv", index=False)
    stale = tmp_path / "000155.csv"
    cached.to_csv(stale, index=False)
    before = stale.read_bytes()
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv", lambda *args: live.copy())
    out = watchdog.probe(tmp_path, cutoff=days[-1])
    assert out["reference_agreement"]
    assert not out["reference_needs_refresh"]
    assert out["partial_refresh_needed"] and out["needs_refresh"]
    assert out["session_coverage"]["counts"] == {"current": 2, "stale": 1, "future": 0, "invalid": 0}
    assert out["session_coverage"]["symbols"]["stale"] == ["000155"]
    assert not out["session_coverage"]["complete"]
    assert stale.read_bytes() == before


def test_disagreeing_references_do_not_infer_universe_session(tmp_path, monkeypatch):
    cached, live, days = _files(tmp_path)
    cached.to_csv(tmp_path / "000155.csv", index=False)
    monkeypatch.setattr(watchdog, "fetch_naver_ohlcv",
                        lambda symbol, *args: live.copy() if symbol == "005930" else cached.copy())
    out = watchdog.probe(tmp_path, cutoff=days[-1])
    assert not out["reference_agreement"]
    assert out["session_coverage"] is None
    assert not out["partial_refresh_needed"]


def test_coverage_reports_future_invalid_and_stale_without_editing(tmp_path):
    cached, live, days = _files(tmp_path)
    live.to_csv(tmp_path / "current.csv", index=False)
    _bars(days.append(pd.DatetimeIndex([days[-1] + pd.offsets.BDay(1)]))).to_csv(tmp_path / "future.csv", index=False)
    (tmp_path / "invalid.csv").write_text("date\ninvalid\n", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.csv")}
    out = watchdog.audit_session_coverage(tmp_path, days[-1])
    assert out["counts"] == {"current": 1, "stale": 2, "future": 1, "invalid": 1}
    assert not out["complete"]
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob("*.csv")}
