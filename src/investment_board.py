"""Evidence-based research queues, not a forecast or investment ranking."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from urllib.parse import urlsplit

from .theme_discovery import BASKETS


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def growth_evidence(item, cutoff):
    """Only comparable, recently published, profitable annual pairs qualify."""
    if not item or item.get("status") != "ok":
        return "자료 부족", None
    try:
        data = item["data"]
        if date.fromisoformat(data["cutoff"]) > cutoff:
            return "기준일 불일치", None
        revenue = data["metrics"]["revenue"]
        operating = data["metrics"]["operating_income"]
        if not revenue or not operating:
            return "비교 자료 부족", None
        periods = []
        for pair in (revenue, operating):
            current, previous = pair["current"], pair["previous"]
            dates = []
            for row in (current, previous):
                start, end, filed = (date.fromisoformat(row[k]) for k in ("start", "end", "filed"))
                if not start < end <= filed <= cutoff or not 350 <= (end - start).days <= 380:
                    return "기준일 불일치", None
                dates.append((start, end))
            if (dates[0][0] - dates[1][1]).days != 1:
                return "회계기간 불일치", None
            if (cutoff - dates[0][1]).days > 550:
                return "오래된 실적", None
            periods.append(dates)
            if not all(finite(row["value"]) for row in (current, previous)):
                return "비교 자료 부족", None
        if periods[0] != periods[1]:
            return "회계기간 불일치", None
        r, op = revenue["current"]["value"], operating["current"]["value"]
        prev_r, prev_op = revenue["previous"]["value"], operating["previous"]["value"]
        if min(r, op, prev_r, prev_op) <= 0:
            return "적자·비교 기준 확인", None
        rg, og = (r / prev_r - 1) * 100, (op / prev_op - 1) * 100
        if not finite(rg) or not finite(og):
            return "비교 자료 부족", None
        return ("실적 동반 성장" if rg > 0 and og > 0 else "실적 혼조·둔화",
                {"revenue_growth_pct": rg, "operating_growth_pct": og,
                 "fiscal_end": periods[0][0][1].isoformat()})
    except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return "비교 자료 부족", None


def _evidence_host(url):
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
        return None
    try:
        link = urlsplit(url)
        if link.scheme not in {"http", "https"} or link.username is not None:
            return None
        return link.hostname
    except ValueError:
        return None


def _news_evidence(item, instant):
    if item.get("status") != "ok":
        return []
    result = []
    for a in item.get("articles", []):
        if (isinstance(a.seen_at, datetime) and a.seen_at.tzinfo is not None
                and instant - timedelta(days=3) <= a.seen_at <= instant
                and a.title and a.domain and _evidence_host(a.url) == a.domain):
            result.append(a)
    return sorted(result, key=lambda a: a.seen_at, reverse=True)


def _filing_evidence(item, market, instant):
    if item.get("status") != "ok":
        return []
    source, host = ("DART", "dart.fss.or.kr") if market == "KR" else ("SEC", "www.sec.gov")
    result = []
    for entry in item.get("filings", []):
        try:
            stamp = datetime.fromisoformat(entry["timestamp"])
            url, title = entry["url"], entry["title"]
            if (stamp.tzinfo is not None and instant - timedelta(days=7) <= stamp <= instant
                    and isinstance(title, str) and title.strip() and entry["source"] == source
                    and _evidence_host(url) == host and url.startswith("https://")):
                result.append((stamp, entry))
        except (ValueError, TypeError, KeyError):
            continue
    return [entry for _, entry in sorted(result, key=lambda item: item[0], reverse=True)]


def build_research_board(market, themes, news, filings, fundamentals, now=None):
    if market not in BASKETS:
        raise ValueError("Unsupported market")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("Timezone-aware instant required")
    from zoneinfo import ZoneInfo
    local = instant.astimezone(ZoneInfo("Asia/Seoul" if market == "KR" else "America/New_York"))
    financial_cutoff = local.date() - timedelta(days=1)
    from .market_freshness import estimated_last_completed_session
    expected = estimated_last_completed_session(market, now=instant).strftime("%Y-%m-%d")
    technical = {}
    if themes.get("market") == market and themes.get("expected_date") == expected:
        for theme in themes.get("themes", []):
            for row in theme.get("members", []):
                if row.get("date") == expected and finite(row.get("return_20d_pct")):
                    technical[row["symbol"]] = row
    output = []
    for theme, members in BASKETS[market].items():
        for symbol, name in members.items():
            tech = technical.get(symbol)
            ni = news.get(symbol, {})
            fi = filings.get(symbol, {})
            # Count only dated evidence that can be opened from the candidate card.
            articles = _news_evidence(ni, instant)
            positives = sum(a.signal == "긍정 단서" for a in articles)
            risks = sum(a.signal == "위험 단서" for a in articles)
            uncertain = sum(a.signal == "추가 확인" for a in articles)
            representative_articles = []
            for signal in ("위험 단서", "추가 확인", "긍정 단서"):
                match = next((a for a in articles if a.signal == signal), None)
                if match is not None:
                    representative_articles.append(match)
            if articles and not representative_articles:
                representative_articles.append(articles[0])
            valid_filings = _filing_evidence(fi, market, instant)
            growth, metrics = growth_evidence(fundamentals.get(symbol), financial_cutoff)
            # Categories are evidence queues, not a weighted score.
            flags = []
            if tech and tech["return_20d_pct"] > 0:
                flags.append("주가 상승 추세 검토")
            if growth == "실적 동반 성장":
                flags.append("실적 성장 검토")
            if positives:
                flags.append("긍정 뉴스 원문 확인")
            if risks or uncertain:
                flags.append("위험·상충 뉴스 확인")
            if valid_filings:
                flags.append("공시 원문 확인")
            output.append({
                "symbol": symbol, "name": name, "theme": theme, "price_date": expected if tech else None,
                "return_20d_pct": tech["return_20d_pct"] if tech else None,
                "financial_status": growth, "financial_metrics": metrics,
                "news_status": "기사 확인" if articles else ("기간 내 확인 가능한 기사 없음" if ni.get("status") in ("ok", "empty") else "조회 불가·미조회"),
                "positive": positives if articles else None, "risk": risks if articles else None,
                "uncertain": uncertain if articles else None,
                "filing_status": "공시 확인" if valid_filings else ("기간 내 확인 가능한 공시 없음" if fi.get("status") in ("ok", "empty") else "조회 불가·미조회"),
                "filing_count": len(valid_filings) if valid_filings else None,
                "news_evidence": representative_articles,
                "filing_evidence": valid_filings[:2],
                "flags": flags,
            })
    return output
