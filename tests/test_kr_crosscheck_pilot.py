import pandas as pd
import pytest

from src.kr_crosscheck_pilot import compare, close_series

DAY = pd.Timestamp("2026-12-04")
DATES = pd.bdate_range(end=DAY, periods=8)


def bars(close=100):
    return pd.DataFrame({"date": DATES, "open": 100, "high": 130,
                         "low": 70, "close": close, "volume": 1000})


@pytest.mark.parametrize("third,expected", [
    (110, "naver_corroborated"), (100, "stored_corroborated"),
    (105, "unresolved"),
])
def test_isolated_crosscheck(third, expected):
    saved, naver, yahoo = bars(), bars(), bars()
    naver.loc[5, "close"] = 110
    yahoo.loc[5, "close"] = third
    result = compare(saved, naver, yahoo, DAY)
    assert result["status"] == expected
    assert result["matching_anchor_sessions"] == 7
    assert result["disputed_session"] == DATES[5].date().isoformat()


def test_missing_or_disagreeing_anchors_fail_closed():
    saved, naver, yahoo = bars(), bars(), bars()
    naver.loc[5, "close"] = 110
    yahoo.loc[5, "close"] = 110
    assert compare(saved, naver, yahoo.drop(index=5), DAY)["status"] == "third_feed_missing_session"
    assert compare(saved, naver, yahoo.iloc[4:7], DAY)["status"] == "anchor_basis_unverified"
    yahoo.loc[2, "close"] = 104
    assert compare(saved, naver, yahoo, DAY)["status"] == "anchor_basis_unverified"


def test_multiple_disputes_or_no_dispute_not_repaired():
    saved, naver, yahoo = bars(), bars(), bars()
    assert compare(saved, naver, yahoo, DAY)["status"] == "not_isolated"
    naver.loc[[2, 5], "close"] = 110
    assert compare(saved, naver, yahoo, DAY)["status"] == "not_isolated"


def test_invalid_and_future_prices():
    frame = bars()
    frame.loc[0, "volume"] = float("inf")
    with pytest.raises(ValueError):
        close_series(frame, DAY)
    assert len(close_series(bars(), DATES[-2])) == 7
