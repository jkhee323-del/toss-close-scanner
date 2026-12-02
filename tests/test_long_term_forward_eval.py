"""Forward grading requires immutable, fully observed executable outcomes."""
import pandas as pd
import pytest

from src.long_term_forward_eval import evaluate_snapshot
from src.long_term_probability_lab import COST, HORIZONS


def fixture():
    dates = pd.bdate_range("2025-01-02", periods=241)
    histories = {}
    for symbol, price in [("000001", 120.), ("000002", 90.)]:
        closes = [100.] + [price] * 240
        histories[symbol] = pd.DataFrame({"date": dates, "open": 100.,
            "high": [max(100., close) for close in closes],
            "low": [min(100., close) for close in closes],
            "close": closes, "volume": 1000})
    snapshot = {"signal_date": "2025-01-02", "recorded_at_utc": "2025-01-02T08:00:00Z",
        "research_only": True, "round_trip_cost": COST, "horizons": {
        str(h): {"status": "recorded", "predictions": [
            {"symbol": "000001", "probability": .8}, {"symbol": "000002", "probability": .2}],
            "baseline_probability": .5, "selected_symbols": ["000001", "000002"],
            "ranking_abstained": False} for h in HORIZONS}}
    return snapshot, histories, dates


def test_unmatured_horizons_never_report_performance():
    snap, histories, dates = fixture()
    results = evaluate_snapshot(snap, histories, dates, str(dates[19].date()))
    assert all(row["status"] == "pending" and "model_brier" not in row for row in results)


def test_evaluation_uses_next_open_and_exact_horizon():
    snap, histories, dates = fixture()
    results = evaluate_snapshot(snap, histories, dates, str(dates[20].date()))
    row = results[0]
    assert row["status"] == "evaluated"
    assert row["entry_date"] == str(dates[1].date())
    assert row["exit_date"] == str(dates[20].date())
    assert row["model_brier"] == pytest.approx(.04)
    assert row["constant_brier"] == pytest.approx(.25)
    assert row["universe_mean_net"] == pytest.approx(.05 - COST)
    assert results[1]["status"] == "pending"


@pytest.mark.parametrize("problem", ["missing", "zero-volume", "invalid"])
def test_missing_or_invalid_session_blocks_entire_cohort(problem):
    snap, histories, dates = fixture()
    frame = histories["000002"]
    if problem == "missing":
        histories["000002"] = frame.drop(index=10)
    elif problem == "zero-volume":
        frame.loc[10, "volume"] = 0
    else:
        frame.loc[10, "close"] = 0
    row = evaluate_snapshot(snap, histories, dates, str(dates[20].date()))[0]
    assert row["status"] == "incomplete"
    assert row["matured"] == 1
    assert "model_brier" not in row and "top10_mean_net" not in row


def test_abstention_never_creates_trade_performance():
    snap, histories, dates = fixture()
    snap["horizons"]["20"].update(selected_symbols=[], ranking_abstained=True)
    row = evaluate_snapshot(snap, histories, dates, str(dates[20].date()))[0]
    assert row["status"] == "evaluated"
    assert row["top10_mean_net"] is None
    assert "top10_excess_net" not in row


def test_duplicate_frozen_symbols_are_rejected():
    snap, histories, dates = fixture()
    snap["horizons"]["20"]["predictions"][1]["symbol"] = "000001"
    with pytest.raises(ValueError, match="Invalid frozen predictions"):
        evaluate_snapshot(snap, histories, dates, str(dates[20].date()))


def test_actual_frozen_krx_alphanumeric_codes_remain_in_cohort():
    snap, histories, dates = fixture()
    histories["00088K"] = histories.pop("000001")
    for item in snap["horizons"].values():
        item["predictions"][0]["symbol"] = "00088K"
        item["selected_symbols"][0] = "00088K"
    row = evaluate_snapshot(snap, histories, dates, str(dates[20].date()))[0]
    assert row["expected"] == row["matured"] == 2
    assert row["status"] == "evaluated"


@pytest.mark.parametrize("symbol", ["../foo", "12345/", "00088k", "00000\n"])
def test_unsafe_symbols_still_rejected(symbol):
    snap, histories, dates = fixture()
    snap["horizons"]["20"]["predictions"][0]["symbol"] = symbol
    with pytest.raises(ValueError, match="Invalid frozen predictions"):
        evaluate_snapshot(snap, histories, dates, str(dates[20].date()))


def test_unfinished_session_cannot_be_evaluated(monkeypatch):
    import src.long_term_forward_eval as module
    snap, histories, dates = fixture()
    monkeypatch.setattr(module, "estimated_last_completed_session", lambda market: dates[19])
    with pytest.raises(ValueError, match="completed-session cutoff"):
        evaluate_snapshot(snap, histories, dates, str(dates[20].date()))
