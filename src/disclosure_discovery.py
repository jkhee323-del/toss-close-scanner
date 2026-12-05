"""Official disclosures, deliberately separate from news sentiment."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import os
import re
import threading
import time
import math
from urllib.parse import urlsplit, parse_qs
from xml.etree import ElementTree as ET

import requests

DART_CODES = {"005930": "00126380", "000660": "00164779", "005380": "00164742"}
SEC_CODES = {"NVDA": "0001045810", "MSFT": "0000789019", "TSLA": "0001318605"}
NAMES = {"005930": "삼성전자", "000660": "SK하이닉스", "005380": "현대차",
         "NVDA": "엔비디아", "MSFT": "마이크로소프트", "TSLA": "테슬라"}
DART_NAMES = {"005930": {"삼성전자"}, "000660": {"SK하이닉스"}, "005380": {"현대자동차", "현대차"}}

# Process-local cooldown, independent per provider; shared across UI reruns.
_LOCK = threading.Lock()
_BLOCKED_UNTIL = {}
_MIN_COOLDOWN = 1800.0


def _cooldown(response):
    value = response.headers.get("Retry-After", "")
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            seconds = 0
    return max(_MIN_COOLDOWN, seconds) if math.isfinite(seconds) else _MIN_COOLDOWN


def _request_filing(market, code, agent):
    with _LOCK:
        if time.monotonic() < _BLOCKED_UNTIL.get(market, 0):
            return None
        if market == "KR":
            response = requests.get("https://dart.fss.or.kr/api/companyRSS.xml",
                                    params={"crpCd": code}, timeout=(5, 15))
        else:
            response = requests.get(f"https://data.sec.gov/submissions/CIK{code}.json",
                                    headers={"User-Agent": agent}, timeout=(5, 15))
        if response.status_code in (403, 429):
            _BLOCKED_UNTIL[market] = time.monotonic() + _cooldown(response)
        return response



def parse_dart(xml: bytes, symbol: str, now: datetime, days: int) -> list[dict]:
    if len(xml) > 2_000_000 or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("Unsafe or oversized RSS")
    root = ET.fromstring(xml)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("Invalid RSS")
    rows = {}
    for item in channel.findall("item"):
        title = " ".join((item.findtext("title") or "").split())
        m = re.match(r"^\([^)]*\)\s*(.*?)\s+-\s+(.+)$", title)
        if not m or m.group(1) not in DART_NAMES[symbol]:
            continue
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            if stamp.tzinfo is None or not now - timedelta(days=days) <= stamp <= now:
                continue
            url = urlsplit(item.findtext("link") or "")
            ids = parse_qs(url.query).get("rcpNo", [])
            if url.hostname != "dart.fss.or.kr" or len(ids) != 1 or not re.fullmatch(r"\d{14}", ids[0]):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        rows[ids[0]] = {"title": title, "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + ids[0],
                        "timestamp": stamp.astimezone(timezone.utc).isoformat(), "source": "DART", "kind": "공시"}
    return sorted(rows.values(), key=lambda row: row["timestamp"], reverse=True)


def parse_sec(payload: dict, symbol: str, now: datetime, days: int) -> list[dict]:
    if str(payload["cik"]).lstrip("0") != SEC_CODES[symbol].lstrip("0"):
        raise ValueError("SEC company mismatch")
    recent = payload["filings"]["recent"]
    keys = ("form", "accessionNumber", "acceptanceDateTime", "primaryDocument")
    columns = [recent[k] for k in keys]
    if not all(isinstance(c, list) for c in columns) or len({len(c) for c in columns}) != 1:
        raise ValueError("Invalid SEC filing arrays")
    rows = {}
    for form, accession, accepted, document in zip(*columns):
        if not all(isinstance(x, str) for x in (form, accession, accepted, document)):
            continue
        if form not in {"8-K", "8-K/A", "10-K", "10-K/A", "10-Q", "10-Q/A", "6-K", "6-K/A"}:
            continue
        try:
            stamp = datetime.fromisoformat(accepted.replace("Z", "+00:00"))
            if stamp.tzinfo is None or not now - timedelta(days=days) <= stamp <= now:
                continue
        except ValueError:
            continue
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", document):
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{int(SEC_CODES[symbol])}/{accession.replace('-', '')}/{document}"
        rows[accession] = {"title": f"{NAMES[symbol]} · {form}", "url": url, "timestamp": stamp.astimezone(timezone.utc).isoformat(), "source": "SEC", "kind": "공시"}
    return sorted(rows.values(), key=lambda row: row["timestamp"], reverse=True)


def fetch_disclosures(market: str, days: int = 7) -> dict:
    if market not in {"KR", "US"} or not 1 <= days <= 7:
        raise ValueError("Unsupported market or window")
    codes = DART_CODES if market == "KR" else SEC_CODES
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    result = {}
    blocked = False
    for symbol, code in codes.items():
        status, rows = "unavailable", []
        if blocked:
            status = "rate_limited"
        elif market == "US" and not ("@" in agent and " " in agent):
            status = "not_configured"
        else:
            try:
                response = _request_filing(market, code, agent)
                if response is None or response.status_code == 429:
                    blocked, status = True, "rate_limited"
                elif response.status_code == 403:
                    blocked, status = True, "unavailable"
                else:
                    response.raise_for_status()
                    now = datetime.now(timezone.utc)
                    rows = parse_dart(response.content, symbol, now, days) if market == "KR" else parse_sec(response.json(), symbol, now, days)
                    status = "ok" if rows else "empty"
            except (requests.RequestException, ValueError, TypeError, KeyError, ET.ParseError):
                pass
        result[symbol] = {"name": NAMES[symbol], "status": status, "filings": rows}
    return result
