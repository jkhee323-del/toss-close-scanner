"""Independent experimental discovery page. No writes to shared scanner data."""
from pathlib import Path
from time import time

import streamlit as st

from src.long_term_scanner import analyze_stock
from src.disclosure_discovery import fetch_disclosures
from src.news_discovery import WATCHLIST, discovery_rows, fetch_market

st.set_page_config(page_title="뉴스 기반 종목 발굴", page_icon="📰", layout="wide")
st.title("뉴스 기반 종목 발굴")
st.caption("실험용 · 국내/미국 각 3종목 · 증권사 인증 불필요")
st.info("뉴스 제목의 단서를 분류하는 연구 화면입니다. 뉴스 관심 순위는 매수 추천이나 상승 확률이 아닙니다. 기사 본문과 공식 공시를 확인하세요.")
st.caption("데이터: GDELT Project (https://www.gdeltproject.org/) · 발견 시각은 기사 발행 시각과 다를 수 있습니다.")

@st.cache_data(ttl=1800, max_entries=6, show_spinner=False)
def lookup(market, days):
    return fetch_market(market, days)

@st.cache_data(ttl=1800, max_entries=6, show_spinner=False)
def lookup_disclosures(market, days):
    return fetch_disclosures(market, days)

market = st.radio("시장", ["KR", "US"], format_func=lambda s: "국내" if s == "KR" else "미국", horizontal=True)
days = st.selectbox("뉴스 검색 기간", [1, 3, 7], index=1, format_func=lambda n: f"최근 {n}일")
st.caption("대상: " + ", ".join(item[0] for item in WATCHLIST[market].values()))
st.subheader("공식 공시")
st.caption("DART/SEC 공시 제목과 원문 링크입니다. 공시 자체를 호재 또는 악재로 판정하지 않습니다.")
if st.button("공시 조회", type="primary"):
    with st.spinner("공식 공시 조회 중"):
        st.session_state["disclosure_result"] = (market, days, lookup_disclosures(market, days), time())
disclosures = st.session_state.get("disclosure_result")
if disclosures and disclosures[:2] == (market, days) and time() - disclosures[3] <= 1800:
    for symbol, item in disclosures[2].items():
        with st.container(border=True):
            st.text(f"{item['name']} · {symbol}")
            if item["status"] != "ok":
                status = {"empty": "조회 기간 내 확인 가능한 공시 없음", "rate_limited": "공급원 요청 제한", "not_configured": "SEC_USER_AGENT 설정 필요", "unavailable": "공급원 조회 실패"}
                st.caption(status.get(item["status"], "조회 불가"))
            for filing in item["filings"][:10]:
                st.text(filing["title"])
                st.caption(filing["source"] + " · " + filing["timestamp"])
                st.link_button("공시 원문 열기", filing["url"])
else:
    st.caption("공시 조회 버튼을 눌러 시작하거나 만료된 결과를 갱신하세요.")

st.divider()
st.subheader("기업 뉴스")
if st.button("뉴스 조회"):
    with st.spinner("기업별 뉴스 검색 중"):
        st.session_state["news_discovery_result"] = (market, days, lookup(market, days), time())
saved = st.session_state.get("news_discovery_result")
if not saved or saved[:2] != (market, days) or len(saved) != 4 or time() - saved[3] > 1800:
    st.info("뉴스 조회 버튼을 눌러 분석을 시작하거나 만료된 결과를 갱신하세요.")
    st.stop()

results = saved[2]
rows = discovery_rows(results)
for symbol, item in results.items():
    if item["status"] != "ok":
        st.warning(f"{item['name']} ({symbol}): " + ("공급원 조회 실패" if item["status"] == "unavailable" else "조건에 맞는 뉴스 없음"))
if not rows:
    st.warning("검토할 뉴스가 없습니다. 임의 종목을 생성하지 않습니다.")
    st.stop()

st.subheader("오늘의 뉴스 검토 후보")
st.caption("종목별 최대 50건 조회 결과 안에서 매체 수와 중복 제거된 기사 수에 따른 관심 순서입니다. 같은 사건의 재보도는 남을 수 있습니다.")
directory = Path("data/history" if market == "KR" else "data/global_history")
for row in rows:
    with st.container(border=True):
        st.subheader(f"{row['name']} · {row['symbol']}")
        st.text(row["label"])
        a, b, c, d = st.columns(4)
        a.metric("기사 수", row["articles"])
        b.metric("매체 수", row["domains"])
        c.metric("긍정 단서", row["positive"])
        d.metric("위험 단서", row["risk"])
        if row["uncertain"]:
            st.warning(f"추가 확인이 필요한 기사 {row['uncertain']}건")
        path = directory / f"{row['symbol']}.csv"
        technical = analyze_stock(path, 20) if path.is_file() else None
        if technical:
            st.caption(f"기존 기술적 분석 (별도 지표): {technical['점수']}/100 · 저장 종가 기준일 {technical['기준일']} · 상승 확률 아님")
        else:
            st.caption("기술적 분석: 유효한 저장 데이터 부족")
        with st.expander("기사별 선정 근거와 위험 단서", expanded=True):
            for article in results[row["symbol"]]["articles"][:8]:
                st.text(article.title)
                st.caption(f"{article.domain} · GDELT 발견 {article.seen_at:%Y-%m-%d %H:%M} UTC · {article.signal} · " + (", ".join(article.events) or "기타"))
                st.link_button("원문 열기", article.url)
                st.divider()

st.caption("공시·재무·산업 분석 및 뉴스 기반 투자 성과는 아직 검증되지 않았습니다. 실험실 내부용이며 공개 운영 전 기사 이용 조건을 확인해야 합니다.")
