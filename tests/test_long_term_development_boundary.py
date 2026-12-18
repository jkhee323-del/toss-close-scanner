import numpy as np
import pandas as pd
import pytest

from src import long_term_walkforward as walk
from src.long_term_probability_lab import HOLDOUT_START, HORIZONS


def test_raw_holdout_bars_do_not_change_development_features_or_outcomes(tmp_path):
    dates = pd.bdate_range("2022-01-03", "2025-05-01")
    close = 100 + np.arange(len(dates)) * 0.02 + np.sin(np.arange(len(dates)))
    raw = pd.DataFrame({"date": dates, "open": close, "high": close + 1,
                        "low": close - 1, "close": close, "volume": 10_000})
    file = tmp_path / "000001.csv"
    raw.to_csv(file, index=False)
    base = walk.prepare_history(file, long_features=True, bar_end_exclusive=HOLDOUT_START)
    assert not base.empty and base["date"].max() < HOLDOUT_START
    for horizon in HORIZONS:
        exits = base[f"exit_{horizon}"].dropna()
        assert not exits.empty and exits.max() < HOLDOUT_START
        assert base[f"net_{horizon}"].tail(horizon).isna().all()
    raw.loc[raw["date"] >= HOLDOUT_START, ["open", "high", "low", "close"]] = -1
    raw.to_csv(file, index=False)
    pd.testing.assert_frame_equal(
        base, walk.prepare_history(file, long_features=True, bar_end_exclusive=HOLDOUT_START)
    )


@pytest.mark.parametrize("args", [
    ["--development-start", "2025-01-01", "--output", "out.csv"],
    ["--development-start", "20240101", "--output", "out.csv"],
    ["--development-start", "2024-01-01"],
    ["--development-start", "2024-01-01", "--history-dir", "history", "--output", "history/out.csv"],
])
def test_development_cli_rejects_boundary_and_output_misuse(monkeypatch, args):
    monkeypatch.setattr("sys.argv", ["long_term_walkforward", *args])
    with pytest.raises(SystemExit) as error:
        walk.main()
    assert error.value.code == 2
