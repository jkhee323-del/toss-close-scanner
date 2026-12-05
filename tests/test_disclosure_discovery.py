from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
import requests

from src import news_discovery as news
from src import disclosure_discovery as filings

NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clear_filing_cooldown(monkeypatch):
    monkeypatch.setattr(filings, "_BLOCKED_UNTIL", {})


def test_gdelt_429_stops_remaining_requests(monkeypatch):
    monkeypatch.setattr(news, "_GDELT_NEXT", 0.0)
    monkeypatch.setattr(news, "_GDELT_BLOCKED", 0.0)
    response = Mock(status_code=429, headers={"Retry-After": "3600"})
    response.raise_for_status.side_effect = requests.HTTPError("429")
    get = Mock(return_value=response)
    monkeypatch.setattr(news.requests, "get", get)
    result = news.fetch_market("KR")
    assert get.call_count == 1
    assert all(x["status"] == "unavailable" for x in result.values())
    assert result["005930"]["reason"] == "rate_limited"
    assert result["000660"]["reason"] == "cooldown"
    news.fetch_market("US")
    assert get.call_count == 1
    assert news._GDELT_BLOCKED > news.time.monotonic() + 3500


def test_dart_rss_company_time_and_link():
    item = "<item><title>(유가)삼성전자 - 공급계약</title><link>https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261201000001</link><pubDate>Tue, 01 Dec 2026 08:00:00 GMT</pubDate></item>"
    other = item.replace("삼성전자", "다른회사")
    future = item.replace("08:00", "10:00").replace("000001", "000002")
    bad = item.replace("dart.fss.or.kr", "example.com").replace("000001", "000003")
    xml = ("<rss><channel>" + item + item + other + future + bad + "</channel></rss>").encode()
    rows = filings.parse_dart(xml, "005930", NOW, 3)
    assert len(rows) == 1
    assert rows[0]["source"] == "DART"
    assert rows[0]["kind"] == "공시"
    assert "signal" not in rows[0]


def test_invalid_rss_is_not_empty():
    with pytest.raises(ValueError):
        filings.parse_dart(b"<!DOCTYPE rss><rss/>", "005930", NOW, 3)


def test_sec_company_and_acceptance_time():
    payload = {"cik": "1045810", "filings": {"recent": {
        "form": ["8-K", "10-Q", "4"],
        "accessionNumber": ["0001045810-26-000001", "0001045810-26-000002", "0001045810-26-000003"],
        "acceptanceDateTime": ["2026-12-01T08:00:00Z", "2026-12-01T10:00:00Z", "2026-12-01T08:00:00Z"],
        "primaryDocument": ["a.htm", "b.htm", "c.xml"],
    }}}
    rows = filings.parse_sec(payload, "NVDA", NOW, 3)
    assert len(rows) == 1
    assert rows[0]["url"].startswith("https://www.sec.gov/Archives/edgar/data/1045810/")
    with pytest.raises(ValueError):
        filings.parse_sec(payload, "TSLA", NOW, 3)


def test_sec_missing_contact_skips_network(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    get = Mock()
    monkeypatch.setattr(filings.requests, "get", get)
    result = filings.fetch_disclosures("US")
    assert not get.called
    assert all(x["status"] == "not_configured" for x in result.values())


def test_dart_429_stops_remaining_requests(monkeypatch):
    get = Mock(return_value=Mock(status_code=429, headers={}))
    monkeypatch.setattr(filings.requests, "get", get)
    result = filings.fetch_disclosures("KR")
    assert get.call_count == 1
    assert all(x["status"] == "rate_limited" for x in result.values())


def test_gdelt_403_stops_remaining_requests(monkeypatch):
    monkeypatch.setattr(news, "_GDELT_NEXT", 0.0)
    monkeypatch.setattr(news, "_GDELT_BLOCKED", 0.0)
    response = Mock(status_code=403, headers={})
    get = Mock(return_value=response)
    monkeypatch.setattr(news.requests, "get", get)
    result = news.fetch_market("US")
    assert get.call_count == 1
    assert result["NVDA"]["reason"] == "access_denied"
    assert result["MSFT"]["reason"] == "cooldown"
    assert news.discovery_rows(result) == []


def test_dart_cooldown_persists_across_separate_calls(monkeypatch):
    get = Mock(return_value=Mock(status_code=429, headers={"Retry-After": "3600"}))
    monkeypatch.setattr(filings.requests, "get", get)
    filings.fetch_disclosures("KR", days=3)
    second = filings.fetch_disclosures("KR", days=7)
    assert get.call_count == 1
    assert all(item["status"] == "rate_limited" for item in second.values())
    assert filings._BLOCKED_UNTIL["KR"] > filings.time.monotonic() + 3500


def test_dart_block_does_not_block_sec(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Example test contact test@example.invalid")
    get = Mock(side_effect=[Mock(status_code=403, headers={}), Mock(status_code=429, headers={})])
    monkeypatch.setattr(filings.requests, "get", get)
    filings.fetch_disclosures("KR")
    filings.fetch_disclosures("US")
    assert get.call_count == 2
    assert set(filings._BLOCKED_UNTIL) == {"KR", "US"}


def test_cooldown_ignores_nonfinite_retry_after():
    assert filings._cooldown(Mock(headers={"Retry-After": "nan"})) == filings._MIN_COOLDOWN
