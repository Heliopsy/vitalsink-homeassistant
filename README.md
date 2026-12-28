<p align="center"><img src="custom_components/vitalsink/brand/icon.png" width="96" alt=""></p>

# vitalsink for Home Assistant

Sends the health data that you choose from Home Assistant to your own [vitalsink](https://github.com/Heliopsy/vitalsink) server. You set it up by clicking, without automations.

> **Early.** Tested with synthetic data against Home Assistant 2026.12 and vitalsink 0.2.1.

## Highlights

- **Workouts from machines.** A walking pad, treadmill, bike or rower becomes one workout with duration, distance, calories, steps and a speed curve. Pauses, lost Bluetooth and restarts of Home Assistant do not split it.
- **"Was this you?"** If others use the machine too, a workout waits until you say that it was yours.
- **Single values.** Weight, blood pressure, pulse, steps and more. It suggests what fits, and counters are never counted twice.
- **Older data.** Sends what Home Assistant still remembers. You see first what it would be, and doing it twice does no harm.
- **Nothing gets lost.** While vitalsink is away, everything waits on disk.
- **Private.** It only contacts the address that you enter. No telemetry, and no health values in the log or in diagnostics.

## Install

You need Home Assistant 2026.10 or newer, and vitalsink with `VITALSINK_ADAPTERS=generic`.

**Home Assistant 2026.11 and newer** has the Marketplace, which replaces HACS:

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Heliopsy&repository=vitalsink-homeassistant&category=integration)

Or open **Settings > Marketplace**, choose **Add from link** and paste `https://github.com/Heliopsy/vitalsink-homeassistant`.

**Home Assistant 2026.10** with [HACS](https://www.hacs.xyz): add the same address under **Custom repositories** with the category **Integration**, download it and restart.

**By hand:** copy `custom_components/vitalsink` into the folder `custom_components` next to your `configuration.yaml`, and restart.

## Set up

1. In vitalsink, open **Devices > Connect something > Home Assistant** and create a code. In vitalsink 0.6.0 and older, choose **Your own script** instead. It works once, for 20 minutes.
2. In Home Assistant, open **Settings > Devices & services > Add integration**, search for vitalsink, and enter the address and the code. The address must start with `https://`. Only `localhost` may do without.
3. Home Assistant then asks what to send. To add more later, open **Settings > Devices & services > vitalsink**:
   - **Add a machine for workouts.** A known machine is offered by name. Check the suggestions and answer whether others use it too.
   - **Add values.** Choose sensors, check what they measure, done.

One connection belongs to one person. For a second person or server, add the integration again with another code.

### Older data

On the page of vitalsink, click the gear next to the name of the connection. Choose a day, look at the preview and send it. Home Assistant keeps 10 days unless you changed that.

### If others use the machine too

After a workout, Home Assistant shows a notification, and the device page of the machine has the buttons **This was me** and **Not me**. Without an answer the workout is deleted after 48 hours and never sent. If two people have a connection each, "this was me" of one also answers for the other.

To get the question on your phone:

```yaml
triggers:
  - trigger: state
    entity_id: event.walking_pad_workout
    not_from: unavailable
conditions:
  - condition: state
    entity_id: event.walking_pad_workout
    attribute: event_type
    state: finished
actions:
  - action: notify.mobile_app_my_phone
    data:
      message: Was this walk yours?
      data:
        actions:
          - action: PAD_MINE
            title: This was me
          - action: PAD_NOT_MINE
            title: Not me
  - wait_for_trigger:
      - trigger: event
        event_type: mobile_app_notification_action
        event_data: {action: PAD_MINE}
    timeout: "12:00:00"
    continue_on_timeout: false
  - action: button.press
    target:
      entity_id: button.walking_pad_this_was_me
```

## Known devices

Other devices work too, you only choose more yourself.

| Device | Integration |
|---|---|
| KingSmith WalkingPad | [hass-walkingpad](https://github.com/mcdax/hass-walkingpad) |
| Treadmills, bikes and rowers with FTMS | [hassio-ftms](https://github.com/dudanov/hassio-ftms) |
| Withings | [withings](https://www.home-assistant.io/integrations/withings/) |
| eufy scales | [eufylife_ble](https://www.home-assistant.io/integrations/eufylife_ble/) |
| Xiaomi scales | [xiaomi_ble](https://www.home-assistant.io/integrations/xiaomi_ble/) |
| Omron blood pressure monitors | [hass-omron](https://github.com/eigger/hass-omron) |
| Medisana blood pressure monitors | [medisanabp_ble](https://github.com/bkbilly/medisanabp_ble) |
| Body measurements calculated from a scale | [bodymiscale](https://github.com/dckiller51/bodymiscale) |

They come from the source of these integrations, not from tests with the devices. A new one is a small file in [`presets/`](custom_components/vitalsink/presets).

## Good to know

- Each workout of a machine is sent after the break that still belongs to it, 10 minutes unless you change it.
- vitalsink shows one device per day for steps and never adds two together. If the walking pad is the first device that you connect, it may be the one that is shown.
- Two equal measurements directly after each other count as one, because Home Assistant does not tell them apart.
- The question "was this you?" is for workouts. For a scale that several people use, choose a sensor that belongs to one person.
- Sleep and long-term statistics are not sent.

## Problems

The device page shows what waits, what was refused and the last problem. If something needs you, it appears under **Settings > Repairs**. Diagnostics contain no address, token, names or measured values, so you can attach them to an [issue](https://github.com/Heliopsy/vitalsink-homeassistant/issues).

## Develop

`uv sync`, then `just check`. `just e2e` starts a real Home Assistant and vitalsink in Podman. The plan is in [`openspec/`](openspec).

## License

[MIT](LICENSE)
