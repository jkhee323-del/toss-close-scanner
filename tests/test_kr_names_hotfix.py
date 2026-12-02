import sys
from types import SimpleNamespace

import pandas as pd
import pytest
from src import search

from src.search import load_kr_listing, search_kr


@pytest.fixture(autouse=True)
def no_live_cache(monkeypatch):
    monkeypatch.setattr(search, "_cached_krx_names", lambda: search._clean_kr_names(None))


def test_partial_market_failure_preserves_names(tmp_path, monkeypatch):
    pd.DataFrame({"Code": ["000660", "032350"], "Name": ["SK하이닉스", "롯데관광개발"],
                  "market": ["KOSPI", "KOSPI"]}).to_csv(tmp_path / "kr_names.csv", index=False)
    def listing(market):
        if market == "KOSPI":
            return pd.DataFrame({"Code": ["005930"], "Name": ["삼성전자"]})
        raise RuntimeError("unavailable")
    monkeypatch.setitem(sys.modules, "FinanceDataReader", SimpleNamespace(StockListing=listing))
    result = load_kr_listing(tmp_path)
    names = dict(zip(result.Code, result.Name))
    assert names == {"005930": "삼성전자", "000660": "SK하이닉스", "032350": "롯데관광개발"}
    offline = load_kr_listing(tmp_path, online=False)
    assert dict(zip(offline.Code, offline.Name)) == names


def test_description_fallback_and_invalid_name_rejection(tmp_path, monkeypatch):
    def listing(market):
        if market != "KRX-DESC":
            raise RuntimeError("unavailable")
        return pd.DataFrame({"Code": ["032350", "005930", "000660", "035420", "123456"],
                             "Name": ["롯데관광개발", "005930", None, " NAVER ", "fund"],
                             "Market": ["KOSPI", "KOSPI", "KOSPI", "KOSPI", "KONEX"]})
    monkeypatch.setitem(sys.modules, "FinanceDataReader", SimpleNamespace(StockListing=listing))
    pd.DataFrame({"symbol": ["005930", "000660"], "name": ["삼성전자", "SK하이닉스"]}).to_csv(tmp_path / "universe.csv", index=False)
    result = load_kr_listing(tmp_path)
    assert dict(zip(result.Code, result.Name)) == {"032350": "롯데관광개발", "035420": "NAVER", "005930": "삼성전자", "000660": "SK하이닉스"}
    assert any("032350" in str(item) for item in search_kr("롯데관광개발", result))


def test_all_providers_fail_without_overwriting_cache(tmp_path, monkeypatch):
    def unavailable(market):
        raise RuntimeError("unavailable")
    monkeypatch.setitem(sys.modules, "FinanceDataReader", SimpleNamespace(StockListing=unavailable))
    path = tmp_path / "kr_names.csv"
    path.write_text("Code,Name,market\n032350,롯데관광개발,KOSPI\n", encoding="utf-8")
    before = path.read_bytes()
    assert load_kr_listing(tmp_path).iloc[0].Name == "롯데관광개발"
    assert path.read_bytes() == before


def test_public_cache_used_when_listing_unavailable(tmp_path, monkeypatch):
    def unavailable(market):
        raise RuntimeError("unavailable")
    monkeypatch.setitem(sys.modules, "FinanceDataReader", SimpleNamespace(StockListing=unavailable))
    monkeypatch.setattr(search, "_cached_krx_names", lambda: pd.DataFrame({
        "Code": ["032350", "005930"], "Name": ["롯데관광개발", "삼성전자"], "market": ["KOSPI", "KOSPI"]}))
    result = load_kr_listing(tmp_path)
    assert dict(zip(result.Code, result.Name))["032350"] == "롯데관광개발"
    assert dict(zip(load_kr_listing(tmp_path, online=False).Code,
                    load_kr_listing(tmp_path, online=False).Name))["005930"] == "삼성전자"
