"""Finds the entities of this home that fit."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .convert import TWO_STATES, role_accepts
from .metrics import Candidate, fitting, suggest
from .model import number
from .presets import Preset, metric_hint
from .sessions import Role

_VALUE_DOMAINS = ("sensor", "input_number", "number")
_STATE_DOMAINS = ("sensor", *TWO_STATES, "input_select", "select")
_NOT_A_LIVE_VALUE = r"average|remaining|min\b|max\b|minimum|maximum|target|goal|increment|per hour"
_ROLE_WORDS = {
    Role.STATE: r"state|status|running|active|activity|belt",
    Role.SPEED: r"speed",
    Role.HEART_RATE: r"heart|pulse",
    Role.DURATION: r"duration|time|elapsed",
    Role.DISTANCE: r"distance",
    Role.STEPS: r"steps?\b",
    Role.CALORIES: r"calor|energy|kcal|burn",
}


@dataclass(frozen=True)
class Fit:
    """An entity that can be sent."""

    unit: str | None
    metric: str | None


def _unit(hass: HomeAssistant, state: State) -> str | None:
    if (unit := state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)) is not None:
        return str(unit)
    entity = er.async_get(hass).async_get(state.entity_id)
    return entity.unit_of_measurement if entity else None


def _text(hass: HomeAssistant, state: State) -> str:
    entity = er.async_get(hass).async_get(state.entity_id)
    key = (entity.translation_key or "") if entity else ""
    return f"{state.entity_id.replace('.', ' ')} {state.name} {key}"


def _own(hass: HomeAssistant, entity_id: str) -> bool:
    entity = er.async_get(hass).async_get(entity_id)
    return entity is not None and entity.platform == DOMAIN


def entities_for_values(
    hass: HomeAssistant, presets: Iterable[Preset], *, everything: bool
) -> dict[str, Fit]:
    """Return the entities that can be sent. "everything" only looks at the unit."""
    registry = er.async_get(hass)
    presets = list(presets)
    found = {}
    for state in hass.states.async_all(_VALUE_DOMAINS):
        unit = _unit(hass, state)
        fits = fitting(unit)
        value = number(state.state)
        missing = state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        if not fits or (value is None and not missing) or _own(hass, state.entity_id):
            continue
        metric = suggest(
            Candidate(
                text=_text(hass, state),
                unit=unit,
                device_class=state.attributes.get(ATTR_DEVICE_CLASS),
                state_class=state.attributes.get("state_class"),
                value=value,
            )
        )
        if entity := registry.async_get(state.entity_id):
            known, hint = metric_hint(presets, entity)
            if known:
                metric = hint if hint in fits else None
        if metric or everything:
            found[state.entity_id] = Fit(unit, metric)
    return found


def label(hass: HomeAssistant, entity_id: str) -> str:
    """Return the text for a form field about an entity."""
    state = hass.states.get(entity_id)
    return f"{state.name} ({entity_id})" if state else entity_id


def seems_daily(hass: HomeAssistant, entity_id: str) -> bool:
    """Guess if a counter starts at 0 every day."""
    state = hass.states.get(entity_id)
    text = _text(hass, state) if state else entity_id
    return bool(re.search(r"dail|today|\bday\b", text.lower().replace("_", " ")))


def entities_for_role(hass: HomeAssistant, role: Role, device_id: str | None) -> list[str]:
    """Return the entities that can have a role. A pulse may come from another device."""
    registry = er.async_get(hass)
    found = []
    for state in hass.states.async_all(_STATE_DOMAINS if role is Role.STATE else _VALUE_DOMAINS):
        entity = registry.async_get(state.entity_id)
        elsewhere = entity is None or entity.device_id != device_id
        if device_id and elsewhere and role is not Role.HEART_RATE:
            continue
        if _own(hass, state.entity_id):
            continue
        unit = _unit(hass, state)
        if role is Role.STATE:
            fits = unit is None and number(state.state) is None
        else:
            value = number(state.state)
            missing = state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            fits = role_accepts(role, unit) and (value is not None or missing)
            if role is Role.STEPS and not unit:
                fits = fits and "step" in _text(hass, state).lower()
        if fits:
            found.append(state.entity_id)
    return sorted(found)


def guess_roles(hass: HomeAssistant, device_id: str) -> dict[str, str]:
    """Return the most likely entity for each role of a device without a preset."""
    registry = er.async_get(hass)
    roles = {}
    for role in Role:
        for entity_id in entities_for_role(hass, role, device_id):
            entity = registry.async_get(entity_id)
            state = hass.states.get(entity_id)
            if entity is None or state is None or entity.device_id != device_id:
                continue
            text = _text(hass, state).lower().replace("_", " ")
            if re.search(_ROLE_WORDS[role], text) and not re.search(_NOT_A_LIVE_VALUE, text):
                roles[str(role)] = entity_id
                break
    return roles
