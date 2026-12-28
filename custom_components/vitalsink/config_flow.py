"""Setup by clicking."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time, timedelta
from typing import Any

import probatio
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    FlowType,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_CODE, CONF_NAME, CONF_TOKEN, CONF_URL
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    DeviceSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    StateSelector,
    StateSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .client import (
    CertificateError,
    Client,
    ClientError,
    FormatOffError,
    InvalidAddressError,
    NotEncryptedError,
    UnreachableError,
    WrongCodeError,
    clean_address,
)
from .const import (
    CONF_ACTIVE_STATES,
    CONF_ACTIVITY,
    CONF_BREAK_MINUTES,
    CONF_DAILY,
    CONF_ENTITIES,
    CONF_EXPIRE_HOURS,
    CONF_MAX_BYTES,
    CONF_METRIC,
    CONF_MIN_MINUTES,
    CONF_PAUSED_STATES,
    CONF_PER_WORKOUT,
    CONF_PERIOD,
    CONF_ROLES,
    CONF_SEND_STEPS,
    CONF_SHARED,
    DOMAIN,
    SUBENTRY_VALUES,
    SUBENTRY_WORKOUT,
)
from .convert import TWO_STATES
from .history import Preview, async_collect, queue
from .metrics import METRICS, Kind, fitting
from .presets import Preset, async_presets, machines, roles_of
from .sessions import TELLS_ACTIVITY, Role
from .sources import WorkoutSource
from .suggest import entities_for_role, entities_for_values, guess_roles, label, seems_daily

# The names that Health Connect uses, because vitalsink gets the same ones from phones.
ACTIVITIES = [
    "walking",
    "running_treadmill",
    "biking_stationary",
    "rowing_machine",
    "elliptical",
    "stair_climbing_machine",
    "strength_training",
]
PERIODS = ["1", "60", "300", "900", "3600"]
_OTHER = "other"
_CODE = TextSelector(TextSelectorConfig(autocomplete="off"))
_URL = TextSelector(TextSelectorConfig(type=TextSelectorType.URL, autocomplete="url"))


def _list(options: list[str], translation_key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options, translation_key=translation_key, mode=SelectSelectorMode.LIST
        )
    )


def _choice(name: str, chosen: str | None) -> probatio.Marker:
    """Return the key of a field that needs an answer.

    The frontend fills a required choice with its first option. Without a suggestion that would
    be a guess, so the field is optional there and is checked here.
    """
    return probatio.Required(name, default=chosen) if chosen else probatio.Optional(name)


def _whole_number(low: int, high: int, unit: str) -> Any:
    selector = NumberSelector(
        NumberSelectorConfig(
            min=low, max=high, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement=unit
        )
    )
    return probatio.All(selector, probatio.Coerce(int))


class VitalsinkFlow(ConfigFlow, domain=DOMAIN):
    """Pairs with a server."""

    VERSION = 1

    async def _pair(self, address: str, code: str) -> tuple[dict[str, Any], dict[str, str]]:
        """Return the data of the entry, or what is wrong."""
        try:
            address = clean_address(address)
            client = Client(async_get_clientsession(self.hass), address)
            token, max_bytes = await client.pair(code.strip().upper())
        except NotEncryptedError:
            return {}, {CONF_URL: "not_encrypted"}
        except InvalidAddressError:
            return {}, {CONF_URL: "invalid_address"}
        except WrongCodeError:
            return {}, {CONF_CODE: "wrong_code"}
        except CertificateError:
            return {}, {"base": "certificate"}
        except UnreachableError:
            return {}, {"base": "unreachable"}
        except FormatOffError:
            return {}, {"base": "format_off"}
        except ClientError:
            return {}, {"base": "unexpected_answer"}
        return {CONF_URL: address, CONF_TOKEN: token, CONF_MAX_BYTES: max_bytes}, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the address and the code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._pair(user_input[CONF_URL], user_input[CONF_CODE])
            if not errors:
                return self.async_create_entry(title=user_input[CONF_NAME], data=data)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_NAME, default="vitalsink"): TextSelector(),
                probatio.Required(CONF_URL): _URL,
                probatio.Required(CONF_CODE): _CODE,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Go on with what to send, because Home Assistant shows no button for it here."""
        known = machines(self.hass, await async_presets(self.hass))
        for kind in (SUBENTRY_WORKOUT,) if known else (SUBENTRY_VALUES, SUBENTRY_WORKOUT):
            following = await self.hass.config_entries.subentries.async_init(
                (result["result"].entry_id, kind), context={"source": SOURCE_USER}
            )
            if following["type"] is FlowResultType.FORM:
                result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, following["flow_id"])
                break
        return result

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start when the server refused the token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new code."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._pair(entry.data[CONF_URL], user_input[CONF_CODE])
            if not errors:
                return self.async_update_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_CODE): _CODE}),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address. The token is not sent to a new address, so ask for a code."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._pair(user_input[CONF_URL], user_input[CONF_CODE])
            if not errors:
                return self.async_update_and_abort(entry, data=data)
        schema = probatio.Schema(
            {probatio.Required(CONF_URL): _URL, probatio.Required(CONF_CODE): _CODE}
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or entry.data),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        """Return the form for older data."""
        return HistoryFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: Any
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return what can be sent."""
        return {SUBENTRY_VALUES: ValuesFlow, SUBENTRY_WORKOUT: WorkoutFlow}


class _SourceFlow(ConfigSubentryFlow):
    """What both kinds of sources have in common."""

    def _start(self) -> dict[str, Any]:
        """Return the present settings when changing a source."""
        if self.source == SOURCE_RECONFIGURE:
            return dict(self._get_reconfigure_subentry().data)
        return {}

    def _check_name(self, name: str) -> str | None:
        """Return what is wrong with the name of a source."""
        if not 1 <= len(name) <= 60 or "/" in name or not name.isprintable():
            return "invalid_name"
        own = self._reconfigure_subentry_id if self.source == SOURCE_RECONFIGURE else None
        for subentry in self._get_entry().subentries.values():
            if subentry.subentry_id != own and subentry.data[CONF_NAME] == name:
                return "name_used"
        return None

    def _finish(self, data: dict[str, Any]) -> SubentryFlowResult:
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=data[CONF_NAME],
                data=data,
            )
        return self.async_create_entry(title=data[CONF_NAME], data=data)


class ValuesFlow(_SourceFlow):
    """Entities, each with a metric."""

    def __init__(self) -> None:
        """Start empty."""
        self._data: dict[str, Any] = {}
        self._all = False
        self._labels: dict[str, str] = {}
        self._units: dict[str, str | None] = {}
        self._suggested: dict[str, str | None] = {}

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a source."""
        self._data = self._start()
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Choose the entities."""
        presets = await async_presets(self.hass)
        errors: dict[str, str] = {}
        old = self._data.get(CONF_ENTITIES, {})
        chosen = list(old)
        name = self._data.get(CONF_NAME)
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            chosen = user_input.get(CONF_ENTITIES, [])
            if user_input.get("show_all") and not self._all:
                self._all = True
            elif problem := self._check_name(name):
                errors[CONF_NAME] = problem
            elif not chosen:
                errors[CONF_ENTITIES] = "nothing_chosen"
            else:
                found = entities_for_values(self.hass, presets, everything=True)
                self._units = {e: found[e].unit for e in chosen if e in found}
                self._suggested = {e: found[e].metric for e in chosen if e in found}
                self._data = {
                    **self._data,
                    CONF_NAME: name,
                    CONF_ENTITIES: {e: old.get(e, {}) for e in chosen if e in found},
                }
                if self._data[CONF_ENTITIES]:
                    return await self.async_step_metrics()
                errors[CONF_ENTITIES] = "nothing_chosen"

        offered = entities_for_values(self.hass, presets, everything=self._all)
        if not self._all:
            for subentry in self._get_entry().subentries.values():
                for entity in subentry.data.get(CONF_ROLES, {}).values():
                    offered.pop(entity, None)
        if not offered and not self._all:
            self._all = True
            offered = entities_for_values(self.hass, presets, everything=True)
        if not offered:
            return self.async_abort(reason="nothing_fits")
        schema: dict[Any, Any] = {
            probatio.Required(CONF_NAME): TextSelector(),
            probatio.Optional(CONF_ENTITIES): EntitySelector(
                EntitySelectorConfig(include_entities=sorted({*offered, *chosen}), multiple=True)
            ),
        }
        if not self._all:
            schema[probatio.Optional("show_all", default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(schema), {CONF_NAME: name, CONF_ENTITIES: chosen}
            ),
            errors=errors,
        )

    async def async_step_metrics(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose what each entity measures."""
        entities = self._data[CONF_ENTITIES]
        errors: dict[str, str] = {}
        if user_input is None:
            self._labels = {label(self.hass, entity): entity for entity in entities}
        else:
            chosen = {self._labels[text]: metric for text, metric in user_input.items()}
            errors = {text: "choose" for text in self._labels if text not in user_input}
            if errors:
                pass
            elif len(set(chosen.values())) < len(chosen):
                errors["base"] = "metric_twice"
            else:
                for entity, metric in chosen.items():
                    entities[entity] = {**entities[entity], CONF_METRIC: metric}
                return await self.async_step_details()
        schema: dict[Any, Any] = {}
        for text, entity in self._labels.items():
            options = fitting(self._units[entity])
            before = entities[entity].get(CONF_METRIC) or self._suggested[entity]
            chosen_before = (user_input or {}).get(text) or before
            if not chosen_before and len(options) == 1:
                chosen_before = options[0]
            schema[_choice(text, chosen_before)] = SelectSelector(
                SelectSelectorConfig(
                    options=options,
                    translation_key="metric",
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        return self.async_show_form(
            step_id="metrics",
            data_schema=probatio.Schema(schema),
            errors=errors,
        )

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask how counters count and how often flowing values are sent."""
        entities = self._data[CONF_ENTITIES]
        kinds = {entity: METRICS[entry[CONF_METRIC]].kind for entity, entry in entities.items()}
        counters = {t: e for t, e in self._labels.items() if kinds[e] is Kind.COUNTER}
        flows = Kind.FLOW in kinds.values()
        if user_input is not None or not (counters or flows):
            user_input = user_input or {}
            for text, entity in counters.items():
                entities[entity][CONF_DAILY] = user_input[text] == "daily"
            for entity, kind in kinds.items():
                if kind is not Kind.COUNTER:
                    entities[entity].pop(CONF_DAILY, None)
            if flows:
                self._data[CONF_PERIOD] = int(user_input[CONF_PERIOD])
            return self._finish(self._data)
        schema: dict[Any, Any] = {}
        for text, entity in counters.items():
            daily = entities[entity].get(CONF_DAILY)
            if daily is None:
                daily = seems_daily(self.hass, entity)
            default = "daily" if daily else "running"
            schema[probatio.Required(text, default=default)] = _list(
                ["running", "daily"], "counter"
            )
        if flows:
            period = str(self._data.get(CONF_PERIOD, 60))
            schema[probatio.Required(CONF_PERIOD, default=period)] = SelectSelector(
                SelectSelectorConfig(options=PERIODS, translation_key="period")
            )
        return self.async_show_form(step_id="details", data_schema=probatio.Schema(schema))


class WorkoutFlow(_SourceFlow):
    """One machine."""

    def __init__(self) -> None:
        """Start empty."""
        self._data: dict[str, Any] = {}
        self._device: str | None = None
        self._known: dict[str, tuple[Preset, str]] = {}

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a source."""
        self._data = self._start()
        return await self.async_step_entities()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Offer the machines that a preset knows."""
        if user_input is None:
            self._known = machines(self.hass, await async_presets(self.hass))
            if not self._known:
                return await self.async_step_device()
            options = [
                SelectOptionDict(value=device, label=f"{name} ({preset.name})")
                for device, (preset, name) in self._known.items()
            ]
            options.append(SelectOptionDict(value=_OTHER, label=_OTHER))
            selector = SelectSelector(
                SelectSelectorConfig(
                    options=options, mode=SelectSelectorMode.LIST, translation_key="machine"
                )
            )
            schema = probatio.Schema({probatio.Required("machine"): selector})
            return self.async_show_form(step_id="user", data_schema=schema)
        if user_input["machine"] == _OTHER:
            return await self.async_step_device()
        self._device = user_input["machine"]
        preset, name = self._known[self._device]
        entities = er.async_entries_for_device(er.async_get(self.hass), self._device)
        self._data = {
            CONF_NAME: name.replace("/", " ")[:60],
            CONF_ACTIVITY: preset.activity,
            CONF_ROLES: roles_of(preset, entities),
            CONF_ACTIVE_STATES: preset.active,
            CONF_PAUSED_STATES: preset.paused,
            CONF_PER_WORKOUT: preset.counters_per_workout,
        }
        return await self.async_step_entities()

    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose any device, or none."""
        if user_input is None:
            schema = probatio.Schema({probatio.Optional("device"): DeviceSelector()})
            return self.async_show_form(step_id="device", data_schema=schema)
        self._device = user_input.get("device")
        if self._device:
            self._data = {CONF_ROLES: guess_roles(self.hass, self._device)}
        return await self.async_step_entities()

    async def async_step_entities(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose what tells what."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            roles = {str(role): user_input[role] for role in Role if user_input.get(role)}
            if problem := self._check_name(name):
                errors[CONF_NAME] = problem
            elif not user_input.get(CONF_ACTIVITY):
                errors[CONF_ACTIVITY] = "choose"
            elif not any(role in roles for role in TELLS_ACTIVITY):
                errors["base"] = "nothing_tells"
            else:
                if roles.get(Role.STATE) != self._data.get(CONF_ROLES, {}).get(Role.STATE):
                    self._data.pop(CONF_ACTIVE_STATES, None)
                    self._data.pop(CONF_PAUSED_STATES, None)
                self._data |= {
                    CONF_NAME: name,
                    CONF_ACTIVITY: user_input[CONF_ACTIVITY],
                    CONF_ROLES: roles,
                }
                return await self.async_step_states()
        schema: dict[Any, Any] = {
            probatio.Required(CONF_NAME): TextSelector(),
            _choice(CONF_ACTIVITY, (user_input or self._data).get(CONF_ACTIVITY)): SelectSelector(
                SelectSelectorConfig(options=ACTIVITIES, translation_key="activity")
            ),
        }
        before = self._data.get(CONF_ROLES, {})
        for role in Role:
            offered = entities_for_role(self.hass, role, self._device)
            if role in before:
                offered = sorted({*offered, before[role]})
            if offered:
                schema[probatio.Optional(str(role))] = EntitySelector(
                    EntitySelectorConfig(include_entities=offered)
                )
        suggested = user_input or {
            CONF_NAME: self._data.get(CONF_NAME),
            **before,
        }
        return self.async_show_form(
            step_id="entities",
            data_schema=self.add_suggested_values_to_schema(probatio.Schema(schema), suggested),
            errors=errors,
        )

    async def async_step_states(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask what the words of the state mean, unless it is only on and off."""
        state = self._data[CONF_ROLES].get(Role.STATE)
        if state is None or state.split(".")[0] in TWO_STATES:
            self._data |= {CONF_ACTIVE_STATES: [], CONF_PAUSED_STATES: []}
            return await self.async_step_people()
        errors: dict[str, str] = {}
        if user_input is not None:
            active = user_input.get(CONF_ACTIVE_STATES, [])
            paused = user_input.get(CONF_PAUSED_STATES, [])
            if not active:
                errors[CONF_ACTIVE_STATES] = "nothing_chosen"
            elif set(active) & set(paused):
                errors["base"] = "state_twice"
            else:
                self._data |= {CONF_ACTIVE_STATES: active, CONF_PAUSED_STATES: paused}
                return await self.async_step_people()
        selector = StateSelector(
            StateSelectorConfig(
                entity_id=state, multiple=True, hide_states=["unavailable", "unknown"]
            )
        )
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_ACTIVE_STATES): selector,
                probatio.Optional(CONF_PAUSED_STATES): selector,
            }
        )
        return self.async_show_form(
            step_id="states",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or self._data),
            errors=errors,
        )

    async def async_step_people(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask who uses the machine, and the limits."""
        steps = Role.STEPS in self._data[CONF_ROLES]
        errors = {}
        if user_input is not None and CONF_SHARED not in user_input:
            errors[CONF_SHARED] = "choose"
            self._data |= {CONF_SEND_STEPS: user_input.get(CONF_SEND_STEPS), **user_input["more"]}
        elif user_input is not None:
            return self._finish(
                {
                    **self._data,
                    CONF_SHARED: user_input[CONF_SHARED] == "yes",
                    CONF_SEND_STEPS: steps and user_input[CONF_SEND_STEPS],
                    **user_input["more"],
                }
            )
        data = self._data
        shared = None
        if CONF_SHARED in data:
            shared = "yes" if data[CONF_SHARED] else "no"
        # A wrong guess would mix up the data of two people.
        schema: dict[Any, Any] = {_choice(CONF_SHARED, shared): _list(["no", "yes"], "shared")}
        if steps:
            default = data.get(CONF_SEND_STEPS, True)
            schema[probatio.Required(CONF_SEND_STEPS, default=default)] = BooleanSelector()
        more = {
            probatio.Required(
                CONF_MIN_MINUTES, default=data.get(CONF_MIN_MINUTES, 2)
            ): _whole_number(0, 60, "min"),
            probatio.Required(
                CONF_BREAK_MINUTES, default=data.get(CONF_BREAK_MINUTES, 10)
            ): _whole_number(1, 120, "min"),
            probatio.Required(
                CONF_EXPIRE_HOURS, default=data.get(CONF_EXPIRE_HOURS, 48)
            ): _whole_number(1, 720, "h"),
            probatio.Required(
                CONF_PER_WORKOUT, default=data.get(CONF_PER_WORKOUT, True)
            ): BooleanSelector(),
        }
        schema[probatio.Required("more")] = section(probatio.Schema(more), {"collapsed": True})
        return self.async_show_form(
            step_id="people", data_schema=probatio.Schema(schema), errors=errors
        )


class HistoryFlow(OptionsFlow):
    """Sends older data. It changes no settings, but here everybody finds it."""

    def __init__(self) -> None:
        """Start empty."""
        self._preview: Preview | None = None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask since when."""
        entry = self.config_entry
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        runtime = entry.runtime_data
        if not runtime.sources:
            return self.async_abort(reason="no_sources")
        errors: dict[str, str] = {}
        if user_input is not None:
            day = datetime.fromisoformat(user_input["since"]).date()
            since = datetime.combine(day, time(), dt_util.get_default_time_zone())
            try:
                self._preview = await async_collect(
                    runtime,
                    since,
                    all_mine=user_input.get("all_mine", False),
                    again=user_input["again"],
                )
            except HomeAssistantError as err:
                errors["base"] = err.translation_key or "unknown"
            else:
                return await self.async_step_preview()
        since_default = (dt_util.now() - timedelta(days=9)).date().isoformat()
        schema: dict[Any, Any] = {probatio.Required("since", default=since_default): DateSelector()}
        if any(isinstance(s, WorkoutSource) and s.shared for s in runtime.sources.values()):
            schema[probatio.Required("all_mine", default=False)] = BooleanSelector()
        schema[probatio.Required("again", default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(probatio.Schema(schema), user_input),
            errors=errors,
        )

    async def async_step_preview(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show what would be sent, then send it."""
        preview = self._preview
        if preview is None:
            return await self.async_step_init()
        if preview.empty:
            return self.async_abort(
                reason="nothing_found",
                description_placeholders={
                    "already": str(preview.already_sent),
                    "shared": str(preview.shared),
                },
            )
        errors: dict[str, str] = {}
        if user_input is not None:
            if self.config_entry.state is not ConfigEntryState.LOADED:
                return self.async_abort(reason="not_loaded")
            try:
                queue(self.config_entry.runtime_data, preview)
            except HomeAssistantError as err:
                errors["base"] = err.translation_key or "unknown"
            else:
                return self.async_abort(
                    reason="history_queued",
                    description_placeholders={"count": str(preview.records)},
                )
        lines = [
            f"- {_clock(start)}, {round((end - start) / 60)} min, {source}"
            for source, start, end in preview.workouts[-20:]
        ]
        return self.async_show_form(
            step_id="preview",
            data_schema=probatio.Schema({}),
            errors=errors,
            description_placeholders={
                "values": str(preview.values),
                "days": str(preview.days),
                "workouts": str(len(preview.workouts)),
                "already": str(preview.already_sent),
                "shared": str(preview.shared),
                "list": "\n".join(lines),
            },
        )


def _clock(ts: float) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(ts)).strftime("%Y-%m-%d %H:%M")
