"""Coverage accounting must never mix older eligible scores into current rankings."""
import pandas as pd
from src import long_term_scanner as scanner


def fake_result(path, horizon):
    dates = {"005930": "2026-12-04", "000660": "2026-12-03", "AAPL": "2026-12-04"}
    if path.stem not in dates:
        return None
    return {"종목코드": path.stem, "기준일": dates[path.stem], "점수": 90 if path.stem == "000660" else 20,
            "기간수익률(%)": 1}


def test_korean_coverage_excludes_older_even_if_higher_score(tmp_path, monkeypatch):
    root = tmp_path / "history"
    root.mkdir()
    for symbol in ["005930", "000660", "000155"]:
        (root / (symbol + ".csv")).touch()
    monkeypatch.setattr(scanner, "analyze_stock", fake_result)
    ranked, report = scanner.get_recommendations_with_coverage("4", "KR", data_dir=tmp_path)
    assert ranked["종목코드"].tolist() == ["005930"]
    assert report["universe_size"] == 3
    assert report["ranked"] == report["older_eligible"] == report["ineligible"] == 1
    assert report["missing_history"] == 0
    assert report["excluded"]["older_eligible"] == ["000660"]
    assert report["eligible_by_session"] == {"2026-12-03": 1, "2026-12-04": 1}


def test_us_coverage_accounts_for_missing_configured_file(tmp_path, monkeypatch):
    root = tmp_path / "global_history"
    root.mkdir()
    pd.DataFrame({"ticker": ["AAPL", "MSFT", "INVALID"]}).to_csv(tmp_path / "us_universe.csv", index=False)
    for symbol in ["AAPL", "INVALID", "OUTSIDE"]:
        (root / (symbol + ".csv")).touch()
    monkeypatch.setattr(scanner, "analyze_stock", fake_result)
    ranked, report = scanner.get_recommendations_with_coverage("1", "US", data_dir=tmp_path)
    assert ranked["종목코드"].tolist() == ["AAPL"]
    assert report["universe_size"] == 3
    assert report["excluded"]["missing_history"] == ["MSFT"]
    assert report["excluded"]["ineligible"] == ["INVALID"]


def test_no_eligible_rows_preserves_denominator(tmp_path, monkeypatch):
    root = tmp_path / "history"
    root.mkdir()
    (root / "000155.csv").touch()
    monkeypatch.setattr(scanner, "analyze_stock", lambda *args: None)
    ranked, report = scanner.get_recommendations_with_coverage("2", "KR", data_dir=tmp_path)
    assert ranked.empty
    assert report["ranking_session"] is None
    assert report["universe_size"] == report["ineligible"] == 1
