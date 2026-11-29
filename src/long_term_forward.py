"""Freeze experimental forecasts before later outcomes, without replacing them."""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from .long_term_probability_lab import COST, HORIZONS
from .long_term_walkforward import LONG_FEATURES, predict_scores, prepare_frame


def validate_recording_window(signal_date: str, recorded_at: pd.Timestamp) -> None:
    """Conservative deadline: before midnight on the next weekday (KST).

    This is a recording policy, not an exchange holiday calendar. It can
    reject legitimate holiday windows but never backdates an old forecast.
    """
    now = pd.Timestamp(recorded_at)
    if now.tzinfo is None:
        raise ValueError("Recording time must include a timezone")
    day = pd.Timestamp(signal_date)
    if pd.isna(day) or day.tzinfo is not None or day != day.normalize():
        raise ValueError("Invalid signal session")
    local_now = now.tz_convert("Asia/Seoul")
    deadline = (day + pd.offsets.BDay(1)).tz_localize("Asia/Seoul")
    if day > local_now.tz_localize(None).normalize() or local_now >= deadline:
        raise ValueError("Outside the forward recording window; historical forecasts cannot be backfilled")


def build_forecasts(dataset: pd.DataFrame, signal_date: str) -> dict:
    """Use the existing fixed candidate at its quarterly refit boundary."""
    day = pd.Timestamp(signal_date)
    if pd.isna(day) or day.tzinfo is not None or day != day.normalize():
        raise ValueError("Signal date must be a timezone-free daily session")
    boundary = day.to_period("Q").start_time
    known = dataset.loc[dataset["date"] <= day].copy()
    if known.duplicated(["symbol", "date"]).any():
        raise ValueError("Duplicate symbol/session in forecast input")
    known = known.assign(**known.groupby("date")[LONG_FEATURES].rank(pct=True))
    latest = known.loc[known["date"] == day].sort_values("symbol")
    if latest.empty:
        raise ValueError("No eligible stock observations on the signal date")
    output = {"signal_date": day.date().isoformat(), "refit_boundary": boundary.date().isoformat(),
              "candidate": "long-peer-rank-purged-blend-v1", "round_trip_cost": COST,
              "research_only": True, "evaluation_status": "awaiting_future_outcomes", "horizons": {}}
    for horizon in HORIZONS:
        exit_col, net_col = f"exit_{horizon}", f"net_{horizon}"
        train = known.loc[(known[exit_col] < boundary) & known[net_col].notna()]
        record = {"train_rows": len(train)}
        if len(train) < 1000 or (train[net_col] > 0).nunique() < 2:
            record["status"] = "insufficient_training"
        else:
            score, baseline, blend = predict_scores(train, latest, horizon, relative=True,
                                                    long_features=True, validate_blend=True)
            if not np.isfinite(score).all() or ((score < 0) | (score > 1)).any():
                raise ValueError("Invalid forecast probabilities")
            ranked = latest[["symbol"]].assign(probability=score).sort_values(
                ["probability", "symbol"], ascending=[False, True])
            record.update({"status": "recorded", "last_train_exit": train[exit_col].max().date().isoformat(),
                           "baseline_probability": baseline, "blend": blend,
                           "ranking_abstained": blend == 0,
                           "selected_symbols": [] if blend == 0 else ranked["symbol"].head(10).tolist(),
                           "predictions": ranked.to_dict("records")})
        output["horizons"][str(horizon)] = record
    return output


def save_once(output: Path, snapshot: dict) -> None:
    """Publish a complete snapshot atomically, refusing even identical rewrites."""
    encoded = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, delete=False) as handle:
        pending = Path(handle.name)
        try:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    try:
        os.link(pending, output)  # Fails if a prior forecast already exists.
    finally:
        pending.unlink(missing_ok=True)


def capture_latest(history_dir: Path) -> dict:
    """Hash the same bytes used for features and retain all input provenance."""
    frames, hashes = [], {}
    latest_session = None
    for path in sorted(history_dir.glob("*.csv")):
        content = path.read_bytes()
        hashes[path.name] = hashlib.sha256(content).hexdigest()
        raw = pd.read_csv(BytesIO(content))
        # Newer market data without enough warm-up must not cause an old
        # eligible stock to be silently presented as the latest session.
        dates = pd.to_datetime(raw["date"], errors="coerce")
        if dates.notna().any():
            maximum = dates.max()
            latest_session = maximum if latest_session is None else max(latest_session, maximum)
        prepared = prepare_frame(raw, path.stem, long_features=True)
        if not prepared.empty:
            frames.append(prepared)
    now = pd.Timestamp.now(tz="UTC")
    if not frames or latest_session is None or latest_session > now.tz_convert("Asia/Seoul").tz_localize(None).normalize():
        raise ValueError("No current eligible market data or future-dated history")
    snapshot = build_forecasts(pd.concat(frames, ignore_index=True), latest_session.date().isoformat())
    files = ["long_term_forward.py", "long_term_walkforward.py", "long_term_probability_lab.py",
             "data_integrity_audit.py", "indicators.py"]
    snapshot["source_sha256"] = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                 for name in files}
    snapshot["input_sha256"] = hashes
    recorded_at = pd.Timestamp.now(tz="UTC")
    validate_recording_window(snapshot["signal_date"], recorded_at)
    snapshot["recorded_at_utc"] = recorded_at.isoformat()
    snapshot["evaluation_rule"] = "Only entries strictly after recorded_at_utc may be evaluated; never backfill missing exits."
    return snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture_latest(args.history_dir)
    output = args.output_dir / f"{snapshot['signal_date']}.json"
    save_once(output, snapshot)
    print(f"Saved research forecasts to {output}; future outcomes remain unverified.")


if __name__ == "__main__":
    main()
