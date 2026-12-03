from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src import theme_discovery as t

DAY = "2026-12-01"


def observation(ret=5, score=70, ratio=1.2, day=DAY):
    return {"기준일": day, "기간수익률(%)": ret, "점수": score, "거래량비율": ratio}


def test_theme_median_breadth_and_order():
    result = t.summarize_baskets("KR", {
        "005930": observation(8), "000660": observation(-2), "042700": observation(5),
        "005380": observation(-5), "000270": observation(-1), "012330": observation(-2),
    }, DAY)
    comparable = [x for x in result["themes"] if x["status"] == "comparable"]
    assert [x["theme"] for x in comparable] == ["반도체", "자동차"]
    assert comparable[0]["median_return_20d_pct"] == 5
    assert comparable[0]["positive_count"] == 2
    assert comparable[1]["median_return_20d_pct"] == -2
    assert comparable[0]["members"][0]["symbol"] == "005930"


@pytest.mark.parametrize("bad", [observation(day="2026-11-30"), observation(day="2026-12-02"),
                                 observation(ret=float("nan")), observation(score=101),
                                 observation(ratio=-1), observation(ret=-100), None])
def test_incomplete_basket_not_ranked(bad):
    result = t.summarize_baskets("KR", {
        "005930": observation(), "000660": observation(), "042700": bad,
    }, DAY)
    theme = next(x for x in result["themes"] if x["theme"] == "반도체")
    assert theme["covered"] == 2
    assert theme["median_return_20d_pct"] is None
    assert theme["positive_count"] is None
    assert theme["status"] == "incomplete"
    assert any(r["symbol"] == "042700" for r in result["excluded"])


def test_empty_market_never_generates_candidates():
    result = t.summarize_baskets("US", {}, DAY)
    assert len(result["excluded"]) == 12
    assert all(x["covered"] == 0 and x["median_return_20d_pct"] is None for x in result["themes"])


def test_scan_passes_completed_session_cutoff(monkeypatch, tmp_path):
    history = tmp_path / "history"
    history.mkdir()
    (history / "005930.csv").touch()
    analyze = Mock(return_value=observation())
    monkeypatch.setattr(t, "analyze_stock", analyze)
    result = t.scan_baskets("KR", tmp_path, datetime(2026, 12, 1, 10, tzinfo=timezone.utc))
    analyze.assert_called_once_with(history / "005930.csv", 20, as_of_date=DAY)
    assert result["expected_date"] == DAY


def test_unsupported_market_and_naive_timestamp(tmp_path):
    with pytest.raises(ValueError):
        t.scan_baskets("UNKNOWN", tmp_path)
    with pytest.raises(ValueError):
        t.scan_baskets("US", tmp_path, datetime(2026, 12, 1))
