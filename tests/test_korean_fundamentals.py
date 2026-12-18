from datetime import date
from unittest.mock import Mock

import pytest

from src import korean_fundamentals as k

CUTOFF = date(2026, 12, 1)


def line(tag="ifrs-full_Revenue", current="120,000", previous="100,000", **extra):
    row = {"corp_code": "00126380", "bsns_year": "2025", "reprt_code": "11011",
           "rcept_no": "20260316000001", "sj_div": "IS", "account_id": tag,
           "currency": "KRW", "account_detail": "-", "thstrm_nm": "제 57 기",
           "frmtrm_nm": "제 56 기", "thstrm_amount": current, "frmtrm_amount": previous}
    row.update(extra)
    return row


def parse(*rows, cutoff=CUTOFF):
    return k.parse_annual({"status": "000", "list": list(rows)}, "005930", 2025, cutoff)


def test_consolidated_annual_growth_margin_and_provenance():
    result = parse(line(), line("dart_OperatingIncomeLoss", "30,000", "20,000"))
    assert result["currency"] == "KRW"
    assert result["metrics"]["revenue"]["growth_pct"] == pytest.approx(20)
    assert result["metrics"]["operating_income"]["growth_pct"] == pytest.approx(50)
    assert result["operating_margin_pct"] == 25
    assert result["metrics"]["revenue"]["current"]["filed"] == "2026-03-16"
    assert result["historical_reconstruction"] is False
    assert result["source"].endswith("20260316000001")


@pytest.mark.parametrize("change", [
    {"corp_code": "00164779"}, {"reprt_code": "11014"}, {"bsns_year": "2024"},
    {"rcept_no": "20261202000001"},
])
def test_wrong_company_period_or_future_filing_rejected(change):
    with pytest.raises(ValueError):
        parse(line(**change))


def test_ambiguous_account_not_summed():
    result = parse(line(), line(current="130,000"))
    assert result["metrics"]["revenue"] is None


@pytest.mark.parametrize("change", [
    {"currency": "USD"}, {"thstrm_amount": "-"}, {"frmtrm_nm": "제 55 기"},
    {"account_detail": "segment"}, {"thstrm_amount": "12,34"},
])
def test_noncomparable_values_excluded(change):
    assert parse(line(**change))["metrics"]["revenue"] is None


def test_negative_base_not_reported_as_percentage():
    result = parse(line("dart_OperatingIncomeLoss", "10", "-5"))
    assert result["metrics"]["operating_income"]["growth_pct"] is None


def test_missing_key_no_network(monkeypatch):
    monkeypatch.delenv("OPENDART_API_KEY", raising=False)
    get = Mock()
    monkeypatch.setattr(k.requests, "get", get)
    assert all(x["status"] == "not_configured" for x in k.fetch_korean_fundamentals(CUTOFF).values())
    get.assert_not_called()


def test_api_quota_blocks_later_requests(monkeypatch):
    monkeypatch.setenv("OPENDART_API_KEY", "test-only")
    monkeypatch.setattr(k, "_BLOCKED_UNTIL", 0.0)
    response = Mock(status_code=200)
    response.json.return_value = {"status": "020"}
    get = Mock(return_value=response)
    monkeypatch.setattr(k.requests, "get", get)
    assert all(x["status"] == "blocked" for x in k.fetch_korean_fundamentals(CUTOFF).values())
    assert get.call_count == 1
    assert get.call_args.kwargs["params"]["fs_div"] == "CFS"
    assert get.call_args.kwargs["allow_redirects"] is False
