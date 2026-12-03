"""Offline, explicitly curated thematic price research. No news proxy or buy signal."""
from __future__ import annotations

from datetime import date, datetime, timezone
import math
from pathlib import Path
from statistics import median

from .long_term_scanner import analyze_stock
from .market_freshness import estimated_last_completed_session

# Research baskets, not an official industry classification or historical universe.
# Each issuer belongs to exactly one basket in this pilot to avoid double counting.
BASKETS = {
    "KR": {
        "반도체": {"005930": "삼성전자", "000660": "SK하이닉스", "042700": "한미반도체"},
        "자동차": {"005380": "현대차", "000270": "기아", "012330": "현대모비스"},
        "금융": {"105560": "KB금융", "055550": "신한지주", "086790": "하나금융지주"},
        "배터리": {"373220": "LG에너지솔루션", "006400": "삼성SDI", "247540": "에코프로비엠"},
    },
    "US": {
        "반도체": {"NVDA": "NVIDIA", "AMD": "AMD", "AVGO": "Broadcom"},
        "클라우드·소프트웨어": {"MSFT": "Microsoft", "ORCL": "Oracle", "CRM": "Salesforce"},
        "자동차": {"TSLA": "Tesla", "GM": "General Motors", "F": "Ford"},
        "금융": {"JPM": "JPMorgan Chase", "BAC": "Bank of America", "WFC": "Wells Fargo"},
    },
}


def _finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def summarize_baskets(market: str, observations: dict, expected_date: str) -> dict:
    """Require same, conservative cutoff date for every included observation."""
    if market not in BASKETS:
        raise ValueError("Unsupported market")
    cutoff = date.fromisoformat(expected_date)
    themes, excluded = [], []
    for theme, members in BASKETS[market].items():
        rows = []
        for symbol, name in members.items():
            raw = observations.get(symbol)
            reason = "일봉 부족·유효성 미확인"
            if isinstance(raw, dict):
                try:
                    observed = date.fromisoformat(raw["기준일"])
                    ret, score, ratio = (raw[k] for k in ("기간수익률(%)", "점수", "거래량비율"))
                    if observed != cutoff:
                        reason = "기준일 불일치"
                    elif (not all(_finite_number(x) for x in (ret, score, ratio))
                          or ret <= -100 or not 0 <= score <= 100 or ratio < 0):
                        reason = "유효하지 않은 지표"
                    else:
                        rows.append({"symbol": symbol, "name": name, "return_20d_pct": ret,
                                     "technical_score": score, "volume_ratio": ratio,
                                     "date": expected_date})
                        continue
                except (ValueError, TypeError, KeyError):
                    pass
            excluded.append({"theme": theme, "symbol": symbol, "name": name, "reason": reason})
        # Only full comparable baskets receive a theme-level rank.
        full = len(rows) == len(members)
        median_return = median(r["return_20d_pct"] for r in rows) if full else None
        positive = sum(r["return_20d_pct"] > 0 for r in rows) if full else None
        themes.append({"theme": theme, "covered": len(rows), "total": len(members),
                       "median_return_20d_pct": median_return, "positive_count": positive,
                       "members": sorted(rows, key=lambda r: (-r["return_20d_pct"], r["symbol"])),
                       "status": "comparable" if full else "incomplete"})
    themes.sort(key=lambda r: (r["status"] != "comparable",
                               -(r["median_return_20d_pct"] or 0), r["theme"]))
    return {"market": market, "expected_date": expected_date, "themes": themes, "excluded": excluded}


def scan_baskets(market: str, root="data", now: datetime | None = None) -> dict:
    if market not in BASKETS:
        raise ValueError("Unsupported market")
    instant = now if now is not None else datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("Timezone-aware now required")
    cutoff = estimated_last_completed_session(market, now=instant).strftime("%Y-%m-%d")
    directory = Path(root) / ("history" if market == "KR" else "global_history")
    observations = {}
    for members in BASKETS[market].values():
        for symbol in members:
            path = directory / f"{symbol}.csv"
            if path.is_file():
                observations[symbol] = analyze_stock(path, 20, as_of_date=cutoff)
    return summarize_baskets(market, observations, cutoff)
