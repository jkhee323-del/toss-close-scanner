"""Optional vetted issuer-level valuation inputs; never infer fair value."""
from datetime import date
import math
import re
from statistics import median
from urllib.parse import urlsplit


def _source(url):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password and not any(c.isspace() for c in url)
    except (ValueError, TypeError, AttributeError):
        return False


def multiples(row, market, price_date):
    """Return annual multiples only from explicit, compatible input records."""
    try:
        if market not in ("KR", "US") or row["market"] != market:
            return None
        if row["currency"] != ("KRW" if market == "KR" else "USD"):
            return None
        if row["scope"] != "parent_common_equity_all_classes":
            return None
        if row["reviewed"] is not True or not all(_source(row[k]) for k in ("price_source", "financial_source")):
            return None
        expected = date.fromisoformat(price_date)
        priced = date.fromisoformat(row["price_date"])
        end = date.fromisoformat(row["fiscal_end"])
        start = date.fromisoformat(row["fiscal_start"])
        filed = date.fromisoformat(row["filed"])
        if priced != expected or not start < end <= filed < priced or not 350 <= (end-start).days <= 380 or (priced-end).days > 550:
            return None
        cap, earnings, equity = (row[k] for k in ("market_cap", "common_net_income", "common_book_equity"))
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in (cap, earnings, equity)) or cap <= 0:
            return None
        pe = cap / earnings if earnings > 0 else None
        pb = cap / equity if equity > 0 else None
        if any(x is not None and not math.isfinite(x) for x in (pe, pb)):
            return None
        return {"pe": pe, "pb": pb, "price_date": price_date, "fiscal_end": row["fiscal_end"],
                "price_source": row["price_source"], "financial_source": row["financial_source"],
                "risk": earnings <= 0 or equity <= 0}
    except (KeyError, ValueError, TypeError, OverflowError, ZeroDivisionError):
        return None


def relative_valuation(members, inputs, market, price_date):
    """Require a fully covered peer basket, not a market-wide undervaluation claim."""
    output = {}
    for symbol in members:
        raw = inputs.get(symbol)
        result = multiples(raw, market, price_date) if isinstance(raw, dict) and raw.get("symbol") == symbol else None
        if result is not None:
            output[symbol] = result
    comparable = len(members) >= 3 and len(output) == len(members) and all(
        v["pe"] is not None and v["pb"] is not None for v in output.values())
    med_pe = median(v["pe"] for v in output.values()) if comparable else None
    med_pb = median(v["pb"] for v in output.values()) if comparable else None
    for row in output.values():
        row["peer_pe_median"] = med_pe
        row["peer_pb_median"] = med_pb
        row["below_both_peer_medians"] = (row["pe"] < med_pe and row["pb"] < med_pb) if comparable else None
    return output


def load_reviewed_inputs(path):
    """Explicit optional JSON input; no scraping, default source or network."""
    import json
    from pathlib import Path
    try:
        file = Path(path)
        if file.stat().st_size > 2_000_000:
            return {}
        payload = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            return {}
        result = {}
        for row in payload:
            if not isinstance(row, dict):
                return {}
            symbol = row.get("symbol")
            if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9.-]{1,12}", symbol) or symbol in result:
                return {}
            result[symbol] = row
        return result
    except (OSError, ValueError, TypeError, UnicodeError):
        return {}
