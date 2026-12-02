from datetime import datetime, timezone

import pandas as pd
import pytest

from src.lab_refresh_validation import audit_pilot, validated_bootstrap
from src.theme_discovery import BASKETS

CUTOFF = pd.Timestamp("2026-12-02")
NOW = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)


def history(end=CUTOFF, periods=250):
    dates = pd.bdate_range(end=end, periods=periods)
    return pd.DataFrame({"date": dates, "open": 100., "high": 101., "low": 99.,
                         "close": 100., "volume": 1000.})


def test_bootstrap_agreement_and_no_future_bars():
    primary = history(pd.Timestamp("2026-12-03"))
    result = validated_bootstrap(primary, primary.copy(), CUTOFF)
    assert result["date"].iloc[-1] == CUTOFF
    assert len(result) == 241


def test_bootstrap_rejects_stale_or_short_sources():
    with pytest.raises(ValueError, match="Incomplete"):
        validated_bootstrap(history(), history(CUTOFF - pd.offsets.BDay(1)), CUTOFF)
    with pytest.raises(ValueError, match="Incomplete"):
        validated_bootstrap(history(), history(periods=240), CUTOFF)


def test_bootstrap_rejects_adjustment_disagreement():
    reference = history()
    reference.loc[reference.index[-1], ["open", "high", "low", "close"]] = 110.
    with pytest.raises(ValueError, match="price bases"):
        validated_bootstrap(history(), reference, CUTOFF)


def test_bootstrap_rejects_session_mismatch():
    reference = history().drop(index=245).reset_index(drop=True)
    with pytest.raises(ValueError, match="session dates"):
        validated_bootstrap(history(), reference, CUTOFF)


def test_bootstrap_rejects_zero_volume():
    reference = history()
    reference.loc[reference.index[-1], "volume"] = 0
    with pytest.raises(ValueError, match="Non-trading"):
        validated_bootstrap(history(), reference, CUTOFF)


def test_missing_stale_invalid_and_future_never_pass(tmp_path):
    for market, subdir, end in (("KR", "history", CUTOFF),
                                ("US", "global_history", pd.Timestamp("2026-12-01"))):
        folder = tmp_path / subdir
        folder.mkdir()
        for members in BASKETS[market].values():
            for symbol in members:
                history(end).to_csv(folder / (symbol + ".csv"), index=False)
    assert audit_pilot(tmp_path, NOW)["status"] == "pass"
    kr = tmp_path / "history"
    (kr / "247540.csv").unlink()
    history(CUTOFF - pd.offsets.BDay(1)).to_csv(kr / "005930.csv", index=False)
    history(CUTOFF + pd.offsets.BDay(1)).to_csv(kr / "000660.csv", index=False)
    bad = history()
    bad.loc[bad.index[-1], "close"] = -1
    bad.to_csv(kr / "005380.csv", index=False)
    report = audit_pilot(tmp_path, NOW)
    assert report["status"] == "hold"
    statuses = {row["symbol"]: row["status"] for row in report["markets"]["KR"]["rows"]}
    assert statuses["247540"] == "missing"
    assert statuses["005930"] == "stale"
    assert statuses["000660"] == "future"
    assert statuses["005380"] == "invalid"
    assert report["markets"]["KR"]["current"] == 8


def test_bootstrap_reports_sanitized_provider_failure(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from src import kr_naver_provider
    from src.lab_refresh_validation import bootstrap_kr, BootstrapFailure

    def unavailable(*args, **kwargs):
        raise ValueError("raw provider detail must not be published")

    monkeypatch.setattr(kr_naver_provider, "fetch_naver_ohlcv", unavailable)
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=unavailable))
    with pytest.raises(BootstrapFailure, match="^naver_fetch_or_schema$"):
        bootstrap_kr(tmp_path, NOW)
    assert not (tmp_path / "history" / "247540.csv").exists()


def test_bootstrap_rejects_disagreement_outside_last_sixty_sessions():
    primary = history()
    reference = primary.copy()
    reference.loc[100, ["open", "high", "low", "close"]] = 110.
    pd.testing.assert_series_equal(primary.tail(60)["close"], reference.tail(60)["close"])
    with pytest.raises(ValueError, match="price bases"):
        validated_bootstrap(primary, reference, CUTOFF)


def test_bootstrap_rejects_older_session_mismatch():
    primary = history()
    reference = primary.drop(index=100).reset_index(drop=True)
    with pytest.raises(ValueError, match="session dates"):
        validated_bootstrap(primary, reference, CUTOFF)


def test_only_cross_checked_dates_are_returned_without_price_adjustment():
    primary = history(periods=400)
    verified = validated_bootstrap(primary, primary.copy(), CUTOFF)
    pd.testing.assert_frame_equal(verified, primary.tail(241).reset_index(drop=True))
