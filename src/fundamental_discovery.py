"""Point-in-time annual financial statement comparisons (USD, SEC Companyfacts).

Not a valuation or a forecast. Missing comparable facts remain missing.
"""
from datetime import date
import math
import os

import requests

from .disclosure_discovery import SEC_CODES, NAMES

TAGS = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss",),
}


def _annual_pair(tags, cutoff):
    by_tag = {}
    for tag, facts in tags:
        by_period = {}
        for fact in facts:
            try:
                start, end, filed = (date.fromisoformat(fact[k]) for k in ("start", "end", "filed"))
                value = fact["val"]
                accession = fact["accn"]
                if (fact["form"] not in {"10-K", "10-K/A"} or
                    not 350 <= (end - start).days <= 380 or
                    not end <= filed <= cutoff or isinstance(value, bool) or
                    not isinstance(value, (int, float)) or not math.isfinite(value) or
                    not isinstance(accession, str) or not accession):
                    continue
            except (ValueError, KeyError, TypeError, OverflowError):
                continue
            # Latest available filing for a given annual interval.
            key = (start, end)
            row = {"start": start.isoformat(), "end": end.isoformat(), "filed": filed.isoformat(),
                   "value": value, "accession": accession, "tag": tag}
            previous = by_period.get(key)
            if previous is None or (row["filed"], row["accession"]) > (previous["filed"], previous["accession"]):
                by_period[key] = row
        by_tag[tag] = sorted(by_period.values(), key=lambda x: (x["end"], x["filed"]), reverse=True)
    latest = max((r["end"] for rows in by_tag.values() for r in rows), default=None)
    if latest is None:
        return None
    for rows in by_tag.values():
        for current in rows:
            if current["end"] != latest:
                continue
            for previous in rows:
                gap = (date.fromisoformat(current["start"]) - date.fromisoformat(previous["end"])).days
                if gap != 1:
                    continue
                growth = (current["value"] / previous["value"] - 1) * 100 if previous["value"] > 0 else None
                return {"current": current, "previous": previous, "growth_pct": growth}
    return None


def parse_companyfacts(payload, symbol, cutoff):
    """cutoff is the last fully elapsed US filing date; date-only data is not intraday."""
    if not isinstance(cutoff, date):
        raise ValueError("Date cutoff required")
    if str(payload["cik"]).lstrip("0") != SEC_CODES[symbol].lstrip("0"):
        raise ValueError("SEC issuer mismatch")
    gaap = payload["facts"]["us-gaap"]
    result = {}
    for metric, tags in TAGS.items():
        candidates = [(tag, gaap.get(tag, {}).get("units", {}).get("USD", [])) for tag in tags]
        result[metric] = _annual_pair(candidates, cutoff)
    revenue, operating = result["revenue"], result["operating_income"]
    margin = None
    if revenue and operating:
        r, o = revenue["current"], operating["current"]
        if (r["start"], r["end"], r["accession"]) == (o["start"], o["end"], o["accession"]) and r["value"] > 0:
            margin = 100 * o["value"] / r["value"]
    return {"metrics": result, "operating_margin_pct": margin, "currency": "USD", "cutoff": cutoff.isoformat(),
            "source": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{SEC_CODES[symbol]}.json"}


def fetch_fundamentals(market, cutoff):
    """One bounded lookup per pilot company; no credential required except SEC contact."""
    if market not in {"KR", "US"}:
        raise ValueError("Unsupported market")
    if market == "KR":
        return {s: {"name": NAMES[s], "status": "not_configured", "data": None} for s in ("005930", "000660", "005380")}
    agent = os.getenv("SEC_USER_AGENT", "").strip()
    output, blocked = {}, False
    for symbol, cik in SEC_CODES.items():
        status, data = "unavailable", None
        if blocked:
            status = "blocked"
        elif not ("@" in agent and " " in agent):
            status = "not_configured"
        else:
            try:
                response = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                                        headers={"User-Agent": agent}, timeout=(5, 20))
                if response.status_code in (403, 429):
                    blocked, status = True, "blocked"
                else:
                    response.raise_for_status()
                    data = parse_companyfacts(response.json(), symbol, cutoff)
                    status = "ok" if any(data["metrics"].values()) else "empty"
            except (requests.RequestException, ValueError, KeyError, TypeError, OverflowError):
                pass
        output[symbol] = {"name": NAMES[symbol], "status": status, "data": data}
    return output
