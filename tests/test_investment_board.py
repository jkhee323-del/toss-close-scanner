from datetime import date, datetime, timedelta, timezone

import pytest

from src.investment_board import build_research_board, growth_evidence
from src.news_discovery import Article
from src.theme_discovery import summarize_baskets

NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
CUTOFF = date(2026, 11, 30)


def pair(current, previous):
    return {"current": {"start": "2025-01-01", "end": "2025-12-31", "filed": "2026-03-01", "value": current},
            "previous": {"start": "2024-01-01", "end": "2024-12-31", "filed": "2025-03-01", "value": previous}}


def financial(revenue=(120, 100), operating=(25, 20)):
    return {"status": "ok", "data": {"cutoff": CUTOFF.isoformat(),
            "metrics": {"revenue": pair(*revenue), "operating_income": pair(*operating)}}}


def test_growth_recomputed_from_facts():
    status, metrics = growth_evidence(financial(), CUTOFF)
    assert status == "실적 동반 성장"
    assert metrics["revenue_growth_pct"] == pytest.approx(20)
    assert metrics["operating_growth_pct"] == pytest.approx(25)


@pytest.mark.parametrize("item, expected", [(None, "자료 부족"), (financial(operating=(-2, 10)), "적자·비교 기준 확인"),
    (financial(operating=(8, 10)), "실적 혼조·둔화"), (financial(revenue=(float("nan"), 10)), "비교 자료 부족")])
def test_growth_negative_or_missing(item, expected):
    assert growth_evidence(item, CUTOFF)[0] == expected


def test_growth_future_filing_excluded():
    item = financial()
    item["data"]["metrics"]["revenue"]["current"]["filed"] = "2026-12-01"
    assert growth_evidence(item, CUTOFF) == ("기준일 불일치", None)


def test_growth_mismatched_fiscal_periods_excluded():
    item = financial()
    pair = item["data"]["metrics"]["operating_income"]
    pair["current"].update(start="2025-02-01", end="2026-01-31")
    pair["previous"].update(start="2024-02-01", end="2025-01-31", filed="2025-04-01")
    assert growth_evidence(item, CUTOFF) == ("회계기간 불일치", None)


def test_board_uses_only_current_evidence():
    observation = {"기준일": "2026-12-01", "기간수익률(%)": 5, "점수": 60, "거래량비율": 1}
    themes = summarize_baskets("KR", {"005930": observation}, "2026-12-01")
    def article(at, signal):
        return Article("Samsung Electronics", "https://example.org/story", "example.org", at, (), signal)
    news = {"005930": {"status": "ok", "articles": [article(NOW, "긍정 단서"),
            article(NOW + timedelta(seconds=1), "위험 단서"), article(NOW - timedelta(days=4), "위험 단서")]}}
    def filing(at, url="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261201000001"):
        return {"timestamp": at.isoformat(), "title": "합성 공시", "source": "DART", "url": url}
    filings = {"005930": {"status": "ok", "filings": [filing(NOW),
            filing(NOW + timedelta(seconds=1)), filing(NOW, "https://dart.fss.or.kr.example.org/doc")]}}
    rows = build_research_board("KR", themes, news, filings, {}, NOW)
    row = next(r for r in rows if r["symbol"] == "005930")
    assert len(rows) == 12
    assert row["positive"] == 1 and row["risk"] == 0
    assert row["filing_count"] == 1
    assert [x.title for x in row["news_evidence"]] == ["Samsung Electronics"]
    assert row["filing_evidence"] == [filing(NOW)]
    assert "주가 상승 추세 검토" in row["flags"]
    assert "실적 성장 검토" not in row["flags"]
    assert "score" not in row


def test_no_sources_no_fabricated_flags():
    rows = build_research_board("KR", {}, {}, {}, {}, NOW)
    assert len(rows) == 12
    assert all(not r["flags"] and r["positive"] is None and r["filing_count"] is None for r in rows)


def test_stale_or_other_market_themes_ignored():
    themes = summarize_baskets("KR", {"005930": {"기준일": "2026-11-30", "기간수익률(%)": 5, "점수": 60, "거래량비율": 1}}, "2026-11-30")
    rows = build_research_board("KR", themes, {}, {}, {}, NOW)
    assert all(r["price_date"] is None for r in rows)


def test_sources_preserve_risk_and_drop_unopenable_evidence():
    def article(title, age, signal, url):
        return Article(title, url, "example.org", NOW - timedelta(hours=age), (), signal)
    items = [
        article("Newest", 1, "긍정 단서", "https://example.org/new"),
        article("More news", 2, "긍정 단서", "https://example.org/more"),
        article("Risk headline", 5, "위험 단서", "https://example.org/risk"),
        article("Bad URL", 1, "긍정 단서", "https://example.org@other.example/story"),
        article("Neutral", 3, "중립", "https://example.org/neutral"),
    ]
    news = {"005930": {"status": "ok", "articles": items}}
    row = next(r for r in build_research_board("KR", {}, news, {}, {}, NOW) if r["symbol"] == "005930")
    assert row["price_date"] is None
    assert row["positive"] == 2 and row["risk"] == 1
    assert [a.title for a in row["news_evidence"]] == ["Risk headline", "Newest"]
    assert row["filing_evidence"] == []


def test_deployed_entrypoint_shows_dated_sources_and_risk_without_a_broker(monkeypatch):
    from pathlib import Path
    from time import time

    import requests
    from streamlit.testing.v1 import AppTest

    from src import search, theme_discovery

    def forbidden(*args, **kwargs):
        pytest.fail("Evidence cards must not contact a provider or brokerage")

    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
    offline_listing = search.load_kr_listing
    monkeypatch.setattr(search, "load_kr_listing",
                        lambda data_dir="data", online=False: offline_listing(data_dir, online=False))
    monkeypatch.setattr(theme_discovery, "scan_baskets",
                        lambda market: {"market": market, "expected_date": "2000-01-01", "themes": []})
    for key in ("KIS_APP_KEY", "KIS_APP_SECRET", "OPENDART_API_KEY", "SEC_USER_AGENT",
                "KRX_ID", "KRX_PW", "REVIEWED_VALUATION_PATH"):
        monkeypatch.delenv(key, raising=False)
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    instant = datetime.now(timezone.utc)
    news_url = "https://example.org/synthetic"
    dart_url = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20000101000001"
    app = AppTest.from_file(str(root / "app.py"), default_timeout=60).run()
    assert not app.exception
    app.session_state["news_discovery_result"] = ("KR", 3, {"005930": {
        "status": "ok", "articles": [
            Article("합성 위험 기사", news_url, "example.org", instant - timedelta(minutes=2), (), "위험 단서"),
            Article("미래 기사 표시 금지", news_url + "/future", "example.org", instant + timedelta(days=1), (), "긍정 단서"),
        ],
    }}, time())
    app.session_state["disclosure_result"] = ("KR", 7, {"005930": {"status": "ok", "filings": [
        {"timestamp": (instant - timedelta(minutes=3)).isoformat(), "source": "DART",
         "title": "합성 공시 원문", "url": dart_url},
    ]}}, time())
    app.switch_page("pages/5_Investment_Board.py").run()
    assert not app.exception, [e.message for e in app.exception]
    messages = [x.value for x in app.text]
    assert "합성 위험 기사" in messages and "합성 공시 원문" in messages
    assert "미래 기사 표시 금지" not in messages
    captions = [x.value for x in app.caption]
    assert any("위험 단서 · example.org · GDELT 발견" in c and "UTC (발행 시각 아님)" in c for c in captions)
    assert any("DART" in c and "영향 방향 미판정" in c for c in captions)
    assert any("뉴스 근거: 조회 불가·미조회" in c for c in captions)
    assert {x.proto.url for x in app.get("link_button")} >= {news_url, dart_url}
