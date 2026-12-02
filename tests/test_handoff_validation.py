"""Regression tests for reviewed Claude kit helpers, synthetic data only."""
from concurrent.futures import ThreadPoolExecutor
import json

import numpy as np
import pandas as pd
import pytest

from src.handoff_validation import HoldoutLock, purged_walk_forward, split_holdout


def panel():
    sessions = pd.bdate_range("2024-01-01", periods=90)
    frame = pd.DataFrame({"date": sessions.repeat(3), "exit": (sessions + pd.offsets.BDay(5)).repeat(3)})
    # Simulate shuffled symbol-major data and unequal label maturities.
    frame.loc[frame.index[-6:], "exit"] = pd.NaT
    return frame.sample(frac=1, random_state=11).reset_index(drop=True)


def test_panel_folds_do_not_split_same_session_or_leak_label_exit():
    frame = panel()
    folds = purged_walk_forward(frame.date, frame.exit, n_folds=4,
                                min_train_frac=.4, embargo_sessions=2)
    assert len(folds) == 4
    sessions = sorted(frame.date.unique())
    for tr, te in folds:
        boundary = frame.date.iloc[te].min()
        earlier = [d for d in sessions if d < boundary]
        assert frame.exit.iloc[tr].max() < earlier[-2]
        assert frame.date.iloc[tr].max() < boundary
        assert not set(frame.date.iloc[tr]) & set(frame.date.iloc[te])
        assert len(te) == 3 * frame.date.iloc[te].nunique()
    assert frame.exit.iloc[folds[-1][1]].isna().sum() == 6


def test_holdout_uses_explicit_date_and_mature_labels():
    frame = panel()
    start = sorted(frame.date.unique())[60]
    tr, te = split_holdout(frame.date, frame.exit, holdout_start=start,
                           embargo_sessions=0)
    assert frame.exit.iloc[tr].max() < start
    assert frame.date.iloc[te].min() == start
    assert len(te) == 90
    assert frame.exit.iloc[te].isna().sum() == 6


@pytest.mark.parametrize("bad", ["exit_before_signal", "short_history", "missing_signal", "intraday"])
def test_invalid_or_insufficient_session_data_rejected(bad):
    frame = panel()
    if bad == "exit_before_signal":
        frame.loc[0, "exit"] = frame.loc[0, "date"]
    elif bad == "short_history":
        frame = frame.iloc[:2].copy()
    elif bad == "missing_signal":
        frame.loc[0, "date"] = pd.NaT
    else:
        frame.loc[0, "date"] += pd.Timedelta(hours=1)
    with pytest.raises(ValueError):
        purged_walk_forward(frame.date, frame.exit, n_folds=4,
                            min_train_frac=.4, embargo_sessions=2)


def test_holdout_atomic_claim_and_hash_metadata(tmp_path):
    lock = HoldoutLock(tmp_path / "holdout.json")
    digests = ("a" * 64, "b" * 64, "c" * 64)
    def claim(_):
        try:
            return lock.open_once(*digests)
        except RuntimeError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(claim, range(8)))
    assert sum(results) == 1
    assert json.loads(lock.path.read_text(encoding="utf-8")) == {
        "criteria_sha256": digests[0], "model_sha256": digests[1],
        "dataset_sha256": digests[2]}
    assert list(tmp_path.iterdir()) == [lock.path]


def test_holdout_invalid_hash_cannot_open(tmp_path):
    lock = HoldoutLock(tmp_path / "holdout.json")
    with pytest.raises(ValueError):
        lock.open_once("abc", "b" * 64, "c" * 64)
    assert not lock.path.exists()
