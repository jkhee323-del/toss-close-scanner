"""Deployment-candidate UI checks with all unverified external lookups disabled."""
from pathlib import Path

import pytest
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("ENABLE_RESEARCH_LIVE_PROVIDERS", "OPENDART_API_KEY", "SEC_USER_AGENT",
                 "REVIEWED_VALUATION_PATH"):
        monkeypatch.delenv(name, raising=False)
    def forbidden(*args, **kwargs):
        pytest.fail("Preview must not contact an unverified external provider")
    monkeypatch.setattr(requests.sessions.Session, "request", forbidden)
    st.cache_data.clear()


@pytest.mark.parametrize("page", ["pages/3_News_Discovery.py", "pages/4_Theme_Discovery.py",
                                  "pages/5_Investment_Board.py"])
def test_research_preview_runs_both_markets(page):
    # Start the selected page directly. Native multipage registration and links
    # are also checked when opening the preview from the existing entrypoint.
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    app.query_params.update({"m": "us", "d": "0", "sym": "AAPL", "rep": "1"})
    app.switch_page(page).run()
    for market in ("KR", "US"):
        app.radio[0].set_value(market).run()
        assert not app.exception, [x.message for x in app.exception]
        assert not app.error, [x.value for x in app.error]
        assert app.title
        if page.endswith("3_News_Discovery.py"):
            labels = {"연간 실적 조회", "공시 조회", "기업 발표 조회", "뉴스 조회"}
            assert {b.label for b in app.button} >= labels
            assert all(b.disabled for b in app.button if b.label in labels)
        if page.endswith("5_Investment_Board.py"):
            values = [str(m.value) for m in app.metric]
            assert values[1:] == ["0", "0", "0"]


@pytest.mark.parametrize("page", ["pages/3_News_Discovery.py", "pages/5_Investment_Board.py"])
def test_disabled_preview_cannot_reuse_external_results_or_read_valuation(page, monkeypatch):
    from datetime import date, timedelta
    from time import time
    from zoneinfo import ZoneInfo
    from datetime import datetime
    import src.valuation_research as valuation

    def forbidden(*args, **kwargs):
        pytest.fail("Disabled preview attempted to read a valuation file")
    monkeypatch.setattr(valuation, "load_reviewed_inputs", forbidden)
    monkeypatch.setenv("REVIEWED_VALUATION_PATH", "/not-an-approved-input.json")
    monkeypatch.setenv("ENABLE_RESEARCH_LIVE_PROVIDERS", "0")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    # Deliberately invalid old payloads would fail if consumed.
    cutoff = datetime.now(ZoneInfo("Asia/Seoul")).date() - timedelta(days=1)
    app.session_state["financial_result"] = ("KR", cutoff, object(), time())
    app.session_state["disclosure_result"] = ("KR", 7, object(), time())
    app.session_state["issuer_result"] = ("KR", 3, object(), time())
    app.session_state["news_discovery_result"] = ("KR", 3, object(), time())
    app.switch_page(page).run()
    assert not app.exception, [x.message for x in app.exception]
    assert not app.error
    if page.endswith("5_Investment_Board.py"):
        assert [str(m.value) for m in app.metric][1:] == ["0", "0", "0"]
