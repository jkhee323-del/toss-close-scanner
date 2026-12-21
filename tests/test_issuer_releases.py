from datetime import datetime, timezone
from unittest.mock import MagicMock, Mock

import pytest

from src import issuer_releases as ir

NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


def item(title="Official company release", url="https://news.samsung.com/global/story",
         stamp="Tue, 01 Dec 2026 08:00:00 GMT"):
    return f"<item><title>{title}</title><link>{url}</link><pubDate>{stamp}</pubDate></item>"


def rss(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


def test_official_releases_are_separate_and_filtered():
    rows = ir.parse_releases(rss(item(), item(), item(url="https://example.org/story"),
        item(url="https://news.samsung.com/global/future", stamp="Tue, 01 Dec 2026 11:00:00 GMT"),
        item(url="https://news.samsung.com/global/old", stamp="Fri, 20 Nov 2026 08:00:00 GMT")), "005930", NOW)
    assert len(rows) == 1
    assert rows[0]["source"] == "기업 공식 발표"
    assert rows[0]["published"] == "2026-12-01T08:00:00+00:00"
    assert "signal" not in rows[0]


@pytest.mark.parametrize("xml", [b"<!DOCTYPE rss><rss/>", b"<html/>", b"<rss/>"])
def test_malformed_feed_never_reports_empty(xml):
    with pytest.raises(ValueError):
        ir.parse_releases(xml, "005930", NOW)


def test_429_respects_cooldown(monkeypatch):
    monkeypatch.setattr(ir, "_BLOCKED", {})
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 429
    response.headers = {"Retry-After": "7200"}
    get = Mock(return_value=response)
    monkeypatch.setattr(ir.requests, "get", get)
    assert ir.fetch_releases("KR")["005930"]["status"] == "blocked"
    assert ir.fetch_releases("KR")["005930"]["status"] == "blocked"
    assert get.call_count == 1
    assert ir._BLOCKED["005930"] >= ir.time.monotonic() + 7100


def test_valid_empty_rss_distinguished_from_redirect(monkeypatch):
    monkeypatch.setattr(ir, "_BLOCKED", {})
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 200
    response.iter_content.return_value = iter([rss()])
    get = Mock(return_value=response)
    monkeypatch.setattr(ir.requests, "get", get)
    assert ir.fetch_releases("KR")["005930"]["status"] == "empty"
    response.status_code = 302
    assert ir.fetch_releases("KR")["005930"]["status"] == "unavailable"
    assert get.call_args.kwargs["allow_redirects"] is False
