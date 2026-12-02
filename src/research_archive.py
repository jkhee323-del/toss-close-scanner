"""Prospective price-only research snapshots. No historical reconstruction.

Snapshots are immutable by this writer, not cryptographically signed or tamper-proof.
Evaluation requires a separate benchmark OHLCV series on the same venue/calendar,
with a known compatible price adjustment basis. No dividends or FX are modeled.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd

from .data_integrity_audit import valid_ohlcv_rows
from .investment_board import build_research_board
from .theme_discovery import BASKETS, scan_baskets

TZ = {"KR": "Asia/Seoul", "US": "America/New_York"}
HORIZONS = (20, 60, 120, 240)
SCHEMA = "investment-research-price-only-v1"


def make_snapshot(market, root="data"):
    """Capture current offline price research, never label it as news coverage."""
    if market not in TZ:
        raise ValueError("Unsupported market")
    instant = datetime.now(timezone.utc)
    # Freeze each input once: a concurrent price refresh cannot make the hash
    # describe different bytes from the ones used by the scanner.
    folder = "history" if market == "KR" else "global_history"
    hashes = {}
    with TemporaryDirectory(prefix="scanner-research-") as temporary:
        staged = Path(temporary)
        (staged / folder).mkdir()
        for members in BASKETS[market].values():
            for symbol in members:
                relative = f"{folder}/{symbol}.csv"
                try:
                    content = (Path(root) / relative).read_bytes()
                except FileNotFoundError:
                    hashes[relative] = None
                    continue
                hashes[relative] = hashlib.sha256(content).hexdigest()
                (staged / relative).write_bytes(content)
        themes = scan_baskets(market, root=staged, now=instant)
    rows = build_research_board(market, themes, {}, {}, {}, instant)
    source = Path(__file__).parent
    modules = ("research_archive.py", "theme_discovery.py", "investment_board.py",
               "long_term_scanner.py", "indicators.py", "data_integrity_audit.py", "market_freshness.py")
    return {
        "schema": SCHEMA, "captured_at": instant.isoformat(), "market": market,
        "price_date": themes["expected_date"], "scope": "offline_price_only",
        "rows": rows, "input_sha256": hashes,
        "code_sha256": {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in modules},
    }


def save_snapshot(snapshot, directory):
    instant = datetime.fromisoformat(snapshot["captured_at"])
    if instant.tzinfo is None or snapshot["market"] not in TZ:
        raise ValueError("Invalid snapshot metadata")
    path = Path(directory) / (snapshot["market"] + "_" + instant.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Publish only a complete, flushed document. A concurrent writer fails
    # without replacing an observation or leaving truncated final JSON behind.
    pending = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
            pending = Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.link(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    return path


def _history(path, rounding):
    try:
        data, valid = valid_ohlcv_rows(pd.read_csv(path), rounding_tolerance=rounding)
        if data.empty:
            return None
        data["date"] = data["date"].dt.normalize()
        data["valid"] = valid & data["volume"].gt(0)
        return data.set_index("date")
    except (OSError, ValueError, TypeError, KeyError, pd.errors.ParserError):
        return None


def _finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def evaluate_snapshot(snapshot, root, benchmark_path, horizon=20, roundtrip_bps=20,
                      *, basis_confirmed=False, now=None):
    """Evaluate fixed price flags vs same-session benchmark, next open to horizon close.

    Benchmark sessions define the observation window. Missing or invalid stock bars
    are not skipped. No claimed total return: dividends/FX/slippage are excluded.
    """
    if snapshot.get("schema") != SCHEMA or snapshot.get("scope") != "offline_price_only":
        raise ValueError("Unsupported snapshot")
    market = snapshot["market"]
    if market not in TZ or horizon not in HORIZONS:
        raise ValueError("Unsupported market or horizon")
    if not _finite_number(roundtrip_bps) or not 0 <= roundtrip_bps < 10000:
        raise ValueError("Invalid roundtrip cost")
    if not basis_confirmed:
        raise ValueError("Confirm benchmark and stock price adjustment basis before evaluation")
    instant = datetime.fromisoformat(snapshot["captured_at"])
    current = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or current.tzinfo is None or instant > current:
        raise ValueError("Invalid snapshot time")
    cutoff = pd.Timestamp(instant.astimezone(ZoneInfo(TZ[market])).date())
    price_day = pd.Timestamp(snapshot["price_date"])
    if pd.isna(price_day) or price_day.tzinfo is not None or price_day > cutoff:
        raise ValueError("Invalid snapshot price date")
    from .market_freshness import estimated_last_completed_session
    if price_day != estimated_last_completed_session(market, now=instant):
        raise ValueError("Snapshot price date does not match capture cutoff")
    last = estimated_last_completed_session(market, now=current)
    # KR adjusted prices may have one-won rounding; US prices use a cent.
    rounding = 1.0 if market == "KR" else 0.01
    benchmark = _history(benchmark_path, rounding)
    if benchmark is None:
        raise ValueError("Benchmark unavailable or invalid")
    # Require the benchmark to cover the capture price date: an arbitrarily
    # truncated benchmark cannot silently choose a much later entry.
    if price_day not in benchmark.index or not bool(benchmark.loc[price_day, "valid"]):
        raise ValueError("Benchmark lacks a valid capture-date observation")
    sessions = benchmark.loc[(benchmark.index > cutoff) & (benchmark.index <= last)].head(horizon)
    allowed = {s for members in BASKETS[market].values() for s in members}
    rows = snapshot["rows"]
    symbols = [r["symbol"] for r in rows]
    if len(symbols) != len(set(symbols)) or set(symbols) != allowed:
        raise ValueError("Snapshot universe mismatch")
    directory = Path(root) / ("history" if market == "KR" else "global_history")
    results = []
    for row in rows:
        ret = row.get("return_20d_pct")
        if row.get("price_date") != snapshot["price_date"] or not _finite_number(ret) or ret <= -100:
            continue
        symbol = row["symbol"]
        selected = ret > 0
        result = {"symbol": symbol, "selected": selected, "status": "pending"}
        if len(sessions) == horizon:
            if not bool(sessions["valid"].all()):
                result["status"] = "invalid_benchmark"
            else:
                stock = _history(directory / f"{symbol}.csv", rounding)
                if stock is None or not sessions.index.isin(stock.index).all():
                    result["status"] = "missing_stock_sessions"
                else:
                    window = stock.loc[sessions.index]
                    if not bool(window["valid"].all()):
                        result["status"] = "invalid_stock_sessions"
                    else:
                        stock_return = float(window["close"].iloc[-1] / window["open"].iloc[0] - 1)
                        benchmark_return = float(sessions["close"].iloc[-1] / sessions["open"].iloc[0] - 1)
                        # Apply the same explicit proportional roundtrip cost to both.
                        cost = roundtrip_bps / 10000
                        net, baseline = (1 + stock_return) * (1 - cost) - 1, (1 + benchmark_return) * (1 - cost) - 1
                        if not all(math.isfinite(x) for x in (net, baseline)):
                            result["status"] = "invalid_return"
                        else:
                            result.update(status="evaluated", entry=str(sessions.index[0].date()),
                                          exit=str(sessions.index[-1].date()), net_price_return_pct=100 * net,
                                          benchmark_net_price_return_pct=100 * baseline,
                                          excess_pct_points=100 * (net - baseline))
        results.append(result)
    return {"market": market, "horizon_sessions": horizon, "roundtrip_bps": roundtrip_bps,
            "scope": "price_only_excludes_dividends_fx", "eligible": len(results),
            "evaluated": sum(r["status"] == "evaluated" for r in results), "rows": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    capture = sub.add_parser("capture")
    capture.add_argument("--market", choices=TZ, required=True)
    capture.add_argument("--root", default="data")
    capture.add_argument("--directory", required=True, type=Path)
    grade = sub.add_parser("evaluate")
    grade.add_argument("snapshot", type=Path)
    grade.add_argument("--root", default="data")
    grade.add_argument("--benchmark", required=True, type=Path)
    grade.add_argument("--horizon", type=int, choices=HORIZONS, default=20)
    grade.add_argument("--roundtrip-bps", type=float, default=20)
    grade.add_argument("--confirm-compatible-price-basis", action="store_true")
    args = parser.parse_args()
    if args.action == "capture":
        path = save_snapshot(make_snapshot(args.market, args.root), args.directory)
        print(path)
    else:
        payload = json.loads(args.snapshot.read_text(encoding="utf-8"))
        print(json.dumps(evaluate_snapshot(payload, args.root, args.benchmark, args.horizon,
                                         args.roundtrip_bps, basis_confirmed=args.confirm_compatible_price_basis),
                         ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
