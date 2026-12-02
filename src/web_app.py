"""Shared navigation for both existing Streamlit deployment entrypoints."""
import streamlit as st


def run():
    st.set_page_config(page_title="주식 투자 스캐너", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
    st.navigation([
        st.Page("pages/0_종가매매.py", title="종가매매", icon="📈", default=True),
        st.Page("pages/1_중장기 투자.py", title="중장기 투자", icon="📊"),
        st.Page("pages/5_Investment_Board.py", title="투자 종목 발굴", icon="🔎"),
        st.Page("pages/3_News_Discovery.py", title="뉴스·공시·실적", icon="📰"),
        st.Page("pages/4_Theme_Discovery.py", title="테마 분석", icon="🧭"),
    ]).run()
