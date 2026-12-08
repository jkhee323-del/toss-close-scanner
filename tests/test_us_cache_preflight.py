from hashlib import sha256
import json

import pandas as pd
import pytest

from src.us_cache_preflight import main, preflight


SESSION = "2026-12-04"
SYMBOLS = ["ALPHA", "BETA"]


@pytest.fixture
def setup_bundle(tmp_path):
    root, bundle = tmp_path / "baseline", tmp_path / "bundle"
    (root / "global_history").mkdir(parents=True)
    bundle.mkdir()
    pd.DataFrame({"ticker": SYMBOLS, "name": ["Issuer - Common Stock"] * 2,
                  "country": ["미국"] * 2}).to_csv(root / "us_universe.csv", index=False)
    frame = pd.DataFrame({"date": pd.bdate_range(end=SESSION, periods=260),
                          "open": 10, "high": 11, "low": 9, "close": 10, "volume": 1000})
    for symbol in SYMBOLS:
        frame.to_csv(bundle / f"{symbol}.csv", index=False)
    manifest = {"schema_version": 1, "use": "private-research-cache", "session": SESSION,
                "currency": "USD", "price_basis": "unadjusted-regular-session",
                "provider": "synthetic test", "authorization_reference": "fixture-only", "files": {}}
    return root, bundle, manifest, frame


def _digest(bundle, manifest):
    for symbol in SYMBOLS:
        manifest["files"][symbol] = sha256((bundle / f"{symbol}.csv").read_bytes()).hexdigest()
    payload = json.dumps(manifest).encode()
    (bundle / "manifest.json").write_bytes(payload)
    return sha256(payload).hexdigest()


def _calendar(root, frame):
    path = root.parent / "calendar.txt"
    path.write_text("".join(d.date().isoformat() + "\n" for d in frame["date"]), encoding="utf-8")
    return path, sha256(path.read_bytes()).hexdigest()


def test_cli_preflights_all_approved_files_without_writes(setup_bundle, capsys):
    root, bundle, manifest, frame = setup_bundle
    calendar, cal_digest = _calendar(root, frame)
    digest = _digest(bundle, manifest)
    main(["--root", str(root), "--bundle", str(bundle), "--session", SESSION,
          "--approved-manifest-sha256", digest, "--reviewed-symbols", *SYMBOLS,
          "--session-calendar", str(calendar), "--approved-calendar-sha256", cal_digest])
    out = json.loads(capsys.readouterr().out)
    assert out["validated"] == [{"symbol": symbol, "rows": 260} for symbol in SYMBOLS]
    assert out["checked_session_count"] == 260
    assert out["files_written"] == 0 and not out["public_display_authorized_by_preflight"]
    assert not list((root / "global_history").iterdir())


@pytest.mark.parametrize("fault, message", [
    ("manifest", "approved digest"), ("file", "approved digest"), ("scope", "private cache"),
    ("missing", "reviewed list"), ("existing", "destination already exists"),
    ("stale", "last date mismatch"), ("future", "last date mismatch"),
    ("price", "inconsistent OHLC"), ("infinite", "invalid OHLCV"),
    ("extra_field", "number of CSV fields"),
    ("link", "non-symlink"), ("basis", "private cache"),
])
def test_rejects_invalid_or_unapproved_bundle_as_a_whole(setup_bundle, fault, message):
    root, bundle, manifest, frame = setup_bundle
    calendar, cal_digest = _calendar(root, frame)
    f = bundle / "BETA.csv"
    if fault in {"stale", "future", "price", "infinite"}:
        if fault == "stale":
            frame = frame.iloc[:-1]
        elif fault == "future":
            frame["date"] += pd.offsets.BDay(1)
        elif fault == "price":
            frame["close"] = 11.5
        else:
            frame["volume"] = float("inf")
        frame.to_csv(f, index=False)
    if fault == "scope":
        manifest["use"] = "public-display"
    if fault == "basis":
        manifest["price_basis"] = "adjusted"
    if fault == "extra_field":
        f.write_text(f.read_text().rstrip("\n") + ",extra\n")
    digest = _digest(bundle, manifest)
    if fault == "manifest":
        digest = "0" * 64
    if fault == "file":
        f.write_bytes(f.read_bytes() + b"\n")
    if fault == "existing":
        (root / "global_history/BETA.csv").write_bytes(b"existing")
    if fault == "link":
        f.unlink()
        f.symlink_to(bundle / "ALPHA.csv")
    reviewed = SYMBOLS[:1] if fault == "missing" else SYMBOLS
    before = {p.name: p.read_bytes() for p in (root / "global_history").iterdir()}
    with pytest.raises(ValueError, match=message):
        preflight(root, bundle, digest, SESSION, reviewed, session_calendar=calendar,
                  approved_calendar_sha256=cal_digest)
    assert before == {p.name: p.read_bytes() for p in (root / "global_history").iterdir()}

@pytest.mark.parametrize("fault, message", [
    ("substituted", "missing or unexpected dates"), ("deleted", "missing or unexpected dates"),
    ("unapproved_calendar", "calendar differs from"), ("duplicate_calendar", "unique ascending dates"),
    ("calendar_in_bundle", "independent of the vendor bundle"),
])
def test_requires_complete_sessions_from_independent_calendar(setup_bundle, fault, message):
    root, bundle, manifest, frame = setup_bundle
    calendar, cal_digest = _calendar(root, frame)
    if fault == "substituted":
        monday = pd.Timestamp("2026-11-09")
        frame.loc[frame["date"] == monday, "date"] = pd.Timestamp("2026-11-07")
        frame.sort_values("date").to_csv(bundle / "BETA.csv", index=False)
    if fault == "deleted":
        frame.drop(index=10).to_csv(bundle / "BETA.csv", index=False)
    if fault == "unapproved_calendar":
        cal_digest = "0" * 64
    if fault == "duplicate_calendar":
        rows = calendar.read_text().splitlines()
        rows[10] = rows[9]
        calendar.write_text("\n".join(rows) + "\n", encoding="utf-8")
        cal_digest = sha256(calendar.read_bytes()).hexdigest()
    if fault == "calendar_in_bundle":
        calendar = calendar.rename(bundle / calendar.name)
    digest = _digest(bundle, manifest)
    with pytest.raises(ValueError, match=message):
        preflight(root, bundle, digest, SESSION, SYMBOLS, session_calendar=calendar,
                  approved_calendar_sha256=cal_digest)
    assert not list((root / "global_history").iterdir())
