# Design

## Context

The server side is fixed: `POST /v1/generic/pair` and `POST /v1/generic/upload`, format `vitalsink-generic-1`. One message has one source name, up to 500 readings and 100 workouts, and is refused as a whole if one item is wrong. Sending an id again replaces the record.

## Decisions

### One calculation for live and past data

`measurements.py`, `counters.py` and `sessions.py` are plain Python without Home Assistant. They take changes (`entity`, `time`, `value`) in order and return items. Live listeners and the history feature feed the same code, so both make the same ids. Everything that depends on the clock is passed in.

### Config subentries

One config entry is one pairing, so one person on one server. Each source is a subentry of type `values` or `workout`. Several people are several entries. Changing a subentry reloads the entry through an update listener.

### Ids

| Item | Id |
|---|---|
| Measurement | `<metric>@<start in UTC>` |
| Blood pressure pair | `blood_pressure@<start in UTC>`, two readings with one id |
| Counter | `<metric>@day-<local date>`, one per day, corrected through the day |
| Workout | `workout@<start in UTC>` |
| Steps of a workout | `steps@<id of the workout>` |

Times are cut to whole seconds, because the recorder stores them as floating point numbers.

### Measurements

- Same value again after "unavailable" is not a new measurement. Integrations restore the old value after a restart. The price: two equal weighings in a row count once, because Home Assistant does not report the second one either.
- Values that settle, such as a weight, are taken 10 seconds after the last change. This also joins the two halves of a blood pressure.
- Values that flow, such as a pulse, are thinned out to the first one per period, 1 minute by default. Periods are counted from midnight UTC, so a repeated run picks the same ones.

### Counters

One reading per local day. Increases are added up and a fall means a new start. This is right for lifetime counters, session counters and most daily totals. A second mode for daily totals takes the value itself for the first change of a day, and gives a value that is still at or above yesterday's before 03:00 to yesterday, because phones deliver late.

Sent day totals are remembered for 400 days. History never lowers one, because the recorder may have lost part of that day.

### Workouts

A small state machine: idle, running, break. A break is a pause, a stop or a lost connection.

- A break shorter than the limit (10 minutes, can be changed) belongs to the workout.
- After a lost connection the limit is 30 minutes. After that the workout is sent. If the machine is still running when it returns, a second workout starts, and only what was added since is counted.
- Some integrations report 0 for a moment after connecting. A fall that is made up for within a minute, in one jump, is therefore not a new start. A counter that climbs in steps did start again.
- Totals are increases since the last value known before the workout. A fall means that the machine started its counter again. Without a known value, a machine that counts per workout is trusted from 0.
- The workout ends when the machine was last running, not when the limit is over.
- State is stored on disk, so a restart is only another lost connection.

Steps have no place in the totals of a workout in the format. They are sent as a reading for the same period. vitalsink shows one source per day and never adds sources up, so a watch that counted the same steps does no harm.

### Shared machines

A finished workout goes into a list on disk instead of the queue. Two buttons, two actions, an event entity and a notification deal with it. When one person says "this was me", the same workout is dropped from the lists of the others. After the chosen time it is dropped. A small ledger of ids keeps dropped workouts from coming back through history.

### Delivery

Items wait in a `Store` file. An item with the same id replaces the waiting one in place. The sender takes the source of the oldest item and fills one message with items of that source.

| Answer | Reaction |
|---|---|
| 200 | Remove the items. `rejected`, `expired` and `unknown` are counted and shown |
| 401 | Stop and ask for a new code. The queue stays |
| 404 | Repair issue: the generic format is off. Try again later |
| 413 | Halve the message. A single item goes to the refused list |
| 422 | The position names the item. It goes to the refused list, the rest is sent |
| Anything else | Wait 30 seconds, then twice as long each time up to an hour, or as long as the server says |

Limit: 50,000 items. When full, the oldest are dropped and a repair issue says how many, and that history can send them again.

Redirects are not followed, so only the configured address is ever contacted.

### Units

Measurements keep their unit and vitalsink converts them. Counters are added up in one unit, so that changing the unit of an entity does no harm. kWh is not offered: in Home Assistant it is almost always electricity. Speeds, times and distances inside workouts have fixed units, so they are converted here with Home Assistant's converters.

### Choices that were rejected

- **A generic "send this template" action.** Moves the work back to automations.
- **One reading per hour for counters.** More detail, but corrections after late delivery get complicated and vitalsink shows days.
- **Repair issues to ask who it was.** They are for problems. A question every day would teach people to ignore them.
- **Conditional form fields.** They need Home Assistant 2026.11.

The frontend of Home Assistant fills a required choice with its first option, even without a default. Choices that nobody may guess (whose machine it is, the kind of workout, an unknown metric) are therefore optional in the form and checked afterwards.
