"""Read-only, actionable triage report for historical OHLCV source repairs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .data_integrity_audit import check_ohlcv_quality, recent_valid_segment

NEEDED = ["date", "open", "high", "low", "close", "volume"]


def diagnose_file(path: Path) -> dict | None:
    """Describe bad source rows; never amend historical prices."""
    try:
        raw = pd.read_csv(path)
        problem, _ = check_ohlcv_quality(raw)
        if problem is None:
            return None
        result = {
            "file": path.name,
            "problem": problem,
            "bad_row_count": 0,
            "zero_trade_pattern_rows": 0,
            "other_bad_rows": 0,
            "first_bad_date": "",
            "last_bad_date": "",
            "issue_types": "",
            "safe_short_90_sessions": False,
            "safe_long_241_sessions": False,
        }
        short = recent_valid_segment(raw, minimum_rows=90)
        long = recent_valid_segment(raw, minimum_rows=241)
        result["safe_short_90_sessions"] = not short.empty
        result["safe_long_241_sessions"] = not long.empty
        if len(raw.columns) != len(NEEDED) or set(raw.columns) != set(NEEDED):
            result["issue_types"] = "missing/unexpected/mixed ticker columns"
            result["bad_row_count"] = result["other_bad_rows"] = len(raw)
            return result
        data = raw[NEEDED].copy()
        dates = pd.to_datetime(data["date"], errors="coerce", utc=True).dt.normalize()
        vals = data[NEEDED[1:]].apply(pd.to_numeric, errors="coerce")
        positive = vals[["open", "high", "low", "close"]].gt(0).all(axis=1)
        volume_ok = vals["volume"].ge(0)
        numeric_ok = np.isfinite(vals).all(axis=1)
        high_ok = vals["high"] + 1 >= vals[["open", "low", "close"]].max(axis=1)
        low_ok = vals["low"] - 1 <= vals[["open", "high", "close"]].min(axis=1)
        bad_order = dates.diff().lt(pd.Timedelta(0))
        bad_date = dates.isna() | dates.duplicated(keep=False) | bad_order
        broken = bad_date | ~positive | ~volume_ok | ~numeric_ok | ~high_ok | ~low_ok
        # This describes the stored values only; it does not confirm a halt.
        zero_trade = (vals[["open", "high", "low"]].eq(0).all(axis=1)
                      & vals["close"].gt(0) & vals["volume"].eq(0) & numeric_ok & ~bad_date)
        result["zero_trade_pattern_rows"] = int(zero_trade.sum())
        result["other_bad_rows"] = int((broken & ~zero_trade).sum())
        issues = []
        if (dates.isna()).any():
            issues.append("invalid date")
        if (dates.duplicated()).any() or not dates.is_monotonic_increasing:
            issues.append("date order/duplicate")
        if (~positive).any():
            issues.append("nonpositive OHLC")
        if (~volume_ok).any():
            issues.append("negative volume")
        if (~numeric_ok).any():
            issues.append("missing/nonfinite number")
        if (~(high_ok & low_ok)).any():
            issues.append("OHLC contradiction")
        if set(raw.columns) != set(NEEDED) or len(raw.columns) != len(NEEDED):
            issues.append("unexpected/mixed ticker columns")
        if not issues:
            issues.append(problem)
        result["issue_types"] = "; ".join(issues)
        result["bad_row_count"] = int(broken.sum())
        bad_dates = dates[broken].dropna()
        if not bad_dates.empty:
            result["first_bad_date"] = bad_dates.min().date().isoformat()
            result["last_bad_date"] = bad_dates.max().date().isoformat()
        return result
    except (OSError, ValueError, TypeError, pd.errors.ParserError) as exc:
        return {
            "file": path.name, "problem": f"read failure: {type(exc).__name__}",
            "bad_row_count": -1, "zero_trade_pattern_rows": 0, "other_bad_rows": -1,
            "first_bad_date": "", "last_bad_date": "",
            "issue_types": "unreadable", "safe_short_90_sessions": False,
            "safe_long_241_sessions": False,
        }


def run(directory: Path) -> pd.DataFrame:
    reports = [diagnose_file(path) for path in sorted(directory.glob("*.csv"))]
    return pd.DataFrame(
        [report for report in reports if report is not None],
        columns=[
            "file", "problem", "bad_row_count", "zero_trade_pattern_rows", "other_bad_rows", "first_bad_date",
            "last_bad_date", "issue_types", "safe_short_90_sessions",
            "safe_long_241_sessions",
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("data/history"))
    parser.add_argument("--output", type=Path, default=Path("data/experiments/kr_source_quality_triage.csv"))
    args = parser.parse_args()
    report = run(args.directory)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(args.output, index=False)
    stats = {
        "flagged": len(report),
        "recent_short_usable": int(report["safe_short_90_sessions"].sum()),
        "recent_long_usable": int(report["safe_long_241_sessions"].sum()),
        "cannot_scan_short": int((~report["safe_short_90_sessions"]).sum()),
        "source_file": str(args.output),
    }
    print(json.dumps(stats, ensure_ascii=False))
    print(report.to_string(index=False))
    print("No historical source rows modified.")


if __name__ == "__main__":
    main()
