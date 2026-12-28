from datetime import datetime
from zoneinfo import ZoneInfo

from custom_components.vitalsink.measurements import Measurements

ZONE = ZoneInfo("Europe/Berlin")
START = datetime.fromisoformat("2026-06-01T08:00:00+02:00").timestamp()


def make(period: int = 60) -> Measurements:
    # spec: values/Single measurements: Weight settles
    return Measurements("Scale", ZONE, period)


def test_only_the_settled_weight():
    m = make()
    assert m.feed(START, "weight", 40.0, "kg") == []
    assert m.feed(START + 2, "weight", 71.0, "kg") == []
    assert m.feed(START + 5, "weight", 71.4, "kg") == []
    assert m.next_due == START + 15
    assert m.settle(START + 14) == []
    [item] = m.settle(START + 15)
    assert item.id == "weight@2026-06-01T06:00:05Z"
    assert item.readings == (
        {
            "id": item.id,
            "metric": "weight",
            "value": 71.4,
            "unit": "kg",
            "start": "2026-06-01T08:00:05+02:00",
        },
    )
    assert m.next_due is None


# spec: values/Single measurements: Restart
def test_same_value_after_a_restart():
    m = make()
    m.feed(START, "weight", 71.4, "kg")
    m.settle(START + 10)
    m = Measurements("Scale", ZONE, 60, m.as_dict())
    assert m.feed(START + 500, "weight", 71.4, "kg") == []
    assert m.next_due is None


def test_value_from_before_the_setup():
    m = make()
    m.seed("weight", 71.4, "kg")
    m.feed(START, "weight", 71.4, "kg")
    assert m.next_due is None


# spec: values/Single measurements: Blood pressure
def test_blood_pressure_is_one_record():
    m = make()
    m.feed(START, "blood_pressure_systolic", 118, "mmHg")
    m.feed(START + 1, "blood_pressure_diastolic", 76, "mmHg")
    [item] = m.settle(START + 20)
    assert [r["value"] for r in item.readings] == [118, 76]
    assert {r["id"] for r in item.readings} == {"blood_pressure@2026-06-01T06:00:01Z"}
    # Only one half changes. The other one is still part of the new measurement.
    m.feed(START + 600, "blood_pressure_systolic", 121, "mmHg")
    [item] = m.settle(START + 620)
    assert [r["value"] for r in item.readings] == [121, 76]


# spec: values/Single measurements: Pulse every second
def test_pulse_is_thinned_out():
    m = make()
    items = [i for s in range(180) for i in m.feed(START + s, "heart_rate", 60 + s, "bpm")]
    assert [i.readings[0]["value"] for i in items] == [60, 120, 180]


def test_zero_is_not_a_measurement():
    m = make()
    assert m.feed(START, "heart_rate", 0, "bpm") == []
    m.feed(START, "weight", 0, "kg")
    assert m.next_due is None
