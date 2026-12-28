"""What vitalsink accepts, and which Home Assistant entity fits it."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    """How a metric behaves over time."""

    SPOT = "spot"  # one value now and then, such as a weight
    FLOW = "flow"  # changes all the time, such as a pulse
    COUNTER = "counter"  # adds up


# Home Assistant's unit: vitalsink's unit. "cal" is missing on purpose, because some
# sources mean kilocalories by it. kWh is missing because it is electricity.
_PULSE = {"bpm": "bpm", "BPM": "bpm", "beats/min": "bpm"}
_BREATHS = {"breaths/min": "breaths/min", "br/min": "breaths/min", "brpm": "breaths/min"}
_MILLISECONDS = {"ms": "ms", "s": "s"}
_PERCENT = {"%": "%"}
_TEMPERATURE = {"°C": "degC", "°F": "degF", "K": "K"}
_PRESSURE = {"mmHg": "mmHg", "kPa": "kPa"}
_GLUCOSE = {"mmol/L": "mmol/L", "mg/dL": "mg/dL"}
_VO2 = {"mL/kg/min": "mL/kg/min", "ml/kg/min": "mL/kg/min"}
_POINTS = {"": "points", "points": "points", "score": "points"}
_MASS = {"kg": "kg", "g": "g", "lb": "lb", "st": "st"}
_LENGTH = {unit: unit for unit in ("m", "km", "cm", "mm", "mi", "yd", "ft", "in")}
_COUNT = {"": "count", "count": "count", "steps": "count", "step": "count", "floors": "count"}
_ENERGY = {"kcal": "kcal", "kJ": "kJ", "J": "J"}
_TIME = {"min": "min", "h": "h", "s": "s", "ms": "ms"}
_VOLUME = {"mL": "mL", "L": "L", "fl. oz.": "fl_oz_us"}

# Factors to the unit that counters are added up in.
_BASE: dict[str, tuple[str, float]] = {
    "count": ("count", 1),
    "m": ("m", 1),
    "km": ("m", 1000),
    "cm": ("m", 0.01),
    "mm": ("m", 0.001),
    "mi": ("m", 1609.344),
    "yd": ("m", 0.9144),
    "ft": ("m", 0.3048),
    "in": ("m", 0.0254),
    "kcal": ("kcal", 1),
    "kJ": ("kcal", 1 / 4.184),
    "J": ("kcal", 1 / 4184),
    "min": ("min", 1),
    "h": ("min", 60),
    "s": ("min", 1 / 60),
    "ms": ("min", 1 / 60_000),
    "mL": ("mL", 1),
    "L": ("mL", 1000),
    "fl_oz_us": ("mL", 29.5735295625),
}


@dataclass(frozen=True)
class Metric:
    """One metric of vitalsink."""

    kind: Kind
    units: Mapping[str, str]
    can_be_zero: bool = False


METRICS: dict[str, Metric] = {
    "weight": Metric(Kind.SPOT, _MASS),
    "body_fat": Metric(Kind.SPOT, _PERCENT),
    "body_water": Metric(Kind.SPOT, _PERCENT),
    "muscle_mass": Metric(Kind.SPOT, _MASS),
    "lean_mass": Metric(Kind.SPOT, _MASS),
    "bone_mass": Metric(Kind.SPOT, _MASS),
    "height": Metric(Kind.SPOT, _LENGTH),
    "blood_pressure_systolic": Metric(Kind.SPOT, _PRESSURE),
    "blood_pressure_diastolic": Metric(Kind.SPOT, _PRESSURE),
    "heart_rate": Metric(Kind.FLOW, _PULSE),
    "resting_heart_rate": Metric(Kind.SPOT, _PULSE),
    "hrv_rmssd": Metric(Kind.SPOT, _MILLISECONDS),
    "hrv_sdnn": Metric(Kind.SPOT, _MILLISECONDS),
    "respiratory_rate": Metric(Kind.FLOW, _BREATHS),
    "oxygen_saturation": Metric(Kind.FLOW, _PERCENT),
    "body_temperature": Metric(Kind.FLOW, _TEMPERATURE),
    "skin_temperature_change": Metric(Kind.FLOW, _TEMPERATURE, can_be_zero=True),
    "blood_glucose": Metric(Kind.FLOW, _GLUCOSE),
    "vo2_max": Metric(Kind.SPOT, _VO2),
    "stress": Metric(Kind.FLOW, _POINTS, can_be_zero=True),
    "body_battery": Metric(Kind.FLOW, _POINTS, can_be_zero=True),
    "sleep_score": Metric(Kind.SPOT, _POINTS),
    "readiness_score": Metric(Kind.SPOT, _POINTS),
    "steps": Metric(Kind.COUNTER, _COUNT),
    "distance": Metric(Kind.COUNTER, _LENGTH),
    "floors": Metric(Kind.COUNTER, _COUNT),
    "active_energy": Metric(Kind.COUNTER, _ENERGY),
    "resting_energy": Metric(Kind.COUNTER, _ENERGY),
    "total_energy": Metric(Kind.COUNTER, _ENERGY),
    "moderate_activity": Metric(Kind.COUNTER, _TIME),
    "vigorous_activity": Metric(Kind.COUNTER, _TIME),
    "hydration": Metric(Kind.COUNTER, _VOLUME),
}

BLOOD_PRESSURE = ("blood_pressure_systolic", "blood_pressure_diastolic")


@dataclass(frozen=True)
class Candidate:
    """What is known about an entity when suggesting a metric for it."""

    text: str
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    value: float | None = None


@dataclass(frozen=True)
class _Rule:
    metric: str | None  # None stops the search: the entity is not what it seems
    words: str = ""
    # In vitalsink's unit for this metric. A current value outside means something else.
    between: tuple[float, float] | None = None
    not_class: tuple[str, ...] = ()
    counting: bool = False


# The first rule whose unit and words fit wins.
_RULES = (
    _Rule("blood_pressure_systolic", r"systol|\bsys\b"),
    _Rule("blood_pressure_diastolic", r"diastol|\bdia\b"),
    _Rule("resting_heart_rate", r"rest"),
    _Rule("heart_rate"),
    _Rule("hrv_sdnn", r"sdnn"),
    _Rule("hrv_rmssd", r"rmssd|\bhrv\b|variability"),
    _Rule("respiratory_rate"),
    _Rule("oxygen_saturation", r"spo2|oxygen|saturation"),
    _Rule("body_fat", r"\bfat\b", (2, 75)),
    _Rule("body_water", r"\bwater\b", (20, 80), not_class=("humidity", "moisture", "battery")),
    _Rule("skin_temperature_change", r"skin.*(change|deviation|variation)"),
    _Rule(None, r"\bskin\b|room|outdoor|outside|water|boiler|freezer|fridge"),
    _Rule("body_temperature", r"\bbody\b|fever|basal|thermometer", (30, 45)),
    _Rule("blood_glucose"),
    _Rule("vo2_max"),
    # Raw values of a scale that is still settling, and parts of the body without a metric.
    _Rule(None, r"non.?stabili|real.?time|visceral|ideal|\bfat mass\b|hydration|protein"),
    _Rule("muscle_mass", r"muscle"),
    _Rule("bone_mass", r"\bbones?\b"),
    _Rule("lean_mass", r"\blean\b|fat.free"),
    _Rule("weight", r"weight|\bmass\b|scale", (2, 400)),
    _Rule("height", r"height", (0.4, 2.6)),
    _Rule("body_battery", r"body battery"),
    _Rule("stress", r"stress"),
    _Rule("sleep_score", r"sleep score"),
    _Rule("readiness_score", r"readiness"),
    _Rule(None, r"goal|target|per hour|per minute|average|remaining|rate"),
    _Rule("steps", r"steps?\b|step count"),
    _Rule("floors", r"floors?\b|stairs"),
    _Rule("distance", counting=True),
    _Rule("resting_energy", r"rest|basal|\bbmr\b|metabol"),
    _Rule("total_energy", r"total.*(calor|energy)|(calor|energy).*total"),
    _Rule("active_energy", r"calor|energy|burn|kcal"),
    _Rule("moderate_activity", r"moderate"),
    _Rule("vigorous_activity", r"vigorous|intense"),
    _Rule("hydration", r"drink|hydrat|intake|bottle"),
)

_TO_COMPARE = {
    "degF": lambda v: (v - 32) * 5 / 9,
    "K": lambda v: v - 273.15,
    "g": lambda v: v / 1000,
    "lb": lambda v: v * 0.45359237,
    "st": lambda v: v * 6.35029318,
    "km": lambda v: v * 1000,
    "cm": lambda v: v / 100,
    "mm": lambda v: v / 1000,
    "in": lambda v: v * 0.0254,
    "ft": lambda v: v * 0.3048,
}


def fitting(unit: str | None) -> list[str]:
    """Return the metrics that accept a unit."""
    return [name for name, metric in METRICS.items() if (unit or "") in metric.units]


def suggest(candidate: Candidate) -> str | None:
    """Return the metric that an entity most likely measures."""
    unit = candidate.unit or ""
    text = re.sub(r"[^\w%]+|_", " ", candidate.text.lower())
    fits = fitting(unit)
    if not fits:
        return None
    if not unit and candidate.value is None and candidate.state_class is None:
        return None  # some text, not a number
    for rule in _RULES:
        if rule.metric is not None and rule.metric not in fits:
            continue
        if candidate.device_class in rule.not_class:
            continue
        if rule.words and not re.search(rule.words, text):
            continue
        if rule.counting and candidate.state_class not in ("total", "total_increasing"):
            continue
        if rule.metric is None:
            return None
        if METRICS[rule.metric].kind is Kind.COUNTER and candidate.state_class == "measurement":
            continue  # a rate or a goal, not something that adds up
        if rule.between and candidate.value is not None:
            to_compare = _TO_COMPARE.get(METRICS[rule.metric].units[unit])
            value = to_compare(candidate.value) if to_compare else candidate.value
            if not rule.between[0] <= value <= rule.between[1]:
                continue
        return rule.metric
    return None


def to_base(metric: str, value: float, unit: str | None) -> tuple[float, str] | None:
    """Convert the value of a counter to the unit it is added up in."""
    known = METRICS[metric].units.get(unit or "")
    if known is None:
        return None
    base, factor = _BASE[known]
    return value * factor, base


def usable(metric: str, value: float) -> bool:
    """Tell measured values from the 0 that many devices show without a measurement."""
    if metric == "skin_temperature_change":
        return True
    return value > 0 or (value == 0 and METRICS[metric].can_be_zero)
