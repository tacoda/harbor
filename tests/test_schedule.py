from datetime import datetime, timedelta

import pytest

from harbor import schedule

NOW = datetime(2026, 12, 13, 10, 0).astimezone()


def test_every_accepts_minutes_hours_and_days():
    assert schedule.parse_every("30m") == 1800
    assert schedule.parse_every("2h") == 7200
    assert schedule.parse_every("1d") == 86400
    assert schedule.parse_every("15S") == 15
    with pytest.raises(ValueError):
        schedule.parse_every("tomorrow")


def test_every_waits_one_interval_for_a_new_schedule():
    assert schedule.next_run(NOW, every="1h") == NOW + timedelta(hours=1)
    assert schedule.next_run(NOW, every="1h", last_run=NOW - timedelta(hours=2)) == \
        NOW - timedelta(hours=1)
    assert schedule.due(NOW, every="1h", last_run=NOW - timedelta(hours=2))


def test_daily_at_uses_today_or_tomorrow():
    assert schedule.next_run(NOW, at="09:00") == \
        NOW.replace(hour=9, minute=0) + timedelta(days=1)
    assert schedule.next_run(NOW, at="18:00") == NOW.replace(hour=18, minute=0)
    assert schedule.due(NOW, at="09:00", last_run=NOW - timedelta(days=1))
    assert not schedule.due(NOW, at="18:00")


def test_days_pick_the_next_matching_day():
    # 2026-12-13 is a Sunday. The next Monday 09:00 is tomorrow.
    assert schedule.next_run(NOW, at="09:00", days=["mon"]) == \
        NOW.replace(hour=9, minute=0) + timedelta(days=1)
    with pytest.raises(ValueError):
        schedule.next_run(NOW, every="1h", days=["mon"])
    with pytest.raises(ValueError):
        schedule.next_run(NOW, at="09:00", days=["noday"])


def test_summary_and_no_schedule():
    assert schedule.summarize(every="2h") == "every 2h"
    assert schedule.summarize(at="09:00") == "daily at 09:00"
    assert schedule.summarize(at="09:00", days=["mon", "wed"]) == "Mon, Wed at 09:00"
    assert schedule.summarize() == "when I run it"
    assert schedule.next_run(NOW) is None
    assert not schedule.due(NOW)
