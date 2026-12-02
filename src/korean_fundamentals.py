"""Optional official OpenDART annual consolidated financial statements.

Pilot calendar-year issuers only. Current API responses may contain amendments;
do not reconstruct historical signals from this endpoint.
"""
from datetime import date, datetime
import os
import re
import threading
import time

import requests

from .disclosure_discovery import DART_CODES, NAMES

URL = "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"
TAGS = {"revenue": {"ifrs-full_Revenue", "ifrs_Revenue"},
        "operating_income": {"dart_OperatingIncomeLoss"},
        "net_income": {"ifrs-full_ProfitLoss", "ifrs_ProfitLoss"}}
_LOCK = threading.Lock()
_BLOCKED_UNTIL = 0.0


def _amount(value):
    if not isinstance(value, str) or not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)", value.strip()):
        raise ValueError("Invalid amount")
    return int(value.replace(",", ""))


def _term(value):
    match = re.fullmatch(r"제\s*(\d+)\s*기", str(value).strip())
    if not match:
        raise ValueError("Invalid annual term")
    return int(match.group(1))


def parse_annual(payload, symbol, year, cutoff):
    if symbol not in DART_CODES or not isinstance(year, int) or not isinstance(cutoff, date):
        raise ValueError("Invalid issuer or cutoff")
    if not 2016 <= year < cutoff.year or payload.get("status") != "000":
        raise ValueError("Invalid annual report response")
    rows = payload["list"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing annual statements")
    receipts = set()
    for row in rows:
        if (row.get("corp_code") != DART_CODES[symbol] or row.get("bsns_year") != str(year)
                or row.get("reprt_code") != "11011"):
            raise ValueError("Issuer or annual report mismatch")
        receipt = row.get("rcept_no", "")
        if not re.fullmatch(r"\d{14}", receipt):
            raise ValueError("Invalid receipt")
        filed = datetime.strptime(receipt[:8], "%Y%m%d").date()
        if not date(year, 12, 31) < filed <= cutoff:
            raise ValueError("Filing outside cutoff")
        receipts.add(receipt)
    if len(receipts) != 1:
        raise ValueError("Mixed report versions")
    receipt = next(iter(receipts))
    filed = datetime.strptime(receipt[:8], "%Y%m%d").date().isoformat()
    result = {}
    for metric, tags in TAGS.items():
        candidates = set()
        for row in rows:
            if row.get("sj_div") not in {"IS", "CIS"} or row.get("account_id") not in tags:
                continue
            if row.get("currency") != "KRW" or row.get("account_detail", "-") not in ("", "-"):
                continue
            try:
                cur, prev = _term(row["thstrm_nm"]), _term(row["frmtrm_nm"])
                if cur != prev + 1:
                    continue
                candidates.add((_amount(row["thstrm_amount"]), _amount(row["frmtrm_amount"]), cur, prev))
            except (KeyError, ValueError, TypeError):
                continue
        # Conflicting line items are ambiguous, never arbitrarily summed.
        if len(candidates) != 1:
            result[metric] = None
            continue
        current, previous, cur_term, prev_term = next(iter(candidates))
        def fact(value, fiscal_year, term):
            return {"value": value, "start": f"{fiscal_year}-01-01", "end": f"{fiscal_year}-12-31",
                    "filed": filed, "accession": receipt, "term": term}
        result[metric] = {"current": fact(current, year, cur_term),
                          "previous": fact(previous, year - 1, prev_term),
                          "growth_pct": (current / previous - 1) * 100 if previous > 0 else None}
    r, o = result["revenue"], result["operating_income"]
    margin = None
    if r and o and r["current"]["term"] == o["current"]["term"] and r["current"]["value"] > 0:
        margin = 100 * o["current"]["value"] / r["current"]["value"]
    return {"metrics": result, "operating_margin_pct": margin, "currency": "KRW",
            "cutoff": cutoff.isoformat(), "source": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + receipt,
            "scope": "consolidated_annual", "historical_reconstruction": False}


def fetch_korean_fundamentals(cutoff):
    global _BLOCKED_UNTIL
    key = os.getenv("OPENDART_API_KEY", "").strip()
    output = {}
    # Prior calendar year only; no silent substitution of an older report.
    year = cutoff.year - 1
    with _LOCK:
        for symbol, code in DART_CODES.items():
            status, data = "unavailable", None
            if not key:
                status = "not_configured"
            elif time.monotonic() < _BLOCKED_UNTIL:
                status = "blocked"
            else:
                try:
                    response = requests.get(URL, params={"crtfc_key": key, "corp_code": code,
                        "bsns_year": str(year), "reprt_code": "11011", "fs_div": "CFS"},
                        timeout=(5, 20), allow_redirects=False)
                    if response.status_code in (403, 429):
                        # No retry; block this provider for at least one hour.
                        delay = 3600
                        try:
                            delay = max(delay, int(response.headers.get("Retry-After", "0")))
                        except (TypeError, ValueError):
                            from email.utils import parsedate_to_datetime
                            from datetime import timezone
                            try:
                                delay = max(delay, (parsedate_to_datetime(response.headers.get("Retry-After", "")) - datetime.now(timezone.utc)).total_seconds())
                            except (TypeError, ValueError, OverflowError):
                                pass
                        _BLOCKED_UNTIL = time.monotonic() + delay
                        status = "blocked"
                    elif response.status_code == 200:
                        payload = response.json()
                        if payload.get("status") in {"010", "011", "012", "020", "101", "901"}:
                            _BLOCKED_UNTIL = time.monotonic() + 3600
                            status = "blocked"
                        elif payload.get("status") == "013":
                            status = "empty"
                        elif payload.get("status") == "000":
                            data = parse_annual(payload, symbol, year, cutoff)
                            status = "ok" if any(data["metrics"].values()) else "empty"
                except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError, OverflowError):
                    # Never log the request URL or the provider's echoed secret.
                    pass
            output[symbol] = {"name": NAMES[symbol], "status": status, "data": data}
    return output
