from pathlib import Path
import json

import pytest

from src.valuation_research import multiples, relative_valuation, load_reviewed_inputs

DAY = "2026-12-01"


def record(symbol="A", cap=1000, earnings=100, equity=500, **extra):
    return dict(symbol=symbol, market="KR", currency="KRW", scope="parent_common_equity_all_classes",
                reviewed=True, price_date=DAY, fiscal_start="2025-01-01", fiscal_end="2025-12-31",
                filed="2026-03-16", market_cap=cap, common_net_income=earnings, common_book_equity=equity,
                price_source="https://example.org/price", financial_source="https://example.org/report", **extra)


def test_multiples():
    value = multiples(record(), "KR", DAY)
    assert value["pe"] == 10
    assert value["pb"] == 2
    assert value["risk"] is False


@pytest.mark.parametrize("change", [
    {"price_date": "2026-11-30"}, {"filed": DAY}, {"currency": "USD"}, {"reviewed": False},
    {"scope": "consolidated_with_minority"}, {"market_cap": 0}, {"market_cap": float("nan")},
    {"financial_source": "javascript:alert(1)"}, {"price_source": "https://user:password@example.org"},
    {"fiscal_start": "2025-10-01"},
])
def test_incompatible_records_excluded(change):
    row = record()
    row.update(change)
    assert multiples(row, "KR", DAY) is None


def test_nonpositive_financial_denominators():
    value = multiples(record(earnings=-10, equity=0), "KR", DAY)
    assert value["pe"] is None and value["pb"] is None and value["risk"]


def test_full_peer_coverage():
    rows = {s: record(s, cap) for s, cap in (("A", 1000), ("B", 2000), ("C", 3000))}
    values = relative_valuation(rows, rows, "KR", DAY)
    assert values["A"]["below_both_peer_medians"] is True
    assert values["B"]["below_both_peer_medians"] is False
    assert values["C"]["peer_pe_median"] == 20


def test_missing_peer_no_comparative_flag():
    rows = {"A": record()}
    values = relative_valuation(["A", "B", "C"], rows, "KR", DAY)
    assert values["A"]["below_both_peer_medians"] is None


def test_duplicate_input_rejected(tmp_path):
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps([record(), record()]))
    assert load_reviewed_inputs(path) == {}
    path.write_text(json.dumps([record()]))
    assert set(load_reviewed_inputs(path)) == {"A"}
    assert load_reviewed_inputs(tmp_path / "missing.json") == {}
