"""Issuer-authored releases from explicitly advertised RSS endpoints.

These are company statements, not independent news. No sentiment inference.
"""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
import threading
import time

import requests

SOURCES = {
    "005930": ("KR", "삼성전자", "https://news.samsung.com/global/feed/rss", {"news.samsung.com"}),
    "NVDA": ("US", "NVIDIA", "https://nvidianews.nvidia.com/cats/press_release.xml",
             {"nvidianews.nvidia.com", "investor.nvidia.com"}),
}
MAX_BYTES = 2_000_000
_LOCK = threading.Lock()
_BLOCKED = {}


def parse_releases(xml, symbol, now, days=7):
    if now.tzinfo is None or not 1 <= days <= 7:
        raise ValueError("Timezone-aware cutoff and 1–7 days required")
    if len(xml) > MAX_BYTES or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("Unsafe RSS")
    root = ET.fromstring(xml)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("Invalid RSS")
    hosts = SOURCES[symbol][3]
    rows, seen = [], set()
    for item in channel.findall("item"):
        title = " ".join((item.findtext("title") or "").split())
        url = (item.findtext("link") or "").strip()
        try:
            link = urlsplit(url)
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            if (not title or len(title) > 500 or link.scheme != "https" or link.hostname not in hosts
                    or link.username or link.password or link.port not in (None, 443)
                    or any(c.isspace() or ord(c) < 32 for c in url)
                    or stamp.tzinfo is None or not now - timedelta(days=days) <= stamp <= now):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        key = (link.hostname, link.path)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"title": title, "url": url, "published": stamp.astimezone(timezone.utc).isoformat(),
                     "source": "기업 공식 발표", "retrieved": now.astimezone(timezone.utc).isoformat()})
    return sorted(rows, key=lambda row: row["published"], reverse=True)


def fetch_releases(market, days=7):
    if market not in {"KR", "US"} or not 1 <= days <= 7:
        raise ValueError("Unsupported market or window")
    output = {}
    for symbol, (region, name, url, _) in SOURCES.items():
        if region != market:
            continue
        status, releases = "unavailable", []
        with _LOCK:
            if time.monotonic() < _BLOCKED.get(symbol, 0):
                status = "blocked"
            else:
                try:
                    with requests.get(url, timeout=(5, 15), stream=True, allow_redirects=False) as response:
                        if response.status_code in (403, 429):
                            # Do not retry in this process for at least one hour.
                            delay = 3600
                            try:
                                delay = max(delay, int(response.headers.get("Retry-After", "0")))
                            except (ValueError, TypeError):
                                try:
                                    delay = max(delay, (parsedate_to_datetime(response.headers.get("Retry-After", "")) - datetime.now(timezone.utc)).total_seconds())
                                except (ValueError, TypeError, OverflowError):
                                    pass
                            _BLOCKED[symbol] = time.monotonic() + delay
                            status = "blocked"
                        elif response.status_code == 200:
                            payload = bytearray()
                            for chunk in response.iter_content(65536):
                                payload.extend(chunk)
                                if len(payload) > MAX_BYTES:
                                    raise ValueError("Oversized RSS")
                            releases = parse_releases(bytes(payload), symbol, datetime.now(timezone.utc), days)
                            status = "ok" if releases else "empty"
                except (requests.RequestException, ValueError, TypeError, ET.ParseError):
                    pass
        output[symbol] = {"name": name, "status": status, "releases": releases}
    return output
