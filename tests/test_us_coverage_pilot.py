import pandas as pd
import pytest
from src.us_coverage_pilot import missing_symbols, validate_pilot, pilot, classify_missing, select_reviewed_symbols


def raw(symbol, days=260):
    index = pd.bdate_range(end="2026-12-04", periods=days, name="Date")
    cols = pd.MultiIndex.from_product([["Open", "High", "Low", "Close", "Volume"], [symbol]])
    return pd.DataFrame([[100, 103, 99, 102, 10000]] * days, index=index, columns=cols)


def test_valid_pilot_requires_full_year_and_identity():
    frame = validate_pilot(raw("AAPL"), "AAPL", pd.Timestamp("2026-12-04"))
    assert len(frame) == 260
    with pytest.raises(ValueError, match="ticker_identity"):
        validate_pilot(raw("MSFT"), "AAPL", pd.Timestamp("2026-12-04"))
    with pytest.raises(ValueError, match="insufficient"):
        validate_pilot(raw("AAPL", 240), "AAPL", pd.Timestamp("2026-12-04"))


def test_selection_only_missing_bounded_safe_symbols(tmp_path):
    (tmp_path / "global_history").mkdir()
    pd.DataFrame({"ticker": ["AAPL", "MSFT", "NVDA", "../bad", "NOTE", "UNIT", "UNKNOWN"],
                  "name": ["Apple", "Microsoft - Common Stock", "Nvidia - Class A Common Stock",
                           "Unsafe - Common Stock", "Issuer - Senior Notes", "Issuer - Unit", "Unknown"],
                  "country": ["미국"] * 7}).to_csv(tmp_path / "us_universe.csv", index=False)
    (tmp_path / "global_history/AAPL.csv").touch()
    assert missing_symbols(tmp_path, 12) == ["MSFT", "NVDA"]
    assert missing_symbols(tmp_path, 12, ["MSFT", "MSFT"]) == ["NVDA"]
    assert missing_symbols(tmp_path, 12, ["MSFT", "NVDA"]) == []
    assert missing_symbols(tmp_path, 12, ["unknown"]) == ["MSFT", "NVDA"]
    assert classify_missing(tmp_path) == {"equity_label": ["MSFT", "NVDA"],
        "other_label": ["NOTE", "UNIT"], "unclassified": ["../bad", "UNKNOWN"]}
    with pytest.raises(ValueError):
        missing_symbols(tmp_path, 13)


def test_pilot_improves_only_disposable_cache_and_stops_on_empty(tmp_path):
    root = tmp_path / "global_history"
    root.mkdir()
    pd.DataFrame({"ticker": ["AAPL", "MSFT", "NVDA", "TSLA"],
                  "name": [s + " - Common Stock" for s in ("AAPL", "MSFT", "NVDA", "TSLA")],
                  "country": ["미국"] * 4}).to_csv(tmp_path / "us_universe.csv", index=False)
    validate_pilot(raw("AAPL"), "AAPL", pd.Timestamp("2026-12-04")).to_csv(root / "AAPL.csv", index=False)
    before = {p.name: p.read_bytes() for p in root.glob("*.csv")}
    calls = []
    def fetch(symbol):
        calls.append(symbol)
        return raw(symbol) if symbol == "MSFT" else pd.DataFrame()
    out = pilot(tmp_path, 12, fetch, now=pd.Timestamp("2026-12-05T12:00:00Z"), delay=0)
    assert calls == ["MSFT", "NVDA"]
    assert out["eligible"] == 1
    assert out["ranked_before"] == 1 and out["ranked_after_temporary"] == 2
    assert before == {p.name: p.read_bytes() for p in root.glob("*.csv")}


def test_duplicate_roster_is_not_silently_accepted(tmp_path):
    pd.DataFrame({"ticker": ["AAA", "AAA"], "name": ["A - Common Stock"] * 2,
                  "country": ["미국"] * 2}).to_csv(tmp_path / "us_universe.csv", index=False)
    with pytest.raises(ValueError, match="duplicate"):
        classify_missing(tmp_path)


def test_explicit_reviewed_selection_stays_bounded_and_eligible(tmp_path):
    history = tmp_path / "global_history"
    history.mkdir()
    symbols = [f"US{i:02}" for i in range(25)]
    pd.DataFrame({"ticker": symbols + ["NOTE", "AAPL"],
                  "name": [s + " - Common Stock" for s in symbols] +
                          ["Issuer - Senior Notes", "Apple - Common Stock"],
                  "country": ["미국"] * 27}).to_csv(tmp_path / "us_universe.csv", index=False)
    (history / "AAPL.csv").touch()
    assert select_reviewed_symbols(tmp_path, symbols[:22]) == symbols[:22]
    for bad in ([], symbols, ["US00", "US00"], ["NOTE"], ["AAPL"], ["UNKNOWN"]):
        with pytest.raises(ValueError):
            select_reviewed_symbols(tmp_path, bad)


def test_reviewed_pilot_combines_symbols_in_one_temporary_cache(tmp_path):
    history = tmp_path / "global_history"
    history.mkdir()
    symbols = ["AAPL", "MSFT", "NVDA", "TSLA"]
    pd.DataFrame({"ticker": symbols, "name": [s + " - Common Stock" for s in symbols],
                  "country": ["미국"] * len(symbols)}).to_csv(tmp_path / "us_universe.csv", index=False)
    validate_pilot(raw("AAPL"), "AAPL", pd.Timestamp("2026-12-04")).to_csv(history / "AAPL.csv", index=False)
    before = {p.name: p.read_bytes() for p in history.glob("*.csv")}
    out = pilot(tmp_path, fetch=raw, now=pd.Timestamp("2026-12-05T12:00:00Z"),
                delay=0, reviewed_symbols=["NVDA", "MSFT"])
    assert out["selection_mode"] == "reviewed"
    assert out["planned_symbols"] == ["NVDA", "MSFT"]
    assert out["eligible"] == 2 and out["ranked_after_temporary"] == 3
    assert out["production_price_files_written"] == 0
    assert before == {p.name: p.read_bytes() for p in history.glob("*.csv")}
    with pytest.raises(ValueError):
        pilot(tmp_path, fetch=raw, exclude=["TSLA"], reviewed_symbols=["MSFT"])
