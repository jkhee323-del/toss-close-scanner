from datetime import datetime, timezone
import json

import pandas as pd
import pytest

from src import research_archive as archive
from src.theme_discovery import BASKETS

CAPTURE = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
LATER = datetime(2027, 2, 1, 10, tzinfo=timezone.utc)


def snapshot():
    return {"schema": archive.SCHEMA, "scope": "offline_price_only", "market": "KR",
            "captured_at": CAPTURE.isoformat(), "price_date": "2026-12-01",
            "rows": [{"symbol": s, "price_date": "2026-12-01" if s == "005930" else None,
                      "return_20d_pct": 5 if s == "005930" else None}
                     for members in BASKETS["KR"].values() for s in members]}


def history(path, dates, final=100, invalid=None):
    frame = pd.DataFrame({"date": dates, "open": 100., "high": 100., "low": 100.,
                          "close": 100., "volume": 1000.})
    frame.loc[frame.index[-1], ["high", "close"]] = final
    if invalid is not None:
        frame.loc[invalid, "volume"] = 0
    frame.to_csv(path, index=False)


@pytest.fixture
def paths(tmp_path):
    dates = pd.bdate_range("2026-12-01", periods=21)
    root = tmp_path / "data"
    (root / "history").mkdir(parents=True)
    stock = root / "history" / "005930.csv"
    benchmark = tmp_path / "benchmark.csv"
    history(stock, dates, final=110)
    history(benchmark, dates, final=105)
    return root, stock, benchmark, dates


def evaluate(paths, **kwargs):
    root, _, benchmark, _ = paths
    params = {"basis_confirmed": True, "now": LATER}
    params.update(kwargs)
    return archive.evaluate_snapshot(snapshot(), root, benchmark, **params)


def test_exclusive_snapshot_write(tmp_path):
    path = archive.save_snapshot(snapshot(), tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == snapshot()
    with pytest.raises(FileExistsError):
        archive.save_snapshot(snapshot(), tmp_path)


def test_forward_matched_return_cost(paths):
    result = evaluate(paths)
    assert result["eligible"] == result["evaluated"] == 1
    row = result["rows"][0]
    assert row["selected"]
    assert row["entry"] == "2026-12-02"
    assert row["net_price_return_pct"] == pytest.approx(9.78)
    assert row["benchmark_net_price_return_pct"] == pytest.approx(4.79)
    assert row["excess_pct_points"] == pytest.approx(4.99)


def test_pending_does_not_grade_future_bars(paths):
    result = evaluate(paths, now=datetime(2026, 12, 5, 10, tzinfo=timezone.utc))
    assert result["evaluated"] == 0
    assert result["rows"][0]["status"] == "pending"


def test_missing_stock_session_not_skipped(paths):
    _, stock, _, dates = paths
    history(stock, dates.delete(4))
    assert evaluate(paths)["rows"][0]["status"] == "missing_stock_sessions"


def test_suspended_stock_bar_not_graded(paths):
    _, stock, _, dates = paths
    history(stock, dates, invalid=5)
    assert evaluate(paths)["rows"][0]["status"] == "invalid_stock_sessions"


def test_invalid_benchmark_bar_not_skipped(paths):
    _, _, benchmark, dates = paths
    history(benchmark, dates, invalid=5)
    assert evaluate(paths)["rows"][0]["status"] == "invalid_benchmark"


def test_benchmark_must_cover_capture_date(paths):
    _, _, benchmark, dates = paths
    history(benchmark, dates[1:])
    with pytest.raises(ValueError, match="capture-date"):
        evaluate(paths)


def test_incompatible_price_basis_requires_confirmation(paths):
    with pytest.raises(ValueError, match="price adjustment"):
        evaluate(paths, basis_confirmed=False)


def test_future_snapshot_rejected(paths):
    with pytest.raises(ValueError, match="snapshot time"):
        evaluate(paths, now=datetime(2026, 11, 30, 10, tzinfo=timezone.utc))


def test_duplicate_symbols_rejected(paths):
    root, _, benchmark, _ = paths
    bad = snapshot()
    bad["rows"].append(bad["rows"][0])
    with pytest.raises(ValueError, match="universe"):
        archive.evaluate_snapshot(bad, root, benchmark, basis_confirmed=True, now=LATER)


def test_failed_publication_leaves_no_partial_snapshot(tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("simulated publication failure")
    monkeypatch.setattr(archive.os, "link", fail)
    with pytest.raises(OSError, match="publication"):
        archive.save_snapshot(snapshot(), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_capture_hashes_the_exact_bytes_used_for_analysis(tmp_path, monkeypatch):
    import hashlib
    from src.theme_discovery import summarize_baskets
    root = tmp_path / "data"
    (root / "history").mkdir(parents=True)
    original = root / "history/005930.csv"
    original.write_bytes(b"frozen-input")
    def scan(market, root, now):
        # Simulate a refresh after capture has read the source file.
        original.write_bytes(b"new-price-file")
        assert (root / "history/005930.csv").read_bytes() == b"frozen-input"
        from src.market_freshness import estimated_last_completed_session
        return summarize_baskets(market, {}, str(estimated_last_completed_session(market, now=now).date()))
    monkeypatch.setattr(archive, "scan_baskets", scan)
    result = archive.make_snapshot("KR", root)
    assert result["input_sha256"]["history/005930.csv"] == hashlib.sha256(b"frozen-input").hexdigest()
    assert result["input_sha256"]["history/000660.csv"] is None
    assert len(result["code_sha256"]) == 7
    assert all(len(value) == 64 for value in result["code_sha256"].values())
