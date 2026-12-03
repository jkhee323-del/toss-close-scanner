"""Read-only headline discovery from GDELT; experimental, not a price predictor."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import math
import time
import threading
from email.utils import parsedate_to_datetime
import unicodedata
from urllib.parse import urlsplit

import requests

ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
_GDELT_LOCK = threading.Lock()
_GDELT_NEXT = 0.0
_GDELT_BLOCKED = 0.0
# Explicit small pilot universe. Queries are company names, not ambiguous tickers.
WATCHLIST = {
    "KR": {
        "005930": ("삼성전자", "Samsung Electronics", ("삼성전자", "Samsung Electronics")),
        "000660": ("SK하이닉스", "SK Hynix", ("SK하이닉스", "SK Hynix", "SK 하이닉스")),
        "005380": ("현대차", "Hyundai Motor", ("현대자동차", "현대차", "Hyundai Motor")),
    },
    "US": {
        "NVDA": ("엔비디아", "Nvidia", ("Nvidia", "엔비디아")),
        "MSFT": ("마이크로소프트", "Microsoft", ("Microsoft", "마이크로소프트")),
        "TSLA": ("테슬라", "Tesla", ("Tesla", "테슬라")),
    },
}
# These are event clues, not sentiment or confirmed facts.
EVENTS = {
    "실적": ("earnings", "revenue", "profit", "실적", "매출", "영업이익"),
    "계약·투자": ("contract", "investment", "supply deal", "공급계약", "수주", "투자"),
    "제품·기술": ("launch", "chip", "product", "신제품", "반도체", "출시"),
    "리스크": ("lawsuit", "recall", "investigation", "loss", "sanction", "소송", "리콜", "적자", "제재", "조사"),
}
POSITIVE = ("beats estimates", "record revenue", "raises guidance", "wins contract", "실적 개선", "사상 최대", "계약 체결", "수주 성공")
NEGATIVE = ("misses estimates", "cuts guidance", "profit warning", "recall", "lawsuit", "loss", "실적 악화", "적자", "하향", "소송", "리콜", "제재")
UNCERTAIN = ("not", "denies", "rumor", "rumour", "could", "may", "reportedly", "가능성", "부인", "루머", "전망", "추정", "검토", "불확실", "?", "아닌", "않")


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    domain: str
    seen_at: datetime
    events: tuple[str, ...]
    signal: str


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def contains(text: str, phrase: str) -> bool:
    term = normalize(phrase)
    if term.isascii():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text))
    return term in text


def classify(title: str) -> tuple[tuple[str, ...], str]:
    text = normalize(title)
    events = tuple(name for name, words in EVENTS.items() if any(contains(text, w) for w in words))
    positive = any(contains(text, w) for w in POSITIVE)
    negative = any(contains(text, w) for w in NEGATIVE)
    if any(contains(text, w) for w in UNCERTAIN) or (positive and negative):
        signal = "추가 확인"
    elif negative:
        signal = "위험 단서"
    elif positive:
        signal = "긍정 단서"
    else:
        signal = "방향 미판정"
    return events, signal


def parse_articles(payload: dict, aliases: tuple[str, ...], now: datetime, days: int = 3) -> list[Article]:
    if now.tzinfo is None or not 1 <= days <= 7:
        raise ValueError("Timezone-aware cutoff and a 1–7 day window required")
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise ValueError("GDELT article list unavailable")
    result = []
    for row in payload["articles"]:
        if not isinstance(row, dict):
            continue
        title, url, seen = (row.get(k) for k in ("title", "url", "seendate"))
        if not all(isinstance(x, str) for x in (title, url, seen)):
            continue
        title = " ".join(title.split())
        if not title or len(title) > 500 or not any(contains(normalize(title), a) for a in aliases):
            continue
        try:
            link = urlsplit(url)
            stamp = datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            if (link.scheme != "https" or not link.hostname or link.username or link.password
                    or link.port not in (None, 443) or not re.fullmatch(r"[a-z0-9.-]+", link.hostname)
                    or any(c.isspace() or ord(c) < 32 for c in url)):
                continue
        except ValueError:
            continue
        if not now - timedelta(days=days) <= stamp <= now:
            continue
        events, signal = classify(title)
        result.append(Article(title, url, link.hostname, stamp, events, signal))
    # Exact normalized title or publisher/path duplicates are removed.
    unique, titles, urls = [], set(), set()
    for article in sorted(result, key=lambda a: a.seen_at, reverse=True):
        link = urlsplit(article.url)
        key = (link.hostname, link.path, link.query)
        headline = normalize(article.title)
        if headline in titles or key in urls:
            continue
        titles.add(headline)
        urls.add(key)
        unique.append(article)
    return unique


class ProviderBlocked(requests.RequestException):
    """Provider refused access or is in its cooldown window."""


def _request_gdelt(params):
    """Single-process request spacing and circuit break; no retry on HTTP 429."""
    global _GDELT_NEXT, _GDELT_BLOCKED
    with _GDELT_LOCK:
        if time.monotonic() < _GDELT_BLOCKED:
            raise ProviderBlocked("cooldown")
        delay = _GDELT_NEXT - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        try:
            response = requests.get(ENDPOINT, params=params, timeout=(5, 15))
            if getattr(response, "status_code", None) in (403, 429):
                retry = response.headers.get("Retry-After", "")
                seconds = 1800.0
                try:
                    wait = float(retry)
                    if math.isfinite(wait):
                        seconds = max(seconds, wait)
                except (ValueError, TypeError):
                    try:
                        seconds = max(seconds, (parsedate_to_datetime(retry) - datetime.now(timezone.utc)).total_seconds())
                    except (ValueError, TypeError, OverflowError):
                        pass
                _GDELT_BLOCKED = time.monotonic() + seconds
                raise ProviderBlocked("rate_limited" if response.status_code == 429 else "access_denied")
            response.raise_for_status()
            return response
        finally:
            _GDELT_NEXT = time.monotonic() + 6


def fetch_market(market: str, days: int = 3) -> dict:
    """Bounded, explicit live lookup; failures are distinct from empty coverage."""
    if market not in WATCHLIST or not 1 <= days <= 7:
        raise ValueError("Unsupported market or window")
    output = {}
    for index, (symbol, (name, query, aliases)) in enumerate(WATCHLIST[market].items()):
        try:
            response = _request_gdelt({
                "query": '"' + query + '"', "mode": "ArtList", "format": "json",
                "maxrecords": 50, "timespan": f"{days}d", "sort": "DateDesc",
            })
            rows = parse_articles(response.json(), aliases, datetime.now(timezone.utc), days)
            output[symbol] = {"name": name, "status": "ok" if rows else "empty", "articles": rows}
        except ProviderBlocked as exc:
            output[symbol] = {"name": name, "status": "unavailable", "articles": [], "reason": str(exc)}
        except requests.Timeout:
            output[symbol] = {"name": name, "status": "unavailable", "articles": [], "reason": "timeout"}
        except requests.RequestException:
            output[symbol] = {"name": name, "status": "unavailable", "articles": [], "reason": "transport_error"}
        except (ValueError, TypeError):
            output[symbol] = {"name": name, "status": "unavailable", "articles": [], "reason": "invalid_response"}
    return output


def discovery_rows(results: dict) -> list[dict]:
    """Rank research attention, never infer a rise probability or return forecast."""
    rows = []
    for symbol, item in results.items():
        articles = item["articles"]
        if item["status"] != "ok" or not articles:
            continue
        positive = sum(a.signal == "긍정 단서" for a in articles)
        risk = sum(a.signal == "위험 단서" for a in articles)
        uncertain = sum(a.signal == "추가 확인" for a in articles)
        domains = len({a.domain for a in articles})
        # Multiple outlets do not guarantee independent sources.
        label = "위험·상충 검토" if risk or uncertain else ("긍정 단서 검토" if positive else "뉴스 확인")
        rows.append({"symbol": symbol, "name": item["name"], "articles": len(articles),
                     "domains": domains, "positive": positive, "risk": risk,
                     "uncertain": uncertain, "label": label})
    return sorted(rows, key=lambda row: (-row["domains"], -row["articles"], row["symbol"]))
