"""Read-only historical Korean vendor reconciliation guards."""
from __future__ import annotations

import pandas as pd
import pytest

from src.kr_vendor_reconciliation import (
    audit, compare_history, fetch_kr_vendor, invalid_row_mask, validate_vendor_row,
    vendor_is_trustworthy,
)


def _bars():
    days = pd.bdate_range("2023-05-01", periods=26)
    original = pd.DataFrame({
        "date": days,
        "open": [100.0] * 26,
        "high": [105.0] * 26,
        "low": [98.0] * 26,
        "close": [102.0] * 26,
        "volume": [10000] * 26,
    })
    return original


def test_valid_provider_can_be_proposed_but_never_rewrites_original(tmp_path):
    good = _bars()
    corrupted = good.copy()
    corrupted.loc[10, ["open", "high", "low", "close"]] = 0
    original_file = tmp_path / "000100.csv"
    corrupted.to_csv(original_file, index=False)
    before = original_file.read_bytes()
    result = audit(tmp_path, fetcher=lambda symbol, start, end: good.copy())
    assert len(result) == 1
    assert result.iloc[0]["status"] == "vendor_valid_pending_manual_approval"
    assert result.iloc[0]["neighbor_sessions_checked"] >= 2
    assert original_file.read_bytes() == before


def test_price_basis_divergence_blocks_automatic_replacement():
    original = _bars()
    original.loc[10, ["open", "high", "low", "close"]] = 0
    vendor = _bars()
    vendor.loc[9, ["open", "high", "low", "close"]] = [200, 205, 198, 202]
    result = compare_history("000100", original, vendor)
    assert result[0]["status"] == "price_basis_review_required"
    assert bool(result[0]["neighbor_mismatch"])


def test_provider_zero_prices_must_not_be_accepted():
    original = _bars()
    original.loc[10, ["open", "high", "low", "close"]] = 0
    vendor = _bars()
    vendor.loc[10, ["open", "high", "low", "close"]] = 0
    result = compare_history("000100", original, vendor)
    assert result[0]["status"] == "provider_also_invalid"
    assert not validate_vendor_row(vendor.iloc[10])


def test_missing_vendor_session_is_recorded():
    original = _bars()
    original.loc[10, ["open", "high", "low", "close"]] = 0
    vendor = _bars().drop(index=10)
    result = compare_history("000100", original, vendor)
    assert result[0]["status"] == "provider_missing_session"


def test_negative_volume_and_invalid_high_are_detected():
    data = _bars()
    data.loc[2, "volume"] = -1
    data.loc[3, "high"] = 80
    assert invalid_row_mask(data).sum() == 2


@pytest.mark.parametrize("field", ["open", "high", "low", "close", "volume"])
def test_nonfinite_original_is_included_in_repair_report(field):
    import json

    original = _bars()
    original.loc[10, field] = float("inf")
    assert invalid_row_mask(original).sum() == 1
    [result] = compare_history("000100", original, _bars())
    assert result["status"] == "vendor_valid_pending_manual_approval"
    assert json.loads(result["original"])[field] is None
    assert "Infinity" not in result["original"]


@pytest.mark.parametrize("kind", ["duplicate_date", "invalid_date", "extra_column"])
def test_ambiguous_provider_cannot_supply_replacement_evidence(kind):
    vendor = _bars()
    original = _bars()
    original.loc[10, "open"] = 0
    if kind == "duplicate_date":
        vendor.loc[3, "date"] = vendor.loc[2, "date"]
    elif kind == "invalid_date":
        vendor.loc[3, "date"] = pd.NaT
    else:
        vendor["close.1"] = vendor["close"]
    assert not vendor_is_trustworthy(vendor)
    [result] = compare_history("000100", original, vendor)
    assert result["status"].startswith("invalid_provider")


def test_targeted_review_fetches_only_requested_flagged_symbol(tmp_path):
    calls = []
    broken = _bars()
    broken.loc[10, "open"] = 0
    for symbol in ["000100", "005420"]:
        broken.to_csv(tmp_path / f"{symbol}.csv", index=False)
    def fetcher(symbol, start, end):
        calls.append(symbol)
        return _bars()
    report = audit(tmp_path, fetcher=fetcher, symbols=["005420"])
    assert calls == ["005420"]
    assert report["symbol"].tolist() == ["005420"]
    with pytest.raises(ValueError):
        audit(tmp_path, fetcher=fetcher, symbols=["../005420"])


def test_login_failed_all_zero_vendor_is_untrusted(tmp_path):
    good = _bars()
    broken = good.copy()
    broken.loc[10, ["open", "high", "low", "close"]] = 0
    path = tmp_path / "000100.csv"
    broken.to_csv(path, index=False)
    all_zero = good.copy()
    all_zero[["open", "high", "low", "close", "volume"]] = 0
    assert not vendor_is_trustworthy(all_zero)
    before = path.read_bytes()
    out = audit(tmp_path, fetcher=lambda sym, first, last: all_zero)
    assert len(out) == 1
    assert out.iloc[0]["status"] == "vendor_unavailable_or_untrusted"
    assert out.iloc[0]["affected_rows"] == 1
    assert path.read_bytes() == before


def test_vendor_missing_or_sparse_is_not_approved():
    assert not vendor_is_trustworthy(pd.DataFrame())
    one = _bars().iloc[:1].copy()
    assert not vendor_is_trustworthy(one)
    valid = _bars()
    assert vendor_is_trustworthy(valid)


@pytest.mark.parametrize("present", [False, True])
def test_unverified_krx_source_is_blocked_even_with_credentials(tmp_path, monkeypatch, present):
    for key in ("KRX_ID", "KRX_PW"):
        if present:
            monkeypatch.setenv(key, "synthetic-not-a-credential")
        else:
            monkeypatch.delenv(key, raising=False)
    original = _bars()
    original.loc[7, ["open", "high", "low", "close"]] = 0
    path = tmp_path / "000100.csv"
    original.to_csv(path, index=False)
    original_bytes = path.read_bytes()
    report = audit(tmp_path)
    assert report.iloc[0]["status"] == "krx_source_unverified"
    assert not {"provider", "original"} & set(report.columns)
    with pytest.raises(PermissionError, match="cannot confirm an official KRX bar"):
        fetch_kr_vendor("000100", original.at[7, "date"], original.at[7, "date"])
    assert path.read_bytes() == original_bytes
