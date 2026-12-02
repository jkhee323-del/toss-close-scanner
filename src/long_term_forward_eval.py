"""Evaluate immutable KR forward forecasts against completed sessions only.

Research diagnostics: incomplete cohorts are never counted as performance.
Use a trusted KRX reference calendar and independently verified price histories.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score

from .data_integrity_audit import valid_ohlcv_rows
from .long_term_forward import validate_recording_window
from .long_term_probability_lab import COST, HORIZONS
from .market_freshness import estimated_last_completed_session

# KRX short codes in the frozen universe include preferred/new listings such
# as 00088K and 0030R0. Restrict filenames without dropping these observations.
SYMBOL = re.compile(r"[0-9A-Z]{6}", re.ASCII)


def evaluate_snapshot(snapshot: dict, histories: dict[str, pd.DataFrame],
                      sessions: pd.DatetimeIndex, as_of: str) -> list[dict]:
    signal = pd.Timestamp(snapshot["signal_date"])
    cutoff = pd.Timestamp(as_of)
    recorded = pd.Timestamp(snapshot["recorded_at_utc"])
    validate_recording_window(snapshot["signal_date"], recorded)
    if (signal.tzinfo is not None or cutoff.tzinfo is not None
            or signal != signal.normalize() or cutoff != cutoff.normalize() or cutoff < signal
            or cutoff > estimated_last_completed_session("KR")):
        raise ValueError("Invalid completed-session cutoff")
    if snapshot.get("research_only") is not True or snapshot.get("round_trip_cost") != COST:
        raise ValueError("Unsupported forecast contract")
    calendar = pd.DatetimeIndex(sessions)
    if (calendar.tz is not None or calendar.hasnans or calendar.has_duplicates
            or not calendar.is_monotonic_increasing or not calendar.equals(calendar.normalize())
            or signal not in calendar):
        raise ValueError("Invalid reference sessions")
    calendar = calendar[(calendar > signal) & (calendar <= cutoff)]
    entry = calendar[0] if len(calendar) else None
    if entry is not None and recorded >= (entry + pd.Timedelta(hours=9)).tz_localize("Asia/Seoul"):
        raise ValueError("Forecast was not recorded before executable entry")
    checked = {}
    for symbol, raw in histories.items():
        bars, valid = valid_ohlcv_rows(raw)
        if not bars.empty and bars["date"].eq(bars["date"].dt.normalize()).all():
            checked[symbol] = bars.assign(valid=valid).set_index("date")
    results = []
    for horizon in HORIZONS:
        item = snapshot["horizons"][str(horizon)]
        result = {"signal_date": str(signal.date()), "as_of": str(cutoff.date()),
                  "horizon": horizon, "status": item["status"]}
        if item["status"] != "recorded":
            results.append(result)
            continue
        predictions = item["predictions"]
        symbols = [p["symbol"] for p in predictions]
        scores = np.asarray([p["probability"] for p in predictions], dtype=float)
        baseline = float(item["baseline_probability"])
        selected = item["selected_symbols"]
        if (not symbols or len(symbols) != len(set(symbols))
                or any(not isinstance(s, str) or not SYMBOL.fullmatch(s) for s in symbols)
                or not np.isfinite(scores).all() or ((scores < 0) | (scores > 1)).any()
                or not math.isfinite(baseline) or not 0 <= baseline <= 1
                or len(selected) != len(set(selected)) or not set(selected) <= set(symbols)
                or (item["ranking_abstained"] and selected)
                or (not item["ranking_abstained"] and len(selected) != min(10, len(symbols)))):
            raise ValueError("Invalid frozen predictions")
        result.update(expected=len(symbols), matured=0, selected=len(selected))
        if len(calendar) < horizon:
            result["status"] = "pending"
            results.append(result)
            continue
        window = calendar[:horizon]
        result["entry_date"], result["exit_date"] = str(window[0].date()), str(window[-1].date())
        returns = {}
        for symbol in symbols:
            bars = checked.get(symbol)
            if bars is None or not window.isin(bars.index).all():
                continue
            rows = bars.loc[window]
            if not rows["valid"].all() or not rows["volume"].gt(0).all():
                continue
            returns[symbol] = float(rows["close"].iloc[-1] / rows["open"].iloc[0] - 1 - COST)
        result["matured"] = len(returns)
        if len(returns) != len(symbols):
            result["status"] = "incomplete"
            results.append(result)
            continue
        net = np.asarray([returns[s] for s in symbols])
        truth = net > 0
        result.update(status="evaluated", model_brier=float(brier_score_loss(truth, scores)),
                      constant_brier=float(brier_score_loss(truth, np.full(len(truth), baseline))),
                      auc=float(roc_auc_score(truth, scores)) if np.unique(truth).size == 2 else None,
                      accuracy=float(((scores >= .5) == truth).mean()),
                      baseline_accuracy=float(((baseline >= .5) == truth).mean()),
                      universe_mean_net=float(net.mean()),
                      top10_mean_net=float(np.mean([returns[s] for s in selected])) if selected else None,
                      top10_hit_rate=float(np.mean([returns[s] > 0 for s in selected])) if selected else None)
        if selected:
            result["top10_excess_net"] = result["top10_mean_net"] - result["universe_mean_net"]
        results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--history-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--as-of", required=True, help="Latest independently verified completed KRX session")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    content = args.snapshot.read_bytes()
    snapshot = json.loads(content)
    symbols = {p["symbol"] for item in snapshot["horizons"].values() for p in item.get("predictions", [])}
    if any(not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) for symbol in symbols):
        raise ValueError("Invalid KRX symbol")
    histories = {s: pd.read_csv(args.history_dir / f"{s}.csv") for s in symbols
                 if (args.history_dir / f"{s}.csv").is_file()}
    sessions = pd.DatetimeIndex(pd.read_csv(args.calendar, usecols=["date"])["date"])
    result = evaluate_snapshot(snapshot, histories, sessions, args.as_of)
    report = {"snapshot_sha256": hashlib.sha256(content).hexdigest(), "research_only": True, "results": result}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, allow_nan=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
