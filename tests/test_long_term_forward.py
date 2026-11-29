"""Frozen forecasts cannot inspect future labels or replace prior predictions."""
import json

import numpy as np
import pandas as pd
import pytest

from src import long_term_forward as forward
from src.long_term_probability_lab import HORIZONS
from src.long_term_walkforward import LONG_FEATURES


def _dataset():
    data = pd.DataFrame({feature: np.linspace(-1, 1, 1014) for feature in LONG_FEATURES})
    data["symbol"] = [f"{i:06}" for i in range(len(data))]
    data["date"] = [pd.Timestamp("2024-11-01")] * 1002 + [pd.Timestamp("2025-01-02")] * 11 + [pd.Timestamp("2025-01-03")]
    for horizon in HORIZONS:
        data[f"exit_{horizon}"] = [pd.Timestamp("2024-12-31")] * 1000 + [pd.Timestamp("2025-01-01")] * 2 + [pd.NaT] * 12
        data[f"net_{horizon}"] = np.tile([.01, -.01], len(data) // 2)
    return data


def test_forecast_purges_boundary_labels_and_ignores_future_rows_and_test_outcomes(monkeypatch):
    data = _dataset()
    calls = []
    def predict(train, latest, horizon, **kwargs):
        calls.append((len(train), latest.copy()))
        assert train[f"exit_{horizon}"].max() < pd.Timestamp("2025-01-01")
        return np.linspace(.4, .6, len(latest)), .5, .3
    monkeypatch.setattr(forward, "predict_scores", predict)
    first = forward.build_forecasts(data, "2025-01-02")
    changed = data.copy()
    changed.loc[1013, LONG_FEATURES] = 1e9
    for horizon in HORIZONS:
        changed.loc[1002:, f"net_{horizon}"] = 999
    assert forward.build_forecasts(changed, "2025-01-02") == first
    assert all(count == 1000 and len(latest) == 11 for count, latest in calls)
    for record in first["horizons"].values():
        assert len(record["selected_symbols"]) == 10
        assert record["selected_symbols"][0] == "001012"
        assert len(record["predictions"]) == 11


def test_constant_fallback_records_probabilities_without_trade_selection(monkeypatch):
    monkeypatch.setattr(forward, "predict_scores", lambda train, latest, *a, **kw: (np.full(len(latest), .5), .5, 0.))
    snapshot = forward.build_forecasts(_dataset(), "2025-01-02")
    assert all(item["ranking_abstained"] and item["selected_symbols"] == [] for item in snapshot["horizons"].values())


def test_snapshot_refuses_even_identical_rewrites(tmp_path):
    path = tmp_path / "2026-11-27.json"
    original = {"predictions": [.4, .6], "recorded_at_utc": "2026-11-29T14:00:00Z"}
    forward.save_once(path, original)
    saved = path.read_bytes()
    for data in [original, {"predictions": [.99, .99]}]:
        with pytest.raises(FileExistsError):
            forward.save_once(path, data)
        assert path.read_bytes() == saved
    assert json.loads(path.read_text()) == original
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("time", ["2026-11-27T18:00:00+09:00", "2026-11-29T23:59:59+09:00"])
def test_forward_recording_window_accepts_current_unseen_entry(time):
    forward.validate_recording_window("2026-11-27", pd.Timestamp(time))


@pytest.mark.parametrize("time", ["2026-11-26T18:00:00+09:00", "2026-11-30T00:00:00+09:00", "2026-11-30T09:30:00+09:00"])
def test_forward_recording_window_rejects_backdating_and_future_input(time):
    with pytest.raises(ValueError):
        forward.validate_recording_window("2026-11-27", pd.Timestamp(time))


def test_snapshot_rejects_nonfinite_output_without_leaving_a_file(tmp_path):
    path = tmp_path / "bad.json"
    with pytest.raises(ValueError):
        forward.save_once(path, {"probability": float("nan")})
    assert not path.exists()
