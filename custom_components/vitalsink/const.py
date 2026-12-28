"""Names used in several places."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "vitalsink"

CONF_MAX_BYTES: Final = "max_bytes"

SUBENTRY_VALUES: Final = "values"
SUBENTRY_WORKOUT: Final = "workout"

# Values
CONF_ENTITIES: Final = "entities"
CONF_METRIC: Final = "metric"
CONF_DAILY: Final = "daily"
CONF_PERIOD: Final = "period"

# Workouts
CONF_ROLES: Final = "roles"
CONF_ACTIVITY: Final = "activity"
CONF_ACTIVE_STATES: Final = "active_states"
CONF_PAUSED_STATES: Final = "paused_states"
CONF_PER_WORKOUT: Final = "per_workout"
CONF_SHARED: Final = "shared"
CONF_SEND_STEPS: Final = "send_steps"
CONF_MIN_MINUTES: Final = "min_minutes"
CONF_BREAK_MINUTES: Final = "break_minutes"
CONF_EXPIRE_HOURS: Final = "expire_hours"

EVENT_TYPES: Final = ["finished", "confirmed", "dropped", "expired"]
