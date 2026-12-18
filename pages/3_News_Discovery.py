"""Independent experimental discovery page. No writes to shared scanner data."""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from time import time
import os

import streamlit as st

from src.long_term_scanner import analyze_stock
from src.market_freshness import session_notice
from src.fundamental_discovery import fetch_fundamentals
from src.disclosure_discovery import fetch_disclosures
from src.issuer_releases import fetch_releases
from src.news_discovery import WATCHLIST, discovery_rows, fetch_market

st.set_page_config(page_title="기업 종합 분석", page_icon="📰", layout="wide")
st.title("기업 종합 분석 · 투자 발굴")
live_enabled = os.getenv("ENABLE_RESEARCH_LIVE_PROVIDERS", "").strip() == "1"
if not live_enabled:
    st.info("배포 후보 미리보기: 외부 뉴스·공시·재무 조회는 연결과 이용 조건 검증 전 비활성화됩니다. 저장 주가 분석은 이용할 수 있습니다.")
st.page_link("pages/5_Investment_Board.py", label="투자 종목 발굴 통합 화면")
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
st.subheader("주가 기술적 분석")
st.caption("저장 일봉 기반의 20거래일 분석이며, 투자 수익률이나 상승 확률 예측이 아닙니다.")
directory = Path("data/history" if market == "KR" else "data/global_history")
technical_rows = []
for symbol, (name, _, _) in WATCHLIST[market].items():
    path = directory / f"{symbol}.csv"
    tech = analyze_stock(path, 20) if path.is_file() else None
    if tech is None:
        st.caption(f"{name}: 저장 데이터 부족 또는 유효성 검사 실패")
        continue
    notice = session_notice(tech["기준일"], market)
    technical_rows.append({"종목": name, "종목코드": symbol, "종가 기준일": tech["기준일"],
                           "기술 점수": tech["점수"], "20거래일 수익률(%)": tech["기간수익률(%)"],
                           "거래량 비율": tech["거래량비율"], "최신성": "갱신 확인 필요" if notice["warning"] else "추정 최신"})
if technical_rows:
    st.dataframe(technical_rows, hide_index=True, use_container_width=True)
st.divider()

@st.cache_data(ttl=3600, max_entries=4, show_spinner=False)
def lookup_financials(market, cutoff):
    return fetch_fundamentals(market, cutoff)

st.subheader("연간 실적 성장")
st.caption("연간 공시의 동일 계정·통화·연속 회계기간 비교. 최근 분기 또는 TTM 수치가 아닙니다.")
if market == "KR":
    st.caption("국내: 연결 사업보고서 기준 · 인증키 미설정 시 조회하지 않음. 과거 시점 재구성에는 사용하지 않습니다.")
cutoff = datetime.now(ZoneInfo("Asia/Seoul" if market == "KR" else "America/New_York")).date() - timedelta(days=1)
if st.button("연간 실적 조회", disabled=not live_enabled):
    with st.spinner("공식 재무 데이터 조회 중"):
        st.session_state["financial_result"] = (market, cutoff, lookup_financials(market, cutoff), time())
saved_fin = st.session_state.get("financial_result") if live_enabled else None
if saved_fin and saved_fin[:2] == (market, cutoff) and 0 <= time() - saved_fin[3] <= 3600:
    for symbol, item in saved_fin[2].items():
        with st.container(border=True):
            st.text(f"{item['name']} · {symbol}")
            if item["status"] != "ok":
                labels = {"not_configured": "OPENDART_API_KEY 설정 필요" if market == "KR" else "SEC_USER_AGENT 설정 필요", "blocked": "공급원 접근 제한", "empty": "비교 가능한 연간 자료 없음", "unavailable": "공급원 조회 실패"}
                st.caption(labels.get(item["status"], "자료 없음"))
                continue
            data = item["data"]
            for key, label in (("revenue", "매출"), ("operating_income", "영업이익"), ("net_income", "순이익")):
                pair = data["metrics"][key]
                if pair is None:
                    st.caption(f"{label}: 비교 가능 자료 부족")
                    continue
                cur, prev, growth = pair["current"], pair["previous"], pair["growth_pct"]
                pct = f"{growth:+.1f}%" if growth is not None else "증감률 미산정"
                st.text(f"{label}: {data['currency']} {cur['value']:,.0f} · {pct}")
                st.caption(f"당기 {cur['end']} / 전기 {prev['end']} · 전기 {data['currency']} {prev['value']:,.0f} · 공시일 {cur['filed']}")
            if data["operating_margin_pct"] is not None:
                st.text(f"연간 영업이익률: {data['operating_margin_pct']:.1f}%")
            st.link_button("공식 원자료 열기", data["source"])
else:
    st.caption("조회 버튼을 눌러 실적을 확인하세요." if live_enabled else "실적 조회 비활성화 상태")

st.divider()
st.subheader("공식 공시")
st.caption("DART/SEC 공시 제목과 원문 링크입니다. DART는 최근 5영업일 범위의 RSS만 제공합니다. 공시 자체를 호재 또는 악재로 판정하지 않습니다.")
if st.button("공시 조회", type="primary", disabled=not live_enabled):
    with st.spinner("공식 공시 조회 중"):
        st.session_state["disclosure_result"] = (market, days, lookup_disclosures(market, days), time())
disclosures = st.session_state.get("disclosure_result") if live_enabled else None
if disclosures and disclosures[:2] == (market, days) and 0 <= time() - disclosures[3] <= 1800:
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
    st.caption("공시 조회 버튼을 눌러 시작하거나 만료된 결과를 갱신하세요." if live_enabled else "공시 조회 비활성화 상태")

st.divider()
@st.cache_data(ttl=3600, max_entries=6, show_spinner=False)
def lookup_releases(market, days):
    return fetch_releases(market, days)

st.subheader("기업 공식 발표")
st.caption("삼성전자 및 엔비디아 공식 RSS · 회사의 자체 발표이며 독립적인 언론 보도나 확정 호재가 아닙니다.")
if st.button("기업 발표 조회", disabled=not live_enabled):
    with st.spinner("공식 RSS 조회 중"):
        st.session_state["issuer_result"] = (market, days, lookup_releases(market, days), time())
issuer = st.session_state.get("issuer_result") if live_enabled else None
if issuer and issuer[:2] == (market, days) and 0 <= time() - issuer[3] <= 3600:
    for symbol, item in issuer[2].items():
        with st.container(border=True):
            st.text(f"{item['name']} · {symbol}")
            if item["status"] != "ok":
                labels = {"empty": "조회 범위 내 발표 없음", "blocked": "공급원 요청 제한", "unavailable": "공급원 조회 실패"}
                st.caption(labels.get(item["status"], "조회 불가"))
            for release in item["releases"][:10]:
                st.text(release["title"])
                st.caption("기업 공식 발표 · 발행 " + release["published"])
                st.link_button("공식 발표 원문", release["url"])
else:
    st.caption("기업 발표 조회 버튼으로 확인하세요." if live_enabled else "기업 발표 조회 비활성화 상태")
st.divider()
st.subheader("기업 뉴스")
if st.button("뉴스 조회", disabled=not live_enabled):
    with st.spinner("기업별 뉴스 검색 중"):
        st.session_state["news_discovery_result"] = (market, days, lookup(market, days), time())
saved = st.session_state.get("news_discovery_result") if live_enabled else None
if not saved or saved[:2] != (market, days) or len(saved) != 4 or not 0 <= time() - saved[3] <= 1800:
    st.info("뉴스 조회 버튼을 눌러 분석을 시작하거나 만료된 결과를 갱신하세요." if live_enabled else "뉴스 조회 비활성화 상태")
    st.stop()

results = saved[2]
rows = discovery_rows(results)
for symbol, item in results.items():
    if item["status"] != "ok":
        labels = {"rate_limited": "공급원 요청 제한(429)", "access_denied": "공급원 접근 거부(403)",
                  "cooldown": "공급원 요청 제한 이후 대기 중", "timeout": "공급원 응답 시간 초과",
                  "transport_error": "공급원 연결 오류", "invalid_response": "공급원 응답 형식 오류"}
        detail = labels.get(item.get("reason"), "공급원 조회 실패") if item["status"] == "unavailable" else "조건에 맞는 뉴스 없음"
        st.warning(f"{item['name']} ({symbol}): {detail}")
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
