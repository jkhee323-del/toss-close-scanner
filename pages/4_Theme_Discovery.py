"""Theme research independent of external news / broker credentials."""
from datetime import datetime, timezone

import streamlit as st

from src.theme_discovery import scan_baskets

st.set_page_config(page_title="테마별 종목 발굴", page_icon="📊", layout="wide")
st.title("테마별 종목 발굴")
st.caption("실험용 · 국내 12개 / 미국 12개 · 저장 일봉만 사용")
st.info("직접 선정한 테마별 3개 종목의 최근 20거래일 수익률 중앙값입니다. 전체 산업 지수, 뉴스 관심도, 미래 상승 확률 또는 매수 추천이 아닙니다.")
market = st.radio("시장", ["KR", "US"], format_func=lambda x: "국내" if x == "KR" else "미국", horizontal=True)

@st.cache_data(ttl=300, max_entries=4, show_spinner=False)
def lookup(market, time_bucket):
    return scan_baskets(market)

with st.spinner("저장 주가 확인 중"):
    result = lookup(market, int(datetime.now(timezone.utc).timestamp() // 300))
st.caption(f"추정 완료 거래일: {result['expected_date']} · 휴장일 확인 전에는 순위가 비어 있을 수 있습니다.")
complete = [r for r in result["themes"] if r["status"] == "comparable"]
if not complete:
    st.warning("같은 기준일의 일봉이 모든 구성종목에 있는 테마가 없습니다. 이전 데이터를 오늘 순위로 표시하지 않습니다.")
else:
    st.subheader("최근 20거래일 테마별 상대 강도")
    st.dataframe([{"테마": r["theme"], "수익률 중앙값(%)": round(r["median_return_20d_pct"], 2),
                   "상승 종목 수": f"{r['positive_count']}/{r['total']}"} for r in complete],
                 hide_index=True, use_container_width=True)
for theme in result["themes"]:
    with st.container(border=True):
        st.subheader(theme["theme"])
        st.caption(f"비교 가능 종목 {theme['covered']}/{theme['total']}")
        if theme["status"] != "comparable":
            st.warning("구성종목 자료 부족: 테마 순위 제외")
        if theme["members"]:
            st.dataframe([{"종목": row["name"], "종목코드": row["symbol"], "기준일": row["date"],
                           "20거래일 수익률(%)": row["return_20d_pct"], "기술 점수": row["technical_score"],
                           "거래량 비율": row["volume_ratio"]} for row in theme["members"]],
                         hide_index=True, use_container_width=True)
if result["excluded"]:
    with st.expander("누락 또는 오래된 데이터 확인"):
        st.dataframe(result["excluded"], hide_index=True, use_container_width=True)
st.page_link("pages/3_News_Discovery.py", label="기업 실적 · 뉴스 · 공시 분석")
st.caption("분류는 실험용 정적 목록입니다. 과거 테마 성과를 검증한 것으로 해석할 수 없습니다.")
