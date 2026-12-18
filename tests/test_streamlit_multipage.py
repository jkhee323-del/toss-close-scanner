"""Execute both deployment entrypoints and every market/horizon without network."""
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import FinanceDataReader as fdr
    import yfinance as yf
    import requests
    def forbidden(*args, **kwargs):
        pytest.fail("Default scanner contacted an external provider")
    monkeypatch.setattr(fdr, "StockListing", forbidden)
    monkeypatch.setattr(yf, "download", forbidden)
    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
    for key in ("KRX_ID", "KRX_PW", "KRX_FLOW_SNAPSHOT", "KIS_CVD_CAPTURE_DIR"):
        monkeypatch.delenv(key, raising=False)
    st.cache_data.clear()


def assert_healthy(app):
    assert not app.exception, [x.message for x in app.exception]
    assert not app.error, [x.value for x in app.error]


@pytest.mark.parametrize("entrypoint", ["app.py", "main.py"])
def test_both_entrypoints_cover_markets_tabs_reports_and_horizons(entrypoint):
    original = (ROOT / "data/global_candidates.csv").read_bytes()
    app = AppTest.from_file(str(ROOT / entrypoint), default_timeout=120)
    for market, symbol in (("kr", "005930"), ("us", "AAPL")):
        for offset in range(4):
            app.query_params.clear()
            app.query_params.update({"m": market, "d": str(offset), "sym": symbol, "rep": "1"})
            app.run()
            assert_healthy(app)
            assert app.get("plotly_chart")
            assert any("분석할 체결 자료가 없습니다" in x.value for x in app.info)
            assert any("실시간 자동 연결은 아직 검증되지" in x.value for x in app.caption)
    app.switch_page("pages/1_중장기 투자.py").run()
    assert_healthy(app)
    assert any("상승 예측 모델은 검증 중" in x.value for x in app.info)
    app.button[0].click().run()
    for market in ("🇰🇷 한국", "🇺🇸 미국"):
        app.radio[0].set_value(market)
        for horizon in ("1", "2", "3", "4"):
            app.selectbox[0].set_value(horizon).run()
            assert_healthy(app)
            assert len(app.dataframe[0].value) == 10
            assert app.metric[0].label == "분석 기준일"
            if market == "🇰🇷 한국":
                assert any("인증 설정이 없습니다" in x.value for x in app.warning)
    app.switch_page("pages/0_종가매매.py").run()
    assert_healthy(app)
    assert (ROOT / "data/global_candidates.csv").read_bytes() == original


def test_bad_candidate_cache_stops_recommendations(monkeypatch):
    import src.global_cache_validation as validation
    def reject(*args, **kwargs):
        raise ValueError("test mismatched ticker price")
    monkeypatch.setattr(validation, "validate_global_candidates", reject)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    app.query_params["m"] = "us"
    app.run()
    assert not app.exception
    assert any("추천을 중단" in x.value for x in app.error)
    assert not app.get("plotly_chart")


@pytest.mark.parametrize("entrypoint", ["app.py", "main.py"])
def test_new_research_pages_registered_and_available_offline(entrypoint):
    app = AppTest.from_file(str(ROOT / entrypoint), default_timeout=120).run()
    for page in ("pages/5_Investment_Board.py", "pages/3_News_Discovery.py", "pages/4_Theme_Discovery.py"):
        app.switch_page(page).run()
        assert_healthy(app)
        for market in ("KR", "US"):
            app.radio[0].set_value(market).run()
            assert_healthy(app)
            assert app.title
    app.switch_page("pages/5_Investment_Board.py").run()
    # Offline evidence must not silently become news or financial growth.
    values = [metric.value for metric in app.metric]
    assert values[1:] == ["0", "0", "0"]


def test_experimental_cvd_labels_partial_capture_on_scanner_entrypoint(tmp_path, monkeypatch):
    # Synthetic, side-labelled executions, intentionally starting mid-session.
    path = tmp_path / "cvd-005930.csv"
    rows = pd.DataFrame({
        "timestamp": ["2026-12-04T13:00:00+09:00", "2026-12-04T13:00:01+09:00"],
        "volume": [5, 4], "price": [100, 101], "aggressor_side": ["buy", "sell"],
        "accumulated_volume": [35, 39], "symbol": ["005930"] * 2,
        "source": ["KIS_KRX_H0STCNT0"] * 2,
    })
    rows.to_csv(path, index=False)
    original = path.read_bytes()
    monkeypatch.setenv("KIS_CVD_CAPTURE_DIR", str(tmp_path))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    app.query_params.update({"m": "kr", "sym": "005930"})
    app.run()
    assert_healthy(app)
    assert any("30주" in x.value and "장 종료까지" in x.value for x in app.caption)
    value = next(x.value for x in app.metric if x.label == "파일 범위 마지막 CVD(수량)")
    assert value == "1"
    assert path.read_bytes() == original
