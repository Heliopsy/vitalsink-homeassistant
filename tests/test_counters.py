from datetime import datetime
from zoneinfo import ZoneInfo

from custom_components.vitalsink.counters import DayCounter, Meter

ZONE = ZoneInfo("Europe/Berlin")


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=ZONE).timestamp()


def run(daily: bool, *changes: tuple[str, float]) -> dict[str, float]:
    counter = DayCounter(daily, ZONE)
    for when, value in changes:
        counter.feed(at(when), value)
        # A restart after every change must make no difference.
        counter = DayCounter(daily, ZONE, counter.as_dict())
    return {day: total for day, total in counter.days.items() if total}


# spec: values/Counters are never counted twice: Reset
def test_running_counter_with_reset():
    assert run(
        False,
        ("2026-06-01T08:00", 10_000),
        ("2026-06-01T09:00", 10_900),
        ("2026-06-01T10:00", 0),
        ("2026-06-01T11:00", 200),
    ) == {"2026-06-01": 1100}


def test_first_value_of_a_running_counter_is_only_a_start():
    assert run(False, ("2026-06-01T08:00", 10_000)) == {}


def test_reset_that_nobody_saw():
    assert run(False, ("2026-06-01T08:00", 500), ("2026-06-01T09:00", 30)) == {"2026-06-01": 30}


def test_small_fall_is_a_correction():
    assert run(
        False, ("2026-06-01T08:00", 0), ("2026-06-01T09:00", 1000), ("2026-06-01T10:00", 990),
        ("2026-06-01T11:00", 1010),
    ) == {"2026-06-01": 1010}  # fmt: skip


def test_zero_for_a_moment_is_not_a_reset():
    meter = Meter()
    assert [meter.feed(ts, v) for ts, v in [(0, 500), (10, 0), (15, 520), (900, 530)]] == [
        0, 0, 20, 10,
    ]  # fmt: skip


def test_real_reset_counts_again():
    meter = Meter()
    assert sum(meter.feed(ts, v) for ts, v in [(0, 500), (10, 0), (300, 520)]) == 520


def test_midnight_splits_a_running_counter():
    assert run(
        False, ("2026-06-01T23:00", 100), ("2026-06-01T23:50", 300), ("2026-06-02T00:10", 350)
    ) == {"2026-06-01": 200, "2026-06-02": 50}


def test_daily_total():
    assert run(
        True,
        ("2026-06-01T12:00", 3000),
        ("2026-06-01T20:00", 5000),
        ("2026-06-02T00:00:05", 0),
        ("2026-06-02T09:00", 800),
    ) == {"2026-06-01": 5000, "2026-06-02": 800}


# spec: values/Counters are never counted twice: Late delivery of a daily total
def test_daily_total_that_arrives_late():
    assert run(
        True,
        ("2026-06-01T23:00", 5000),
        ("2026-06-02T00:20", 5200),
        ("2026-06-02T08:00", 100),
    ) == {"2026-06-01": 5200, "2026-06-02": 100}


def test_daily_total_after_a_day_without_home_assistant():
    assert run(True, ("2026-06-01T20:00", 500), ("2026-06-02T21:00", 800)) == {
        "2026-06-01": 500,
        "2026-06-02": 800,
    }
    assert run(True, ("2026-06-01T20:00", 5000), ("2026-06-02T21:00", 4900)) == {
        "2026-06-01": 5000,
        "2026-06-02": 4900,
    }


def test_same_value_again_is_nothing_new():
    counter = DayCounter(True, ZONE)
    counter.feed(at("2026-06-01T20:00"), 5000)
    assert counter.feed(at("2026-06-02T08:00"), 5000) is None


# spec: values/Counters are never counted twice: Midnight and daylight saving time
def test_days_with_23_and_25_hours():
    for day, start, end in [
        ("2026-03-29", "2026-03-29T00:00:00+01:00", "2026-03-29T23:59:59+02:00"),
        ("2026-10-25", "2026-10-25T00:00:00+02:00", "2026-10-25T23:59:59+01:00"),
    ]:
        counter = DayCounter(True, ZONE)
        counter.feed(at(f"{day}T12:00"), 100)
        counter.until[day] = at(f"{day}T23:59") + 9999
        item = counter.item("Phone", "steps", "count", day)
        assert item is not None
        assert item.id == f"steps@day-{day}"
        assert (item.readings[0]["start"], item.readings[0]["end"]) == (start, end)


def test_the_hour_that_exists_twice():
    counter = DayCounter(False, ZONE)
    first = datetime.fromisoformat("2026-10-25T02:30:00+02:00").timestamp()
    counter.feed(first, 100)
    counter.feed(first + 3600, 150)  # 02:30 again
    assert counter.days == {"2026-10-25": 50}


def test_history_never_lowers_a_day():
    counter = DayCounter(False, ZONE, {"days": {"2026-06-01": 900}})
    counter.raise_to("2026-06-01", 400, 0)
    assert counter.days["2026-06-01"] == 900
    counter.raise_to("2026-06-01", 1200, 0)
    assert counter.days["2026-06-01"] == 1200


# spec: values/Counters are never counted twice: Reset
def test_new_start_soon_passes_a_low_old_value():
    meter = Meter()
    values = [35, 0, 10, 20, 30, 40, 64]
    increases = [meter.feed(1000 + 5 * i, value) for i, value in enumerate(values)]
    assert sum(increases[1:]) == 64


def test_glitch_jumps_back_at_once():
    meter = Meter()
    increases = [meter.feed(1000 + 5 * i, v) for i, v in enumerate([35, 0, 0, 36, 40])]
    assert sum(increases[1:]) == 5
