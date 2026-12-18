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
    filings = {"005930": {"status": "ok", "filings": [{"timestamp": NOW.isoformat()}, {"timestamp": (NOW + timedelta(seconds=1)).isoformat()}]}}
    rows = build_research_board("KR", themes, news, filings, {}, NOW)
    row = next(r for r in rows if r["symbol"] == "005930")
    assert len(rows) == 12
    assert row["positive"] == 1 and row["risk"] == 0
    assert row["filing_count"] == 1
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
