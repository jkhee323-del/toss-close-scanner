"""Read-only-to-Git release check for the existing investment pilot.

Run only on an isolated checkout. Never publish fetched prices automatically.
A weekday cutoff is conservative: holidays can cause a HOLD, not a false pass.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import pandas as pd

from .data_integrity_audit import check_ohlcv_quality, recent_valid_segment
from .market_freshness import estimated_last_completed_session
from .theme_discovery import BASKETS


class BootstrapFailure(ValueError):
    """Sanitized diagnostic stage; never publish raw provider response or secrets."""


def validated_bootstrap(primary, reference, cutoff):
    """Require two matching sources and a clean recent history for a missing KR file."""
    cutoff = pd.Timestamp(cutoff).normalize()
    frames = []
    for frame in (primary, reference):
        issue, _ = check_ohlcv_quality(frame)
        if issue:
            raise ValueError("Invalid bootstrap source: " + issue)
        frame = frame.copy()
        frame["date"] = pd.to_datetime(frame["date"], utc=True).dt.tz_localize(None).dt.normalize()
        frame = frame.loc[frame["date"] <= cutoff].reset_index(drop=True)
        if len(frame) < 241 or frame["date"].iloc[-1] != cutoff:
            raise ValueError("Incomplete or stale bootstrap source")
        if (pd.to_numeric(frame["volume"].tail(241)) <= 0).any():
            raise ValueError("Non-trading recent bootstrap bar")
        frames.append(frame)
    left, right = frames
    a = left.tail(241).set_index("date")["close"]
    b = right.tail(241).set_index("date")["close"]
    if not a.index.equals(b.index):
        raise ValueError("Bootstrap session dates disagree")
    if (a.astype(float).div(b.astype(float)).sub(1).abs() > 0.01).any():
        raise ValueError("Bootstrap price bases disagree")
    # Do not stage earlier observations that were not cross-checked.
    return left.tail(241).reset_index(drop=True)


def bootstrap_kr(root, now):
    from .kr_naver_provider import fetch_naver_ohlcv
    from .price_history import normalize_yahoo_chart
    import yfinance as yf

    path = Path(root) / "history" / "247540.csv"
    if path.exists():
        return "already_present"
    cutoff = estimated_last_completed_session("KR", now=now)
    start = (cutoff - pd.Timedelta(days=730)).date().isoformat()
    end = (cutoff + pd.Timedelta(days=1)).date().isoformat()
    try:
        naver = fetch_naver_ohlcv("247540", start, end)
    except Exception as exc:
        raise BootstrapFailure("naver_fetch_or_schema") from exc
    try:
        raw = yf.download("247540.KQ", start=start, end=end, interval="1d",
                          auto_adjust=False, progress=False, threads=False, timeout=12)
    except Exception as exc:
        raise BootstrapFailure("yahoo_fetch") from exc
    try:
        yahoo = normalize_yahoo_chart(raw, "247540.KQ")
    except (ValueError, KeyError, TypeError) as exc:
        raise BootstrapFailure("yahoo_history_invalid") from exc
    try:
        result = validated_bootstrap(naver, yahoo, cutoff)
    except ValueError as exc:
        reason = str(exc)
        # Only known validation categories, never raw provider details.
        categories = {
            "Incomplete or stale bootstrap source": "insufficient_or_stale",
            "Non-trading recent bootstrap bar": "nontrading_recent_bar",
            "Bootstrap session dates disagree": "session_mismatch",
            "Bootstrap price bases disagree": "price_basis_mismatch",
        }
        raise BootstrapFailure(categories.get(reason, "source_quality_invalid")) from exc
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create; existing cache files are not replaced.
    with path.open("x", encoding="utf-8", newline="") as output:
        result.to_csv(output, index=False)
    return "staged_only"


def audit_pilot(root="data", now=None):
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("Timezone-aware instant required")
    markets = {}
    for market, baskets in BASKETS.items():
        cutoff = estimated_last_completed_session(market, now=instant)
        folder = Path(root) / ("history" if market == "KR" else "global_history")
        rows = []
        for theme, members in baskets.items():
            for symbol in members:
                path = folder / (symbol + ".csv")
                row = {"symbol": symbol, "theme": theme, "status": "missing", "date": None}
                if path.exists():
                    try:
                        raw = pd.read_csv(path)
                        clean = recent_valid_segment(raw, minimum_rows=241,
                                                     rounding_tolerance=1.0 if market == "KR" else 0.01)
                        if clean.empty:
                            row["status"] = "invalid"
                        else:
                            observed = pd.Timestamp(clean["date"].iloc[-1]).normalize()
                            row["date"] = observed.date().isoformat()
                            row["status"] = ("current" if observed == cutoff else
                                             "future" if observed > cutoff else "stale")
                    except (OSError, ValueError, TypeError, KeyError, pd.errors.ParserError):
                        row["status"] = "invalid"
                rows.append(row)
        count = sum(r["status"] == "current" for r in rows)
        markets[market] = {"expected_weekday": cutoff.date().isoformat(),
                           "current": count, "total": len(rows), "rows": rows}
    return {"checked_at": instant.isoformat(), "scope": "pilot_price_coverage_only",
            "status": "pass" if all(x["current"] == x["total"] for x in markets.values()) else "hold",
            "markets": markets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-kr", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    instant = datetime.now(timezone.utc)
    bootstrap = "not_requested"
    if args.bootstrap_kr:
        try:
            bootstrap = bootstrap_kr("data", instant)
        except BootstrapFailure as exc:
            bootstrap = "failed:" + str(exc)
        except Exception as exc:
            bootstrap = "failed:" + type(exc).__name__
    report = audit_pilot("data", now=instant)
    report["kr_bootstrap"] = bootstrap
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "pass":
        raise SystemExit("Pilot price coverage not ready; do not deploy")


if __name__ == "__main__":
    main()
