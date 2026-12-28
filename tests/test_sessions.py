import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import jsonschema
import pytest

from custom_components.vitalsink.sessions import Activity, Detector, Role, Workout

ZONE = ZoneInfo("Europe/Berlin")
START = datetime.fromisoformat("2026-06-01T18:00:00+02:00").timestamp()
SCHEMA = json.loads((Path(__file__).parent / "generic-format.schema.json").read_text())
PAD = {"state", "speed", "duration", "distance", "steps", "calories", "heart_rate"}
MINUTE = 60


class Pad:
    """Imitates a walking pad: 1 m/s, 2 steps per second, 1 kcal per 10 seconds."""

    def __init__(self, roles=PAD, restart_always=True, per_workout=True):
        self.roles = set(roles)
        self.restart_always = restart_always
        self.per_workout = per_workout
        self.detector = Detector(self.roles, 10 * MINUTE, per_workout)
        self.now = START
        self.seconds = 0
        self.done: list[Workout] = []

    def feed(self, role, value):
        if role not in self.roles:
            return
        if workout := self.detector.feed(self.now, role, value):
            self.done.append(workout)
        if self.restart_always:  # what is stored must be enough to go on
            data = json.loads(json.dumps(self.detector.as_dict()))
            self.detector = Detector(self.roles, 10 * MINUTE, self.per_workout, data)

    def counters(self):
        self.feed("distance", float(self.seconds))
        self.feed("duration", float(self.seconds))
        self.feed("steps", float(self.seconds * 2))
        self.feed("calories", self.seconds // 10)

    def walk(self, seconds, seen=True):
        if seen:
            self.feed("speed", 1.0)
            self.feed("state", Activity.ACTIVE)
        for _ in range(0, seconds, 5):
            self.now += 5
            self.seconds += 5
            if seen:
                self.counters()

    def stop(self, state=Activity.STOPPED):
        self.feed("speed", 0.0)
        self.feed("state", state)

    def lose(self):
        for role in self.roles:
            self.feed(role, None)

    def idle(self, seconds):
        self.now += seconds
        if workout := self.detector.tick(self.now):
            self.done.append(workout)

    def only(self) -> Workout:
        self.idle(60 * MINUTE)
        assert len(self.done) == 1
        return self.done[0]


def test_simple_workout():
    pad = Pad()
    pad.counters()
    pad.feed("heart_rate", 100)
    pad.walk(20 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert (workout.start, workout.end) == (START, START + 1200)
    assert workout.active_seconds == 1200
    assert workout.steps == 2400
    assert workout.totals == {
        "distance_m": 1200, "energy_kcal": 120, "avg_hr": 100, "max_hr": 100,
    }  # fmt: skip
    assert workout.curve[0] == {"t": 0, "hr": 100, "speed": 1.0}
    assert workout.curve[-1] == {"t": 1200, "hr": 100, "speed": 0}
    assert len(workout.curve) == 121


def test_message_fits_the_format():
    pad = Pad()
    pad.walk(10 * MINUTE)
    pad.stop()
    workout, steps = pad.only().items("Walking pad", "walking", ZONE)
    message = {
        "format": "vitalsink-generic-1",
        "source": "Walking pad",
        "readings": list(steps.readings),
        "workouts": [workout.workout],
    }
    jsonschema.validate(message, SCHEMA)
    assert workout.id == "workout@2026-06-01T16:00:00Z"
    assert steps.id == "steps@workout@2026-06-01T16:00:00Z"
    assert workout.workout["start"] == "2026-06-01T18:00:00+02:00"


# spec: workouts/One workout per use: Pause
@pytest.mark.parametrize("state", [Activity.PAUSED, Activity.STOPPED])
def test_pause(state):
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.stop(state)
    pad.idle(5 * MINUTE)
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.end - workout.start == 15 * MINUTE
    assert workout.active_seconds == 10 * MINUTE
    assert workout.totals["distance_m"] == 600
    assert {p["speed"] for p in workout.curve if 310 < p["t"] < 590} == {0}


# spec: workouts/One workout per use: Pause
def test_counters_start_again_after_a_pause():
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.stop()
    pad.idle(2 * MINUTE)
    pad.seconds = 0
    pad.walk(5 * MINUTE)
    pad.stop()
    assert pad.only().totals["distance_m"] == 600


def test_long_break_makes_two_workouts_without_counting_twice():
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.stop(Activity.PAUSED)
    pad.idle(20 * MINUTE)
    pad.walk(5 * MINUTE)
    pad.stop()
    pad.idle(60 * MINUTE)
    assert [w.totals["distance_m"] for w in pad.done] == [300, 300]
    assert pad.done[0].end == START + 300


# spec: workouts/One workout per use: Bluetooth drop
def test_bluetooth_drop():
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.lose()
    pad.walk(12 * MINUTE, seen=False)
    pad.walk(3 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.end - workout.start == 20 * MINUTE
    assert workout.totals["distance_m"] == 1200
    assert workout.steps == 2400
    # Nothing is invented for the time without a connection.
    assert not [p for p in workout.curve if 310 < p["t"] < 1010]


def test_drop_until_after_the_end():
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.lose()
    pad.walk(5 * MINUTE, seen=False)
    pad.idle(10 * MINUTE)
    pad.stop()
    pad.counters()
    workout = pad.only()
    assert workout.end - workout.start == 10 * MINUTE
    assert workout.totals["distance_m"] == 600


def test_drop_and_never_back():
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.lose()
    assert pad.only().end == START + 300


def test_zeros_right_after_connecting():
    # spec: workouts/One workout per use: Restart of Home Assistant
    """The walking pad integration reports "stopped" and 0 until the first message."""
    pad = Pad()
    pad.walk(5 * MINUTE)
    pad.lose()
    pad.walk(15 * MINUTE, seen=False)
    walked, pad.seconds = pad.seconds, 0
    pad.stop()
    pad.counters()
    pad.seconds = walked
    pad.now += 3
    pad.counters()
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.totals["distance_m"] == 1500
    assert workout.start == START


def test_restart_of_home_assistant():
    pad = Pad()
    pad.walk(5 * MINUTE)
    seen = pad.now
    pad.walk(20 * MINUTE, seen=False)
    pad.detector = Detector(PAD, 10 * MINUTE, True, pad.detector.as_dict())
    pad.detector.resume_after_restart(pad.now, seen)
    pad.lose()
    pad.idle(30)
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.start == START
    assert workout.totals["distance_m"] == 1800


def test_long_restart_waits_for_the_device_before_it_decides():
    pad = Pad()
    pad.walk(5 * MINUTE)
    seen = pad.now
    pad.idle(0)
    pad.now += 40 * MINUTE
    pad.detector.resume_after_restart(pad.now, seen)
    pad.idle(60)
    assert pad.done == []
    pad.idle(61)
    assert pad.done[0].end == seen


# spec: workouts/One workout per use: Old totals on the display
def test_old_totals_on_the_display():
    pad = Pad()
    pad.seconds = 1800
    pad.counters()  # still there from yesterday
    pad.idle(60 * MINUTE)
    pad.feed("state", Activity.ACTIVE)
    pad.seconds = 0
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.totals["distance_m"] == 300
    assert workout.start == START + 3600


def test_connected_in_the_middle():
    pad = Pad()
    pad.now += 10 * MINUTE
    pad.seconds = 600
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.start == START
    assert workout.totals["distance_m"] == 900


def test_lifetime_counters():
    pad = Pad(per_workout=False)
    pad.seconds = 1_000_000
    pad.walk(5 * MINUTE)
    pad.stop()
    # The first value is only a start when nothing is known from before.
    assert pad.only().totals["distance_m"] == 295


def test_only_speed():
    pad = Pad(roles={"speed"})
    pad.walk(5 * MINUTE)
    pad.stop()
    workout = pad.only()
    assert workout.active_seconds == 300
    assert workout.totals == {}


def test_only_counters():
    pad = Pad(roles={"distance"})
    pad.counters()
    pad.walk(5 * MINUTE)
    pad.idle(5 * MINUTE)
    pad.walk(5 * MINUTE)
    workout = pad.only()
    assert workout.totals["distance_m"] == 600
    assert 585 <= workout.active_seconds <= 600


def test_over_midnight_and_the_end_of_summer_time():
    pad = Pad()
    pad.now = datetime.fromisoformat("2026-10-25T02:30:00+02:00").timestamp()
    pad.walk(45 * MINUTE)
    pad.stop()
    [workout, _] = pad.only().items("Pad", "walking", ZONE)
    assert workout.workout["start"] == "2026-10-25T02:30:00+02:00"
    assert workout.workout["end"] == "2026-10-25T02:15:00+01:00"


def test_very_long_workout_has_a_short_curve():
    pad = Pad(restart_always=False)
    pad.walk(6 * 3600)
    pad.stop()
    assert len(pad.only().curve) <= 1001


def test_nothing_without_a_start():
    pad = Pad()
    pad.stop()
    pad.counters()
    pad.lose()
    pad.idle(60 * MINUTE)
    assert pad.done == []
    assert Role.STATE in PAD
