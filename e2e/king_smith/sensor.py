from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event

HELPERS = [
    "input_boolean.reachable",
    "input_select.state",
    "input_number.seconds",
    "input_number.speed",
]
# The names, units and classes of the real integration: 1 m and 2 steps per second.
SENSORS = {
    "state": (None, "enum", None, lambda seconds, speed, state: state),
    "current_speed": ("km/h", "speed", "measurement", lambda seconds, speed, state: speed),
    "duration": ("s", "duration", "total_increasing", lambda seconds, *_: int(seconds)),
    "distance": ("km", "distance", "total_increasing", lambda seconds, *_: seconds / 1000),
    "steps": ("steps", None, "total_increasing", lambda seconds, *_: int(seconds * 2)),
    "calories": ("kcal", None, "total_increasing", lambda seconds, *_: int(seconds // 10)),
    "calories_per_hour": ("kcal/h", None, "measurement", lambda *_: 360),
    "max_speed": ("km/h", "speed", None, lambda *_: 6),
    "heart_rate": ("bpm", None, "measurement", lambda *_: None),
}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(PadSensor(key) for key in SENSORS)


class PadSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_info = DeviceInfo(identifiers={("king_smith", "pad")}, name="WalkingPad")

    def __init__(self, key):
        self._attr_name = key.replace("_", " ").capitalize()
        self._attr_translation_key = f"walkingpad_{key}"
        self._attr_unique_id = f"00:00:5E:00:53:01-walkingpad_{key}"
        unit, kind, state_class, self._calculate = SENSORS[key]
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = kind
        self._attr_state_class = state_class

    async def async_added_to_hass(self):
        self.async_on_remove(async_track_state_change_event(self.hass, HELPERS, self._changed))
        self._read()

    @callback
    def _changed(self, event):
        self._read()
        self.async_write_ha_state()

    def _read(self):
        reachable, state, seconds, speed = (self.hass.states.get(entity) for entity in HELPERS)
        self._attr_available = None not in (reachable, state, seconds, speed) and (
            reachable.state == "on"
        )
        if self._attr_available:
            self._attr_native_value = self._calculate(
                float(seconds.state), float(speed.state), state.state
            )
