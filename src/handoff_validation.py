"""Reviewed subset of the supplied Claude validation kit, research only.

Unlike the original row-index split, use actual signal and label-exit dates.
A panel can contain many symbols for the same day in any input order.
These helpers do not read production data, train models or authorize release.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd


def _dates(dates, exits):
    signal = pd.DatetimeIndex(pd.to_datetime(dates, errors="raise"))
    end = pd.DatetimeIndex(pd.to_datetime(exits, errors="raise"))
    if len(signal) != len(end) or not len(signal):
        raise ValueError("Signal and exit arrays must be nonempty and aligned")
    if signal.tz is not None or end.tz is not None or signal.hasnans:
        raise ValueError("Use exchange-local session dates without timezone")
    if not signal.equals(signal.normalize()) or not end.equals(end.normalize()):
        raise ValueError("Use session dates, not intraday timestamps")
    if ((~end.isna()) & (end <= signal)).any():
        raise ValueError("Observed exit must be later than signal")
    return signal, end


def _indices(signal, end, sessions, boundary, embargo_sessions):
    if type(embargo_sessions) is not int or embargo_sessions < 0:
        raise ValueError("Explicit nonnegative session embargo required")
    earlier = sessions[sessions < boundary]
    if len(earlier) < embargo_sessions:
        return np.array([], dtype=int)
    cutoff = earlier[-embargo_sessions] if embargo_sessions else boundary
    # Use actual label maturity, not a row-count approximation.
    return np.flatnonzero((signal < cutoff) & (~end.isna()) & (end < cutoff))


def purged_walk_forward(dates, exits, *, n_folds, min_train_frac, embargo_sessions):
    """Return positional indices; same-day rows never straddle a test boundary.

    Pending test outcomes stay in test sets for selection/coverage accounting.
    Pending training outcomes never enter training.
    """
    signal, end = _dates(dates, exits)
    if type(n_folds) is not int or n_folds < 1:
        raise ValueError("Explicit positive fold count required")
    if not isinstance(min_train_frac, (int, float)) or not 0 < min_train_frac < 1:
        raise ValueError("Training fraction must be between zero and one")
    sessions = signal.unique().sort_values()
    first = int(len(sessions) * min_train_frac)
    if first < 1 or len(sessions) - first < n_folds:
        raise ValueError("Insufficient distinct sessions for requested folds")
    edges = np.linspace(first, len(sessions), n_folds + 1, dtype=int)
    folds = []
    for a, b in zip(edges[:-1], edges[1:]):
        boundary = sessions[a]
        tr = _indices(signal, end, sessions, boundary, embargo_sessions)
        te = np.flatnonzero(signal.isin(sessions[a:b]))
        if not len(tr) or not len(te):
            raise ValueError("Requested fold has no mature training/test observations")
        folds.append((tr, te))
    return folds


def split_holdout(dates, exits, *, holdout_start, embargo_sessions):
    """Explicit predeclared date boundary; not a percentage of panel rows."""
    signal, end = _dates(dates, exits)
    boundary = pd.Timestamp(holdout_start)
    if pd.isna(boundary) or boundary.tzinfo is not None or boundary != boundary.normalize():
        raise ValueError("Use an explicit exchange-local holdout start date")
    tr = _indices(signal, end, signal.unique().sort_values(), boundary, embargo_sessions)
    te = np.flatnonzero(signal >= boundary)
    if not len(tr) or not len(te):
        raise ValueError("Insufficient mature development or holdout observations")
    return tr, te


class HoldoutLock:
    """Atomic local one-open marker, not tamper-proof or a distributed lock.

    Keep in authorized durable storage. A disposable CI checkout is not a
    valid final-holdout lock. An interrupted evaluation remains opened.
    """
    def __init__(self, path):
        self.path = Path(path)

    def open_once(self, criteria_sha256, model_sha256, dataset_sha256):
        for digest in (criteria_sha256, model_sha256, dataset_sha256):
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Criteria, frozen model and dataset SHA-256 required")
        payload = json.dumps({"criteria_sha256": criteria_sha256,
                              "model_sha256": model_sha256,
                              "dataset_sha256": dataset_sha256}, sort_keys=True) + "\n"
        pending = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                    delete=False) as f:
                pending = Path(f.name)
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(pending, self.path)
            except FileExistsError as exc:
                raise RuntimeError("Final holdout has already been opened") from exc
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
        return True
