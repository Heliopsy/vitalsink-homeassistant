# Build the Home Assistant integration

## Why

vitalsink stores health data. Home Assistant already reads many devices that no phone app covers: walking pads, Bluetooth scales, blood pressure monitors. Until now each of them needed a hand-written automation with a REST command, and a workout could not be sent at all without a lot of template code.

## What changes

- A custom integration `vitalsink`, set up by clicking: address, pairing code, then what to send.
- Two kinds of sources: **values** (one metric per entity) and **workouts** (one machine, one workout at the end).
- Presets, as data files, for devices whose integration was read.
- A question "who was it" for machines that several people use.
- Sending older data from the recorder, with a preview.
- A queue on disk, so nothing is lost while the server is away.

## Out of scope

- Sleep. No Home Assistant integration was found that gives stages in a form that can be checked.
- Reading data back from vitalsink.
- Long-term statistics. Only states that the recorder still holds are used for older data.
- Changes to vitalsink itself.
