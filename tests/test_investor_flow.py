"""KR investor flow is date-bounded and missing data is not silently zeroed."""
import pandas as pd
import pytest
from src.investor_flow import latest_published_flow_date, summarize_investor_flows


@pytest.mark.parametrize("bad", [pd.NaT, pd.Timestamp("2026-11-12"), pd.Timestamp("2026-11-30 12:00")])
def test_invalid_calendar_cannot_disappear_when_cutoff_is_applied(tmp_path, monkeypatch, bad):
    from src import investor_flow_refresh

    dates = pd.bdate_range("2026-10-15", periods=21)
    calendar = dates.append(pd.DatetimeIndex([bad]))
    raw = pd.DataFrame({"기관합계": -1, "외국인합계": 2}, index=dates)
    assert summarize_investor_flows(raw, dates[-1], expected_sessions=calendar) is None
    monkeypatch.setattr(investor_flow_refresh, "latest_published_flow_date", lambda: dates[-1])
    monkeypatch.setattr(investor_flow_refresh, "fetch_investor_flows", lambda *a, **kw: pytest.fail("invalid calendar reached provider"))
    snapshot = tmp_path / "flows.json"
    snapshot.write_text("previous snapshot")
    with pytest.raises(ValueError, match="calendar"):
        investor_flow_refresh.refresh(["005930"], calendar, snapshot)
    assert snapshot.read_text() == "previous snapshot"


def test_published_flow_cutoff():
    assert latest_published_flow_date(pd.Timestamp("2026-11-16 17:59", tz="Asia/Seoul")) == pd.Timestamp("2026-11-15")
    assert latest_published_flow_date(pd.Timestamp("2026-11-16 18:00", tz="Asia/Seoul")) == pd.Timestamp("2026-11-16")


def test_flow_excludes_future_observations():
    df = pd.DataFrame({
        "기관합계": [100, 100, 100, 100, 100, 999999],
        "외국인합계": [200, 200, 200, 200, 200, 999999],
    }, index=pd.bdate_range("2026-11-06", periods=6))
    cutoff = df.index[-2]
    out = summarize_investor_flows(df, cutoff)
    assert out["sessions"] == 5
    assert out["institution_net_krw"] == 500
    assert out["foreign_net_krw"] == 1000
    assert out["as_of"] == cutoff.strftime("%Y-%m-%d")


def test_flow_missing_data_is_unavailable():
    assert summarize_investor_flows(pd.DataFrame(), pd.Timestamp("2026-11-16")) is None
    partial = pd.DataFrame({"기관합계": [1] * 8}, index=pd.bdate_range("2026-11-01", periods=8))
    assert summarize_investor_flows(partial, pd.Timestamp("2026-11-16")) is None


def test_live_flow_fails_explicitly_without_secrets(monkeypatch):
    import pytest
    from src.investor_flow import fetch_investor_flows
    monkeypatch.delenv("KRX_ID", raising=False)
    monkeypatch.delenv("KRX_PW", raising=False)
    with pytest.raises(RuntimeError, match="KRX_ID and KRX_PW"):
        fetch_investor_flows("005930", "2026-11-13")


def test_duplicate_sessions_are_not_double_counted():
    dates = list(pd.bdate_range("2026-11-02", periods=5))
    df = pd.DataFrame({"기관합계": [100]*6, "외국인합계": [200]*6}, index=dates+[dates[-1]])
    assert summarize_investor_flows(df, dates[-1]) is None


def test_nonfinite_flows_are_not_counted():
    dates = pd.bdate_range("2026-11-02", periods=6)
    df = pd.DataFrame({"기관합계": [100]*5+[float("inf")], "외국인합계": [200]*6}, index=dates)
    out = summarize_investor_flows(df, dates[-1])
    assert out["sessions"] == 5
    assert out["institution_net_krw"] == 500
    assert out["foreign_net_krw"] == 1000


def test_flow_requires_every_expected_session():
    dates = pd.bdate_range("2026-10-15", periods=22)
    raw = pd.DataFrame({"기관합계": -1, "외국인합계": 2}, index=dates)
    result = summarize_investor_flows(raw, dates[-1], expected_sessions=dates)
    assert result["institution_net_krw"] == -20
    # Older valid rows cannot stand in for a missing recent trading session.
    assert summarize_investor_flows(raw.drop(dates[-3]), dates[-1], expected_sessions=dates) is None
    invalid_duplicate = raw.loc[[dates[-1]]].assign(기관합계=float("inf"))
    assert summarize_investor_flows(pd.concat([raw, invalid_duplicate]), dates[-1]) is None


def test_refresh_keeps_previous_snapshot_if_any_symbol_is_incomplete(tmp_path, monkeypatch):
    import json
    import pytest

    from src import investor_flow_refresh

    dates = pd.bdate_range("2026-10-15", periods=20)
    as_of = dates[-1].date().isoformat()
    monkeypatch.setattr(investor_flow_refresh, "latest_published_flow_date", lambda: dates[-1])
    valid = {"as_of": as_of, "sessions": 20, "foreign_net_krw": 7, "institution_net_krw": -7}
    monkeypatch.setattr(investor_flow_refresh, "fetch_investor_flows", lambda *args, **kwargs: valid)
    snapshot = tmp_path / "flows.json"
    result = investor_flow_refresh.refresh(["005930"], dates, snapshot)
    assert json.loads(snapshot.read_text()) == result
    monkeypatch.setattr(investor_flow_refresh, "fetch_investor_flows",
                        lambda ticker, *args, **kwargs: valid if ticker == "005930" else None)
    with pytest.raises(RuntimeError, match="000660"):
        investor_flow_refresh.refresh(["005930", "000660"], dates, snapshot)
    assert json.loads(snapshot.read_text()) == result


def test_snapshot_is_bound_to_symbol_and_exact_session(tmp_path):
    import json

    from src.investor_flow_refresh import load_snapshot

    date = "2026-11-24"
    record = {"as_of": date, "sessions": 20, "foreign_net_krw": 5, "institution_net_krw": -5}
    path = tmp_path / "flows.json"
    snapshot = {"source": "KRX", "as_of": date, "symbols": {"005930": record}}
    path.write_text(json.dumps(snapshot))
    assert load_snapshot(path, "005930", date) == record
    assert load_snapshot(path, "000660", date) is None
    assert load_snapshot(path, "005930", "2026-11-23") is None
    assert load_snapshot(path, "005930", "2026-11-25") is None


def test_krw_amounts_are_not_silently_truncated():
    dates = pd.bdate_range("2026-11-02", periods=5)
    raw = pd.DataFrame({"기관합계": [1., 1., 1.5, 1., 1.], "외국인합계": 2}, index=dates)
    assert summarize_investor_flows(raw, dates[-1]) is None


def test_large_krw_totals_do_not_overflow_int64():
    dates = pd.bdate_range("2026-11-02", periods=5)
    raw = pd.DataFrame({"기관합계": 2**62, "외국인합계": -(2**62)}, index=dates)
    result = summarize_investor_flows(raw, dates[-1])
    assert result["institution_net_krw"] == 5 * (2**62)
    assert result["foreign_net_krw"] == -5 * (2**62)
