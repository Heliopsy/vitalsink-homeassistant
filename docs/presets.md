# Add a device

A known device is one small file in [`custom_components/vitalsink/presets/`](../custom_components/vitalsink/presets). No code is needed.

1. Read the source of the integration of the device. Look for the `translation_key` of its sensors, or the end of their `unique_id`.
2. Copy a file: `king_smith.json` for a machine, `withings.json` for values.
3. Fill it in:

| Field | Meaning |
|---|---|
| `id` | Name of the file |
| `name` | What people call the device |
| `integration` | Domain of its integration |
| `kind` | `workout` or `values` |
| `source`, `read_version` | Where you read the names, and in which version |

For a machine:

| Field | Meaning |
|---|---|
| `activity` | For example `walking`, or `null` if a person has to choose |
| `counters_per_workout` | `true` if its counters start at 0 for each workout |
| `roles` | Which sensor is the `state`, `speed`, `duration`, `distance`, `steps`, `calories` or `heart_rate` |
| `active`, `paused` | States that mean running and paused. Every other state means stopped |

For values, `metrics` maps each sensor to a metric of [`metrics.py`](../custom_components/vitalsink/metrics.py). `null` means that the sensor is never suggested, for example a weight that still settles.

4. Add a line to [Devices](devices.md) and run `just check`. The tests read every file.

In the pull request, say if you tried it with a real device. Do not post measured values.
