"""Uses Home Assistant like a person, then looks into the export of vitalsink. See run.sh."""

import asyncio
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp

POD = os.environ["POD"]
WORK = Path(os.environ["E2E_DIR"])
HOME = "http://127.0.0.1:18123"
CLIENT = f"{HOME}/"
MORE = {"min_minutes": 0, "break_minutes": 1, "expire_hours": 48, "per_workout": True}
UNANSWERED = "sensor.shared_pad_workouts_without_an_answer"


def podman(*args: str) -> str:
    done = subprocess.run(["podman", *args], check=True, capture_output=True, text=True)
    return done.stdout


def vitalsink(*args: str) -> str:
    url = (WORK / "admin_url").read_text().strip()
    options = ["--rm", "--pod", POD, "--log-driver", "none", "-e", f"VITALSINK_ADMIN_URL={url}"]
    return podman("run", *options, os.environ["VITALSINK_IMAGE"], *args)


def export() -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {"reading": [], "session": [], "source": []}
    for line in vitalsink("tenant", "export", "anna").splitlines():
        row = json.loads(line)
        found.setdefault(row["kind"], []).append(row["data"])
    return found


def comparable(found: dict[str, list[dict]]) -> list[str]:
    """Return what must stay the same when it is sent again.

    The curve may differ: live it has a hole while Home Assistant restarts, but the recorder
    does not know about that.
    """
    rows = [r | {"details": None} for r in found["reading"]]
    rows += [r | {"details": r["details"]["totals"]} for r in found["session"]]
    skip = ("id", "record_version")
    return sorted(json.dumps({k: v for k, v in r.items() if k not in skip}) for r in rows)


def step(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {text}", flush=True)


async def until(what: str, check, seconds: float = 90):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if found := await check():
                return found
        except (aiohttp.ClientError, AssertionError):  # fmt: skip
            pass
        await asyncio.sleep(1)
    raise TimeoutError(what)


class Home:
    """The API that the frontend uses."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session = session
        self.headers: dict[str, str] = {}

    async def call(self, method: str, path: str, **body):
        data = {"json": body} if method == "POST" else {}
        async with self.session.request(
            method, f"{HOME}{path}", headers=self.headers, **data
        ) as answer:
            text = await answer.text()
            assert answer.status < 400, f"{path}: {answer.status} {text}"
            return json.loads(text)

    async def onboard(self) -> None:
        await until("Home Assistant", lambda: self.call("GET", "/api/onboarding"), 180)
        person = {"name": "Test", "username": "test", "password": "test", "language": "en"}
        user = await self.call("POST", "/api/onboarding/users", client_id=CLIENT, **person)
        form = {"grant_type": "authorization_code", "code": user["auth_code"], "client_id": CLIENT}
        async with self.session.post(f"{HOME}/auth/token", data=form) as answer:
            token = await answer.json()
        self.headers = {"Authorization": f"Bearer {token['access_token']}"}
        for part in ("core_config", "analytics"):
            await self.call("POST", f"/api/onboarding/{part}")
        where = {"client_id": CLIENT, "redirect_uri": CLIENT}
        await self.call("POST", "/api/onboarding/integration", **where)

    async def do(self, action: str, **data):
        return await self.call("POST", f"/api/services/{action.replace('.', '/')}", **data)

    async def state(self, entity: str) -> str:
        return (await self.call("GET", f"/api/states/{entity}"))["state"]

    async def shows(self, entity: str, state: str, seconds: float = 90) -> None:
        async def check():
            return await self.state(entity) == state

        await until(f"{entity} to be {state}", check, seconds)

    async def start(self, kind: str, handler) -> dict:
        return await self.call("POST", f"/api/config/config_entries/{kind}", handler=handler)

    async def answer(self, kind: str, flow: dict, **data) -> dict:
        return await self.call(
            "POST", f"/api/config/config_entries/{kind}/{flow['flow_id']}", **data
        )

    async def pad(self, state: str) -> None:
        speed = 3.6 if state == "active" else 0
        await self.do("input_number.set_value", entity_id="input_number.speed", value=speed)
        await self.do("input_select.select_option", entity_id="input_select.state", option=state)

    async def reachable(self, yes: bool) -> None:
        action = "input_boolean.turn_on" if yes else "input_boolean.turn_off"
        await self.do(action, entity_id="input_boolean.reachable")

    async def seconds(self, value: float) -> None:
        await self.do("input_number.set_value", entity_id="input_number.seconds", value=value)

    async def weigh(self, value: float) -> None:
        await self.do("input_number.set_value", entity_id="input_number.scale", value=value)

    async def begin(self) -> float:
        await self.seconds(0)
        await self.pad("active")
        return time.monotonic()

    async def walk(self, started: float, seconds: float) -> int:
        """Let the counters run for some seconds, and return them."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = round(time.monotonic() - started)
            await self.seconds(value)
            await asyncio.sleep(2)
        return value

    async def empty(self) -> None:
        await self.shows("sensor.anna_waiting", "0")


def suggested(form: dict) -> dict:
    """Return what the form already has, as for somebody who only presses the button."""
    found = {}
    for field in form["data_schema"]:
        value = field.get("description", {}).get("suggested_value", field.get("default"))
        if value is not None:
            found[field["name"]] = value
    return found


async def add_pad(home: Home, entry: str, name: str, shared: str) -> None:
    kind = "subentries/flow"
    form = await home.start(kind, [entry, "workout"])
    options = form["data_schema"][0]["selector"]["select"]["options"]
    assert options[0]["label"] == "WalkingPad (KingSmith WalkingPad)", options
    form = await home.answer(kind, form, machine=options[0]["value"])
    data = suggested(form)
    roles = {"state", "speed", "duration", "distance", "steps", "calories", "heart_rate"}
    assert roles < set(data), data
    assert data["speed"] == "sensor.walkingpad_current_speed"
    form = await home.answer(kind, form, **{**data, "name": name})
    assert form["step_id"] == "states", form
    form = await home.answer(kind, form, **suggested(form))
    assert form["step_id"] == "people", form
    assert "shared" not in suggested(form)
    done = await home.answer(kind, form, shared=shared, send_steps=True, more=MORE)
    assert done["type"] == "create_entry", done


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        await drive(Home(session))


async def drive(home: Home) -> None:
    await home.onboard()

    async def running():
        return (await home.call("GET", "/api/config"))["state"] == "RUNNING"

    await until("the start", running)
    step(f"Home Assistant {(await home.call('GET', '/api/config'))['version']}")
    await home.pad("stopped")
    await home.weigh(70)
    await home.reachable(True)
    pad = await home.start("flow", "king_smith")
    assert pad["type"] == "create_entry", pad
    await home.shows("sensor.walkingpad_state", "stopped")

    step("older data: a weight and a walk with lost connections, before the integration is there")
    await asyncio.sleep(2)
    await home.weigh(71.2)
    started = await home.begin()
    await home.walk(started, 10)
    for _ in range(3):
        await home.reachable(False)
        await asyncio.sleep(3)
        await home.reachable(True)
        old_distance = await home.walk(started, 6)
    await home.pad("stopped")

    step("pairing: refused address, no answer, wrong code, right code")
    form = await home.start("flow", "vitalsink")

    async def pair(url: str, code: str) -> dict:
        return await home.answer("flow", form, name="Anna", url=url, code=code)

    assert (await pair("http://vitalsink.example", "x"))["errors"] == {"url": "not_encrypted"}
    assert (await pair("http://localhost:18081", "x"))["errors"] == {"base": "unreachable"}
    assert (await pair("http://localhost:8080", "x"))["errors"] == {"code": "wrong_code"}
    text = vitalsink("pair", "anna", "generic", "Home Assistant")
    [code] = {w.strip(".,") for w in text.split() if w.count("-") == 2 and w.upper() == w}
    entry = (await pair("http://localhost:8080", code))["result"]["entry_id"]

    step("adding the pad")
    await add_pad(home, entry, "Pad", "no")
    await home.shows("sensor.pad_workout", "idle")

    step("a walk with a pause, a lost connection and a restart of Home Assistant")
    await asyncio.sleep(65)  # the walk before must be over
    started = await home.begin()
    await home.walk(started, 14)
    await home.shows("sensor.pad_workout", "running")
    await home.pad("paused")
    await home.shows("sensor.pad_workout", "break")
    await asyncio.sleep(8)
    started += 8
    await home.pad("active")
    await home.walk(started, 10)
    await home.reachable(False)
    await asyncio.sleep(8)
    await home.reachable(True)
    await home.walk(started, 10)
    podman("restart", "-t", "60", f"{POD}-homeassistant")
    await home.shows("sensor.pad_workout", "running", 180)
    distance = await home.walk(started, 14)

    step("vitalsink is away when the walk ends, and Home Assistant starts again meanwhile")
    podman("stop", f"{POD}-vitalsink")
    await home.pad("stopped")
    await home.shows("sensor.anna_last_problem", "unreachable", 200)
    assert await home.state("sensor.anna_waiting") == "2"
    podman("restart", "-t", "60", f"{POD}-homeassistant")
    await home.shows("sensor.anna_waiting", "2", 180)
    podman("start", f"{POD}-vitalsink")
    await asyncio.sleep(3)
    await home.do("button.press", entity_id="button.anna_send_now")
    await home.empty()
    found = export()
    [workout] = found["session"]
    print(json.dumps({k: v for k, v in workout.items() if k != "details"}))
    totals = workout["details"]["totals"]
    assert (workout["activity"], totals["distance_m"]) == ("walking", distance), totals
    assert [r["value"] for r in found["reading"] if r["metric"] == "steps"] == [distance * 2]

    step("adding the scale, and a weight")
    kind = "subentries/flow"
    form = await home.start(kind, [entry, "values"])
    form = await home.answer(kind, form, name="Scale", entities=["sensor.scale_weight"])
    done = await home.answer(kind, form, **suggested(form))
    assert done["type"] == "create_entry", done
    await asyncio.sleep(3)
    await home.weigh(71.6)

    async def weighed():
        return [r["value"] for r in export()["reading"] if r["metric"] == "weight"] == [71.6]

    await until("the weight", weighed)

    step("older data: preview, send, send again")
    today = datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()
    form = await home.start("options/flow", entry)
    form = await home.answer("options/flow", form, since=today, again=False)
    assert form["step_id"] == "preview", form
    shown = form["description_placeholders"]
    assert (shown["workouts"], shown["already"]) == ("1", "1"), shown
    assert len(export()["session"]) == 1
    assert (await home.answer("options/flow", form))["reason"] == "history_queued"
    await home.empty()
    first = export()
    assert [r["value"] for r in first["reading"] if r["metric"] == "weight"] == [71.2, 71.6]
    old = min(first["session"], key=lambda s: s["start_at"])
    assert old["details"]["totals"]["distance_m"] == old_distance
    path = "/api/services/vitalsink/send_history?return_response"
    more = {"config_entry_id": entry, "since": today, "preview": False, "again": True}
    result = (await home.call("POST", path, **more))["service_response"]
    assert len(result["workouts"]) == 2, result
    await home.empty()
    assert comparable(export()) == comparable(first)

    step("a pad that others use too: one walk of somebody else, one of mine")
    await add_pad(home, entry, "Shared pad", "yes")
    await home.shows(UNANSWERED, "0")
    before = len(export()["session"])
    for button in ("not_me", "this_was_me"):
        started = await home.begin()
        await home.walk(started, 20)
        await home.pad("stopped")
        await home.shows(UNANSWERED, "1", 120)
        shared = await sessions_of("Shared pad")
        assert shared == [], shared
        await home.do("button.press", entity_id=f"button.shared_pad_{button}")
        await home.shows(UNANSWERED, "0")
    await home.empty()
    assert len(await sessions_of("Shared pad")) == 1
    assert len(export()["session"]) == before + 3  # "Pad" sends both without a question

    step("privacy and the log")
    storage = json.loads((WORK / "ha/.storage/core.config_entries").read_text())
    [stored] = [e for e in storage["data"]["entries"] if e["domain"] == "vitalsink"]
    diagnostics = await home.call("GET", f"/api/diagnostics/config_entry/{entry}")
    text = json.dumps(diagnostics["data"])
    done = subprocess.run(
        ["podman", "logs", f"{POD}-homeassistant"], check=True, capture_output=True, text=True
    )
    log = done.stdout + done.stderr
    for secret in (stored["data"]["token"], "71.6", "71.2", "localhost:8080"):
        assert secret not in text, secret
        assert secret not in log, secret
    print(text)
    lines = {line for line in log.splitlines() if any(w in line for w in ("WARNING", "ERROR"))}
    print("\n".join(sorted(lines)) or "no warnings")
    step("all good")


async def sessions_of(name: str) -> list[dict]:
    found = export()
    ids = [s["id"] for s in found["source"] if s["device"] == name]
    return [s for s in found["session"] if s["source_id"] in ids]


asyncio.run(main())
