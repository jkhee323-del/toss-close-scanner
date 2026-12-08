"""Offline preflight for an independently approved, private US cache bundle.

This command never installs files, fetches data, grants data rights, or enables
publication. An authorized reviewer must supply both the approved manifest
and independent regular-session calendar digests.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

import pandas as pd

from .long_term_scanner import analyze_stock
from .data_integrity_audit import check_ohlcv_quality

_COLUMNS = ["date", "open", "high", "low", "close", "volume"]


def _read_bounded(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Input must be a regular non-symlink file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Input file exceeds maximum size")
    return data


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest key")
        result[key] = value
    return result


def _reviewed(root: Path, symbols: list[str]) -> list[str]:
    if not 1 <= len(symbols) <= 24 or len(set(symbols)) != len(symbols) or not all(
        re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", s) for s in symbols
    ):
        raise ValueError("Expected 1-24 unique reviewed ticker codes")
    roster = pd.read_csv(root / "us_universe.csv", dtype=str, keep_default_na=False)
    if not {"ticker", "name", "country"}.issubset(roster.columns):
        raise ValueError("Roster schema incomplete")
    if roster["ticker"].duplicated().any():
        raise ValueError("Duplicate roster ticker")
    rows = roster.set_index("ticker")
    for symbol in symbols:
        if symbol not in rows.index:
            raise ValueError(f"{symbol}: ticker missing from baseline roster")
        row = rows.loc[symbol]
        label = row["name"].rsplit(" - ", 1)
        if row["country"] != "미국" or len(label) != 2 or not re.fullmatch(
            r"(?:(?:class [a-z0-9]+ )?(?:common stock|common shares|ordinary shares)"
            r"|american depositary (?:shares|receipts))(?: \([^)]*\))?", label[-1], re.I,
        ):
            raise ValueError(f"{symbol}: roster does not explicitly identify a US equity")
    return symbols


def _session_window(path: Path, digest: str, session: str) -> list[str]:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("An independently approved session calendar SHA-256 is required")
    raw = _read_bounded(path, 64_000)
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Session calendar differs from the approved digest")
    dates = raw.decode("utf-8").splitlines()
    if any(date.fromisoformat(day).isoformat() != day for day in dates):
        raise ValueError("Session calendar must use canonical YYYY-MM-DD dates")
    if len(dates) < 241 or dates[-1] != session or any(a >= b for a, b in zip(dates, dates[1:])):
        raise ValueError("Session calendar must contain at least 241 unique ascending dates ending on the confirmed session")
    return dates


def preflight(root: Path, bundle: Path, approved_manifest_sha256: str,
              session: str, reviewed_symbols: list[str], *, session_calendar: Path,
              approved_calendar_sha256: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{64}", approved_manifest_sha256):
        raise ValueError("An independently approved manifest SHA-256 is required")
    if date.fromisoformat(session).isoformat() != session:
        raise ValueError("Expected a confirmed exchange session in YYYY-MM-DD format")
    root, bundle = root.resolve(), bundle.resolve()
    if not (root / "global_history").is_dir():
        raise ValueError("Baseline global_history directory missing")
    if bundle == root or root in bundle.parents or bundle in root.parents:
        raise ValueError("Bundle and baseline must be separate directories")
    if session_calendar.resolve().is_relative_to(bundle):
        raise ValueError("Session calendar must be independent of the vendor bundle")
    expected_dates = _session_window(session_calendar, approved_calendar_sha256, session)
    manifest_bytes = _read_bounded(bundle / "manifest.json", 32_768)
    if sha256(manifest_bytes).hexdigest() != approved_manifest_sha256:
        raise ValueError("Manifest differs from the approved digest")
    manifest = json.loads(manifest_bytes, object_pairs_hook=_unique_object)
    if not isinstance(manifest, dict) or (
        manifest.get("schema_version"), manifest.get("use"), manifest.get("session"),
        manifest.get("currency"), manifest.get("price_basis"),
    ) != (1, "private-research-cache", session, "USD", "unadjusted-regular-session"):
        raise ValueError("Manifest is not for this session and approved private cache basis")
    if any(not isinstance(manifest.get(k), str) or not manifest[k].strip()
           for k in ("provider", "authorization_reference")):
        raise ValueError("Manifest must identify the provider and authorization record")
    chosen = _reviewed(root, reviewed_symbols)
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != set(chosen):
        raise ValueError("Manifest ticker set does not match the reviewed list")
    results = []
    for symbol in chosen:
        filename = f"{symbol}.csv"
        destination = root / "global_history" / filename
        if destination.exists() or destination.is_symlink():
            raise ValueError(f"{symbol}: destination already exists")
        raw = _read_bounded(bundle / filename, 2_000_000)
        if files[symbol] != sha256(raw).hexdigest():
            raise ValueError(f"{symbol}: file differs from the approved digest")
        reader = csv.reader(StringIO(raw.decode("utf-8")), strict=True)
        if next(reader, None) != _COLUMNS:
            raise ValueError(f"{symbol}: expected canonical OHLCV columns")
        rows = list(reader)
        if any(len(row) != len(_COLUMNS) for row in rows):
            raise ValueError(f"{symbol}: unexpected number of CSV fields")
        frame = pd.DataFrame(rows, columns=_COLUMNS)
        if not frame["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}", na=False).all():
            raise ValueError(f"{symbol}: invalid daily dates")
        issue, _ = check_ohlcv_quality(frame, rounding_tolerance=0)
        if issue:
            raise ValueError(f"{symbol}: {issue}")
        if len(frame) < 241 or frame["date"].iloc[-1] != session:
            raise ValueError(f"{symbol}: insufficient history or last date mismatch")
        window = frame.loc[frame["date"] >= expected_dates[0]]
        if window["date"].tolist() != expected_dates:
            raise ValueError(f"{symbol}: missing or unexpected dates in the approved session window")
        if analyze_stock(Path(filename), 240, history_frame=window) is None:
            raise ValueError(f"{symbol}: scanner rejected history")
        results.append({"symbol": symbol, "rows": len(frame)})
    return {"session": session, "validated": results, "files_written": 0,
            "checked_window_start": expected_dates[0], "checked_session_count": len(expected_dates),
            "public_display_authorized_by_preflight": False}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--approved-manifest-sha256", required=True)
    p.add_argument("--session", required=True)
    p.add_argument("--reviewed-symbols", nargs="+", required=True)
    p.add_argument("--session-calendar", type=Path, required=True)
    p.add_argument("--approved-calendar-sha256", required=True)
    a = p.parse_args(argv)
    print(json.dumps(preflight(a.root, a.bundle, a.approved_manifest_sha256,
                               a.session, a.reviewed_symbols, session_calendar=a.session_calendar,
                               approved_calendar_sha256=a.approved_calendar_sha256), ensure_ascii=False))


if __name__ == "__main__":
    main()
