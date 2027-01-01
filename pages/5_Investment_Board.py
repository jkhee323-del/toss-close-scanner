"""Combined research board: local price data plus fresh explicitly collected evidence."""
from datetime import datetime, timezone
from time import time
import os

import streamlit as st

from src.investment_board import build_research_board
from src.theme_discovery import BASKETS, scan_baskets
from src.valuation_research import load_reviewed_inputs, relative_valuation

st.set_page_config(page_title="투자 종목 발굴", page_icon="🔎", layout="wide")
st.title("투자 종목 발굴")
st.caption("실험용 · 국내/미국 각각 12종목 · 종목별 확인 가능한 근거만 표시")
st.info("주가 추세, 실적 성장, 뉴스 및 공시를 각각 검토하는 화면입니다. 종합 매수 점수와 미래 수익률은 검증 전 제공하지 않습니다.")
market = st.radio("시장", ["KR", "US"], format_func=lambda x: "국내" if x == "KR" else "미국", horizontal=True)

@st.cache_data(ttl=300, max_entries=4, show_spinner=False)
def price_data(market, bucket):
    return scan_baskets(market)

def recent(key, max_age, min_days=None):
    saved = st.session_state.get(key)
    if not saved or len(saved) != 4 or saved[0] != market:
        return {}
    age = time() - saved[3]
    if not 0 <= age <= max_age:
        return {}
    if min_days is not None and saved[1] < min_days:
        return {}
    return saved[2]

instant = datetime.now(timezone.utc)
themes = price_data(market, int(instant.timestamp() // 300))
news = recent("news_discovery_result", 1800, 3)
filings = recent("disclosure_result", 1800, 7)
financials = recent("financial_result", 3600)
rows = build_research_board(market, themes, news, filings, financials, instant)
# Optional reviewed data is not assumed to exist or to be independently certified.
valuation_path = os.getenv("REVIEWED_VALUATION_PATH", "").strip()
valuation_inputs = load_reviewed_inputs(valuation_path) if valuation_path else {}
valuations = {}
for members in BASKETS[market].values():
    valuations.update(relative_valuation(members, valuation_inputs, market, themes["expected_date"]))
for row in rows:
    value = valuations.get(row["symbol"])
    if value and row["price_date"] == value["price_date"]:
        row["valuation"] = value
        if value["below_both_peer_medians"]:
            row["flags"].append("동일 테마 저배수 검토")
    else:
        row["valuation"] = None

st.page_link("pages/3_News_Discovery.py", label="뉴스(3일 이상) · 공시(7일) · 연간 실적 조회하기")
st.page_link("pages/4_Theme_Discovery.py", label="테마별 분석")
st.caption("이 화면은 같은 브라우저 세션에서 최근 조회한 원자료만 재사용합니다. 새로 조회하거나 세션이 종료되면 자료가 비어 있을 수 있습니다.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("기준일 일봉", f"{sum(r['price_date'] is not None for r in rows)}/{len(rows)}")
c2.metric("실적 동반 성장", sum(r["financial_status"] == "실적 동반 성장" for r in rows))
c3.metric("기사 확인 기업", sum(r["news_status"] == "기사 확인" for r in rows))
c4.metric("공시 확인 기업", sum(r["filing_status"] == "공시 확인" for r in rows))
st.caption(f"추정 완료 거래일 {themes['expected_date']} · 휴장·갱신 지연 시 주가 후보가 제외될 수 있습니다.")

selection = st.radio("발굴 유형", ["전체", "주가 상승 추세 검토", "실적 성장 검토", "긍정 뉴스 원문 확인",
                                    "위험·상충 뉴스 확인", "공시 원문 확인", "동일 테마 저배수 검토"], horizontal=True)
selected = [r for r in rows if selection == "전체" or selection in r["flags"]]
if not selected:
    st.warning("조건에 맞는 검토 근거가 없습니다. 자료 미조회 또는 접근 제한일 수 있습니다.")
else:
    st.dataframe([{"종목": r["name"], "코드": r["symbol"], "테마": r["theme"],
                   "20거래일 수익률(%)": r["return_20d_pct"], "종가 기준일": r["price_date"],
                   "실적": r["financial_status"], "뉴스": r["news_status"], "긍정 단서": r["positive"],
                   "위험 단서": r["risk"], "추가 확인": r["uncertain"], "공시": r["filing_status"]}
                  for r in selected], hide_index=True, use_container_width=True)
    for row in selected:
        with st.expander(f"{row['name']} · {row['symbol']}"):
            st.text(" / ".join(row["flags"]) if row["flags"] else "현재 확인 가능한 검토 조건 없음")
            if row["news_evidence"]:
                for article in row["news_evidence"]:
                    st.text(article.title)
                    seen = article.seen_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
                    st.caption(f"{article.signal} · {article.domain} · GDELT 발견 {seen} UTC (발행 시각 아님)")
                    st.link_button("기사 원문", article.url)
                if not row["risk"] and not row["uncertain"]:
                    st.caption("조회된 제목에서 위험 단서를 찾지 못했지만, 위험이 없다는 뜻은 아닙니다.")
            else:
                st.caption(f"뉴스 근거: {row['news_status']}")
            if row["filing_evidence"]:
                for filing in row["filing_evidence"]:
                    st.text(filing["title"])
                    received = datetime.fromisoformat(filing["timestamp"]).astimezone(timezone.utc)
                    st.caption(f"{filing['source']} · {received:%Y-%m-%d %H:%M} UTC · 영향 방향 미판정")
                    st.link_button("공시 원문", filing["url"])
            else:
                st.caption(f"공시 근거: {row['filing_status']}")
            metrics = row["financial_metrics"]
            if metrics:
                st.text(f"연간 매출 {metrics['revenue_growth_pct']:+.1f}% · 영업이익 {metrics['operating_growth_pct']:+.1f}%")
                st.caption(f"회계연도 종료일: {metrics['fiscal_end']}")
            value = row["valuation"]
            if not value:
                st.caption("PER·PBR: 동일 기준의 검토된 시가총액·지배주주 재무 자료 미확보.")
            else:
                pe = f"{value['pe']:.2f}배" if value["pe"] is not None else "산정 불가"
                pb = f"{value['pb']:.2f}배" if value["pb"] is not None else "산정 불가"
                st.text(f"연간 PER {pe} · PBR {pb}")
                st.caption(f"시가총액 기준일 {value['price_date']} · 회계연도 종료 {value['fiscal_end']} · 입력 자료 제공자의 검토 표시, 독립 검증 아님")
                if value["risk"]:
                    st.warning("이익 또는 보통주 자기자본이 0 이하입니다.")
                if value["below_both_peer_medians"] is not None:
                    st.caption(f"테마 중앙값 PER {value['peer_pe_median']:.2f}배 / PBR {value['peer_pb_median']:.2f}배")
                st.link_button("시가총액 출처", value["price_source"])
                st.link_button("재무 자료 출처", value["financial_source"])
                st.caption("낮은 배수는 적정 가치보다 저렴하다는 증거가 아닙니다.")
st.caption("뉴스·공시의 영향 방향은 원문 및 시장 반영 여부 확인이 필요합니다. 실적·주가 자료가 없는 기업은 해당 조건에서 제외됩니다.")
