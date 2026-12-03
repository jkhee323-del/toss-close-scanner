"""Synthetic fixtures only; no network and no claim of live provider success."""
from datetime import datetime, timezone

import pytest
import requests

from src import news_discovery as news

NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def article(title, url="https://example.com/a", seen="20261201T080000Z"):
    return {"title": title, "url": url, "seendate": seen}


def parse(*rows):
    return news.parse_articles({"articles": list(rows)}, ("Nvidia", "엔비디아"), NOW)


def test_relevance_date_and_link_validation():
    rows = parse(article("Nvidia beats estimates"),
                 article("Nvidia beats estimates", "https://example.org/b"),
                 article("Tesla beats estimates", "https://example.org/c"),
                 article("Nvidia record revenue", "javascript:alert(1)"),
                 article("Nvidia record revenue", "https://example.org/d", "20261201T100000Z"),
                 article("Nvidia record revenue", "https://example.org/e", "20261120T080000Z"),
                 article("Nvidiaverse grows", "https://example.org/f"),
                 article("Nvidia contract", "https://user:pass@example.org/g"))
    assert len(rows) == 1
    assert rows[0].signal == "긍정 단서"


@pytest.mark.parametrize("title,expected", [
    ("Nvidia beats estimates", "긍정 단서"),
    ("Nvidia denies rumor of record revenue", "추가 확인"),
    ("Nvidia wins contract but faces lawsuit", "추가 확인"),
    ("Nvidia faces lawsuit", "위험 단서"),
    ("Nvidia announces conference", "방향 미판정"),
    ("엔비디아 사상 최대 매출 전망", "추가 확인"),
])
def test_headline_clues_are_conservative(title, expected):
    assert news.classify(title)[1] == expected


def test_bad_provider_payload_does_not_become_empty_coverage():
    with pytest.raises(ValueError):
        news.parse_articles({"error": "rate limit"}, ("Nvidia",), NOW)


def test_provider_errors_remain_distinct_from_no_news(monkeypatch):
    monkeypatch.setattr(news.time, "sleep", lambda _: None)
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"articles": []}
    calls = iter([requests.Timeout(), Response(), Response()])
    def get(*args, **kwargs):
        result = next(calls)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(news.requests, "get", get)
    result = news.fetch_market("US")
    assert result["NVDA"]["status"] == "unavailable"
    assert result["MSFT"]["status"] == "empty"
    assert news.discovery_rows(result) == []


def test_risk_is_not_hidden_and_attention_is_not_probability():
    articles = parse(article("Nvidia beats estimates"), article("Nvidia faces lawsuit", "https://example.org/b"))
    rows = news.discovery_rows({"NVDA": {"name": "Nvidia", "status": "ok", "articles": articles},
                                "MSFT": {"name": "Microsoft", "status": "unavailable", "articles": []}})
    assert len(rows) == 1
    assert rows[0]["label"] == "위험·상충 검토"
    assert rows[0]["positive"] == rows[0]["risk"] == 1
    assert "probability" not in rows[0]
