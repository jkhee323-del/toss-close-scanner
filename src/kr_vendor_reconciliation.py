"""Read-only reconciliation of archived invalid KRX bars against fresh provider responses.

NEVER edits historical CSVs. Vendor responses may themselves be invalid or on
a different corporate-action adjustment basis; any proposed replacement
requires manual review of price basis, splits and surrounding valid sessions.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .auto_update import _normalize_kr
from .data_quality_triage import NEEDED, diagnose_file
from .kr_naver_provider import fetch_naver_review_window

FIELDS = ["open", "high", "low", "close", "volume"]


def _bar_json(row: pd.Series) -> str:
    values = pd.to_numeric(row[FIELDS], errors="coerce")
    return json.dumps({key: float(value) if pd.notna(value) and np.isfinite(value) else None
                       for key, value in values.items()}, allow_nan=False)


def invalid_row_mask(frame: pd.DataFrame) -> pd.Series:
    if len(frame.columns) != len(NEEDED) or set(frame.columns) != set(NEEDED):
        raise ValueError("History has missing or ambiguous OHLCV fields")
    values = frame[FIELDS].apply(pd.to_numeric, errors="coerce")
    high_gap = values[["open", "low", "close"]].max(axis=1) - values["high"]
    low_gap = values["low"] - values[["open", "high", "close"]].min(axis=1)
    bad = ~np.isfinite(values).all(axis=1) | values[["open", "high", "low", "close"]].le(0).any(axis=1)
    bad |= values["volume"].lt(0) | high_gap.gt(1.0) | low_gap.gt(1.0)
    return bad


def validate_vendor_row(row: pd.Series) -> bool:
    try:
        a = [float(row[k]) for k in FIELDS]
    except (KeyError, ValueError, TypeError):
        return False
    op, hi, lo, close, vol = a
    return (all(np.isfinite(a)) and min(op, hi, lo, close) > 0 and vol >= 0
            and hi + 1 >= max(op, lo, close) and lo - 1 <= min(op, hi, close))


def compare_history(
    symbol: str,
    original: pd.DataFrame,
    vendor: pd.DataFrame,
) -> list[dict]:
    """Classify invalid rows without ever filling or overwriting a source bar."""
    if len(original.columns) != len(NEEDED) or set(original.columns) != set(NEEDED):
        return [{"symbol": symbol, "date": "", "status": "invalid_original_schema"}]
    data = original.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce").dt.normalize()
    if data["date"].isna().any() or data["date"].duplicated().any():
        return [{"symbol": symbol, "date": "", "status": "invalid_original_date",
                 "original": "", "provider": "", "neighbor_mismatch": ""}]
    data = data.sort_values("date")
    broken = data.loc[invalid_row_mask(data)]
    provider = vendor.copy()
    if not provider.empty:
        if len(provider.columns) != len(NEEDED) or set(provider.columns) != set(NEEDED):
            return [{"symbol": symbol, "date": "", "status": "invalid_provider_schema"}]
        provider["date"] = pd.to_datetime(provider["date"], errors="coerce").dt.normalize()
        if provider["date"].isna().any() or provider["date"].duplicated().any():
            return [{"symbol": symbol, "date": "", "status": "invalid_provider_dates"}]
        provider = provider.set_index("date")
    else:
        provider = pd.DataFrame()
    indexed = data.set_index("date")
    findings = []
    for day, row in broken.set_index("date").iterrows():
        item = {"symbol": symbol, "date": day.date().isoformat(),
                "original": _bar_json(row),
                "provider": "", "neighbor_mismatch": ""}
        if day not in provider.index:
            item["status"] = "provider_missing_session"
        else:
            replacement = provider.loc[day]
            item["provider"] = _bar_json(replacement)
            if not validate_vendor_row(replacement):
                item["status"] = "provider_also_invalid"
            else:
                # Compare two nearby, *unbroken* original sessions to the same
                # provider price basis. Disagreement flags corporate-action risk.
                neighbors = indexed.loc[
                    (indexed.index >= day - pd.Timedelta(days=10))
                    & (indexed.index <= day + pd.Timedelta(days=10))
                ]
                mismatch = False
                matched_neighbors = 0
                for other_day, other in neighbors.iterrows():
                    if other_day == day or other_day not in provider.index:
                        continue
                    if not validate_vendor_row(other):
                        continue
                    new_other = provider.loc[other_day]
                    if not validate_vendor_row(new_other):
                        continue
                    matched_neighbors += 1
                    orig_close, new_close = float(other["close"]), float(new_other["close"])
                    if abs(orig_close - new_close) > max(1.0, orig_close * 0.01):
                        mismatch = True
                item["neighbor_mismatch"] = mismatch
                item["neighbor_sessions_checked"] = matched_neighbors
                item["status"] = (
                    "price_basis_review_required" if mismatch or matched_neighbors < 2
                    else "vendor_valid_pending_manual_approval"
                )
        findings.append(item)
    return findings


def vendor_is_trustworthy(vendor: pd.DataFrame) -> bool:
    """Reject blank/zero-only feeds (e.g., failed KRX login) before comparison."""
    if vendor is None or vendor.empty or len(vendor.columns) != len(NEEDED) or set(vendor.columns) != set(NEEDED):
        return False
    dates = pd.to_datetime(vendor["date"], errors="coerce", utc=True).dt.normalize()
    if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:
        return False
    valid = vendor.apply(validate_vendor_row, axis=1)
    # At least two genuine neighboring observations and most rows credible.
    return bool(valid.sum() >= 2 and valid.mean() >= 0.80)


def fetch_kr_vendor(symbol: str, first_bad: pd.Timestamp, last_bad: pd.Timestamp) -> pd.DataFrame:
    if not (os.getenv("KRX_ID") and os.getenv("KRX_PW")):
        raise PermissionError("KRX_ID and KRX_PW secrets are required for archived KRX price checks")
    from pykrx import stock
    start = (first_bad - pd.Timedelta(days=12)).strftime("%Y%m%d")
    end = (last_bad + pd.Timedelta(days=12)).strftime("%Y%m%d")
    return _normalize_kr(stock.get_market_ohlcv_by_date(start, end, symbol))


def audit(
    directory: Path,
    max_symbols: int | None = None,
    fetcher=fetch_kr_vendor,
    *,
    symbols: list[str] | None = None,
) -> pd.DataFrame:
    paths = [p for p in sorted(directory.glob("*.csv")) if diagnose_file(p) is not None]
    if symbols is not None:
        if max_symbols is not None or not symbols or len(set(symbols)) != len(symbols):
            raise ValueError("Use either distinct --symbols or --max-symbols")
        known = {path.stem for path in paths}
        if not set(symbols).issubset(known):
            raise ValueError("Every requested symbol must have a flagged history file")
        paths = [path for path in paths if path.stem in symbols]
    if max_symbols is not None:
        if max_symbols <= 0:
            raise ValueError("max_symbols must be positive")
        paths = paths[:max_symbols]
    # The current pykrx historical endpoint can return zero-filled prices when
    # KRX login is unavailable. Do not contact it or mislabel these as vendor
    # confirmation until authorized credentials have been configured.
    if fetcher is fetch_kr_vendor and not (os.getenv("KRX_ID") and os.getenv("KRX_PW")):
        return pd.DataFrame([
            {"symbol": path.stem, "date": "", "status": "krx_credentials_missing",
             "error": "Set authorized KRX_ID and KRX_PW as GitHub Actions secrets"}
            for path in paths
        ])
    results = []
    for i, path in enumerate(paths, 1):
        symbol = path.stem
        try:
            original = pd.read_csv(path)
            if original["date"].isna().any():
                raise ValueError("invalid original dates")
            invalid = invalid_row_mask(original)
            days = pd.to_datetime(original.loc[invalid, "date"], errors="coerce").dropna()
            if days.empty:
                results.append({"symbol": symbol, "date": "", "status": "no_repairable_dates"})
                continue
            provider = fetcher(symbol, days.min(), days.max())
            if not vendor_is_trustworthy(provider):
                results.append({
                    "symbol": symbol,
                    "date": "",
                    "first_bad_date": str(days.min().date()),
                    "last_bad_date": str(days.max().date()),
                    "affected_rows": int(invalid.sum()),
                    "status": "vendor_unavailable_or_untrusted",
                    "error": "No sufficiently valid independent KRX bars; authentication or provider may be unavailable",
                })
                continue
            results.extend(compare_history(symbol, original, provider))
        except Exception as exc:
            results.append({"symbol": symbol, "date": "", "status": "provider_fetch_or_parse_error",
                            "error": f"{type(exc).__name__}: {str(exc)[:180]}"})
        if i % 10 == 0:
            print(f"Analyzed {i}/{len(paths)} flagged symbols", flush=True)
        time.sleep(0.12)
    return pd.DataFrame(results)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path("data/history"))
    parser.add_argument("--output", type=Path, default=Path("data/experiments/kr_vendor_reconciliation.csv"))
    parser.add_argument("--max-symbols", type=int, default=None)
    parser.add_argument("--symbols", nargs="+", help="Check specific flagged symbols, instead of the first files")
    parser.add_argument("--provider", choices=["krx", "naver"], default="krx")
    args = parser.parse_args()
    selected_fetcher = fetch_naver_review_window if args.provider == "naver" else fetch_kr_vendor
    report = audit(args.directory, max_symbols=args.max_symbols, fetcher=selected_fetcher, symbols=args.symbols)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(args.output, index=False)
    status = report["status"].value_counts().to_dict() if not report.empty else {}
    print(f"Vendor reconciliation provider={args.provider}: {len(report)} rows, statuses={json.dumps(status, ensure_ascii=False)}")
    print("No production or archived market prices were changed.")
    if report.empty:
        raise SystemExit("No invalid histories found or no diagnostic rows produced")
    # Only a valid replacement bar is evidence that an archived record might
    # be repairable. Provider zeros/missing sessions are NOT positive evidence.
    confirmed = report["status"].isin([
        "vendor_valid_pending_manual_approval",
        "price_basis_review_required",
    ]).sum()
    if not confirmed:
        raise SystemExit(
            f"BLOCKED: {args.provider.upper()} provided no valid replacement candidates. "
            "The report is diagnostic only; source records remain unchanged."
        )


if __name__ == "__main__":
    main()
