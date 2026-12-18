import json

import pytest

from src.disclosure_session_replay import align, main

CLOSES = ["2026-12-04T15:30:00+09:00", "2026-12-07T15:30:00+09:00",
          "2026-12-08T15:30:00+09:00"]
AS_OF = CLOSES[-1]


def event(num, seen, **published):
    return {"symbol": "005930", "source": "DART", "event_id": f"{num:014d}",
            "first_observed_at": seen, **published}


def stamp(num, seen, published=None):
    return event(num, seen, published_at=published or seen)


def test_holiday_and_close_fences():
    events = [stamp(1, "2026-12-04T15:29:59+09:00"), stamp(2, CLOSES[0]),
              stamp(3, "2026-12-05T10:00:00+09:00"),
              stamp(4, "2026-12-07T18:00:00+09:00")]
    out = align(events, CLOSES, "KR", AS_OF)
    assert [x["session"] for x in out["assignments"]] == [
        "2026-12-04", "2026-12-07", "2026-12-07", "2026-12-08"]


def test_date_only_filing_and_later_observation_do_not_leak():
    events = [event(1, "2026-12-04T08:00:00+09:00", filing_date="2026-12-04"),
              stamp(2, "2026-12-08T16:00:00+09:00", published=CLOSES[0]),
              stamp(3, "2026-12-08T10:00:00+09:00", published=CLOSES[0])]
    out = align(events, CLOSES, "KR", AS_OF)
    assert [x["session"] for x in out["assignments"]] == ["2026-12-07", "2026-12-08"]
    assert out["rejected_or_deferred"]["unobserved_by_cutoff"] == 1
    assert out["data_coverage_confirmed"] is False


def test_duplicate_conflict_and_future_snapshot_do_not_change_past():
    early = stamp(1, "2026-12-04T10:00:00+09:00")
    duplicate = {**early, "first_observed_at": CLOSES[1]}
    conflict = {**early, "symbol": "000660"}
    later_conflict = {**conflict, "first_observed_at": "2026-12-09T12:00:00+09:00"}
    assert align([duplicate, early, later_conflict], CLOSES, "KR", AS_OF)["assignments"][0]["session"] == "2026-12-04"
    post_first = {**conflict, "first_observed_at": CLOSES[1]}
    tracked = align([post_first, early], CLOSES, "KR", AS_OF)
    assert tracked["assignments"][0]["session"] == "2026-12-04"
    assert tracked["rejected_or_deferred"]["conflicting_ids"] == 1
    result = align([early, conflict], CLOSES, "KR", AS_OF)
    assert not result["assignments"] and result["rejected_or_deferred"]["conflicting_ids"] == 1


@pytest.mark.parametrize("row", [
    stamp(1, "2026-12-04T10:00:00"),
    {**stamp(1, CLOSES[0]), "source": "news"},
    stamp(1, CLOSES[0], published=CLOSES[1]),
    event(1, CLOSES[0]),
])
def test_bad_or_weak_evidence_rejected(row):
    assert align([row], CLOSES, "KR", AS_OF)["rejected_or_deferred"]["invalid"] == 1


def test_us_early_close_uses_explicit_calendar(tmp_path, capsys):
    closes = ["2026-11-27T13:00:00-05:00", "2026-11-30T16:00:00-05:00"]
    data = {"events": [{"symbol": "MSFT", "source": "SEC", "event_id": "0000789019-26-000001",
                       "published_at": "2026-11-27T19:00:00+00:00",
                       "first_observed_at": "2026-11-27T19:00:00+00:00"}], "session_closes": closes}
    path = tmp_path / "input.json"
    original = json.dumps(data)
    path.write_text(original)
    main(["--input", str(path), "--market", "US", "--as-of", closes[-1]])
    assert json.loads(capsys.readouterr().out)["assignments"][0]["session"] == "2026-11-30"
    assert path.read_text() == original
    assert not align(data["events"], closes, "US", "2026-11-27T20:00:00+00:00")["assignments"]


@pytest.mark.parametrize("closes", [[], CLOSES[::-1], CLOSES + [CLOSES[-1]]])
def test_invalid_calendars_rejected(closes):
    with pytest.raises(ValueError, match="session dates"):
        align([], closes, "KR", AS_OF)


def test_no_event_bucketing_into_truncated_calendar_start():
    earlier = stamp(1, "2026-12-03T11:00:00+09:00")
    result = align([earlier], CLOSES, "KR", AS_OF)
    assert not result["assignments"] and result["rejected_or_deferred"]["before_calendar"] == 1
