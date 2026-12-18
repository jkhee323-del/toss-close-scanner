"""Offline, point-in-time alignment of archived official disclosures.

The caller supplies an independently verified exchange close calendar and
the timestamp at which each immutable disclosure snapshot was first observed.
Reading a filing today never makes it available in yesterday's replay.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

_ZONES = {"KR": ZoneInfo("Asia/Seoul"), "US": ZoneInfo("America/New_York")}
_IDENTITIES = {"KR": ("DART", r"[0-9]{14}", r"[0-9A-Z]{6}"),
               "US": ("SEC", r"[0-9]{10}-[0-9]{2}-[0-9]{6}", r"[A-Z0-9][A-Z0-9.\-]{0,11}")}


def _utc(value: str) -> datetime:
    t = datetime.fromisoformat(value)
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("Timestamp must include a UTC offset")
    return t.astimezone(timezone.utc)


def align(events: list[dict], session_closes: list[str], market: str, as_of: str) -> dict:
    zone = _ZONES[market]
    provider, id_pattern, symbol_pattern = _IDENTITIES[market]
    cutoff = _utc(as_of)
    closes = [_utc(value) for value in session_closes]
    dates = [t.astimezone(zone).date() for t in closes]
    if not closes or any(a >= b for a, b in zip(dates, dates[1:])):
        raise ValueError("Exchange closes must have strictly increasing local session dates")
    # Never let a supplied future closing session appear as a feature today.
    n = bisect_right(closes, cutoff)
    valid = {}
    ambiguous = set()
    conflicts = set()
    observations = []
    counts = {"invalid": 0, "unobserved_by_cutoff": 0, "duplicate": 0,
              "conflicting_ids": 0, "before_calendar": 0, "after_last_close": 0}
    for event in events:
        try:
            symbol, event_id = event["symbol"], event["event_id"]
            if event["source"] != provider or not re.fullmatch(id_pattern, event_id) or not re.fullmatch(symbol_pattern, symbol):
                raise ValueError("Invalid identity")
            seen = _utc(event["first_observed_at"])
            if "published_at" in event and "filing_date" not in event:
                published = _utc(event["published_at"])
                if seen < published:
                    raise ValueError("Observation precedes publication")
                publication = ("time", published)
            elif "filing_date" in event and "published_at" not in event:
                raw = event["filing_date"]
                filing = date.fromisoformat(raw)
                if filing.isoformat() != raw or seen.astimezone(zone).date() < filing:
                    raise ValueError("Invalid filing date and observation order")
                publication = ("date", filing)
            else:
                raise ValueError("Exactly one publication time or filing date is required")
        except (ValueError, TypeError, KeyError, OverflowError):
            counts["invalid"] += 1
            continue
        if seen > cutoff:
            counts["unobserved_by_cutoff"] += 1
            continue
        observations.append((seen, event_id, symbol, publication))
    for seen, event_id, symbol, publication in sorted(observations, key=lambda row: row[0]):
        if event_id in ambiguous:
            continue
        if event_id in valid:
            old_symbol, old_publication, old_seen = valid[event_id]
            if (old_symbol, old_publication) != (symbol, publication):
                conflicts.add(event_id)
                if seen == old_seen:
                    # Simultaneous contradictory first snapshots have no causal winner.
                    ambiguous.add(event_id)
                    del valid[event_id]
                # Later conflicts must not rewrite what the replay knew earlier.
                continue
            counts["duplicate"] += 1
            continue
        valid[event_id] = (symbol, publication, seen)

    counts["conflicting_ids"] = len(conflicts)
    rows = []
    for event_id, (symbol, (precision, published), seen) in valid.items():
        if seen.astimezone(zone).date() < dates[0]:
            counts["before_calendar"] += 1
            continue
        # Exact timestamps equal to a close are unavailable for that close.
        idx = bisect_right(closes, seen, hi=n)
        if precision == "date":
            # A date-only filing never enters that local day's closing feature.
            idx = max(idx, bisect_right(dates, published, hi=n))
        if idx == n:
            counts["after_last_close"] += 1
            continue
        rows.append({"symbol": symbol, "event_id": event_id, "session": dates[idx].isoformat()})
    rows.sort(key=lambda row: (row["session"], row["symbol"], row["event_id"]))
    return {"market": market, "assignments": rows, "rejected_or_deferred": counts,
            "data_coverage_confirmed": False}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True,
                   help="local JSON object containing events and session_closes")
    p.add_argument("--market", choices=tuple(_ZONES), required=True)
    p.add_argument("--as-of", required=True)
    args = p.parse_args(argv)
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    print(json.dumps(align(payload["events"], payload["session_closes"], args.market, args.as_of)))


if __name__ == "__main__":
    main()
