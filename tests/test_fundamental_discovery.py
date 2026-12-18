from datetime import date
from unittest.mock import Mock

import pytest

from src import fundamental_discovery as f


def fact(start, end, filed, val, accn="a", form="10-K"):
    return dict(start=start, end=end, filed=filed, val=val, accn=accn, form=form)


def data(revenue, operating=None):
    return {"cik": 1045810, "facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": revenue}},
        "OperatingIncomeLoss": {"units": {"USD": operating or []}},
    }}}


def test_annual_growth_ignores_future_restatement_and_quarter():
    current = fact("2024-01-01", "2024-12-31", "2025-02-20", 120)
    previous = fact("2023-01-01", "2023-12-31", "2025-02-20", 100)
    future = dict(current, filed="2026-02-20", val=999)
    quarter = fact("2025-01-01", "2025-03-31", "2025-05-20", 1000, form="10-Q")
    result = f.parse_companyfacts(data([previous, current, future, quarter]), "NVDA", date(2025, 12, 1))
    assert result["metrics"]["revenue"]["growth_pct"] == pytest.approx(20)
    assert result["metrics"]["revenue"]["current"]["value"] == 120
    assert result["metrics"]["net_income"] is None
    assert result["operating_margin_pct"] is None


def test_margin_requires_same_period_and_filing():
    a = fact("2024-01-01", "2024-12-31", "2025-02-20", 120)
    b = fact("2023-01-01", "2023-12-31", "2025-02-20", 100)
    result = f.parse_companyfacts(data([a,b], [dict(a,val=30),dict(b,val=20)]), "NVDA", date(2025, 12, 1))
    assert result["operating_margin_pct"] == 25
    result = f.parse_companyfacts(data([a,b], [dict(a,val=30,accn="b"),dict(b,val=20)]), "NVDA", date(2025, 12, 1))
    assert result["operating_margin_pct"] is None


def test_negative_previous_no_growth_percentage():
    a = fact("2024-01-01", "2024-12-31", "2025-02-20", 10)
    b = fact("2023-01-01", "2023-12-31", "2025-02-20", -5)
    result = f.parse_companyfacts(data([a,b]), "NVDA", date(2025, 12, 1))
    assert result["metrics"]["revenue"]["growth_pct"] is None


def test_nonconsecutive_periods_not_compared():
    a = fact("2024-01-01", "2024-12-31", "2025-02-20", 120)
    b = fact("2022-01-01", "2022-12-31", "2023-02-20", 100)
    result = f.parse_companyfacts(data([a,b]), "NVDA", date(2025, 12, 1))
    assert result["metrics"]["revenue"] is None


def test_wrong_issuer_rejected():
    with pytest.raises(ValueError):
        f.parse_companyfacts(data([]), "TSLA", date(2025, 12, 1))


def test_missing_contact_no_request(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    get = Mock()
    monkeypatch.setattr(f.requests, "get", get)
    assert all(v["status"] == "not_configured" for v in f.fetch_fundamentals("US", date(2025, 12, 1)).values())
    assert not get.called


def test_429_stops_remaining_requests(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    get = Mock(return_value=Mock(status_code=429))
    monkeypatch.setattr(f.requests, "get", get)
    assert all(v["status"] == "blocked" for v in f.fetch_fundamentals("US", date(2025, 12, 1)).values())
    assert get.call_count == 1
