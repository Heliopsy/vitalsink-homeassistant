# vitalsink for Home Assistant

<table>
  <tr>
    <th>CI</th>
    <th>Release</th>
    <th>Security</th>
    <th>Community</th>
  </tr>
  <tr>
    <td>
      <a href="https://github.com/Heliopsy/vitalsink-homeassistant/actions/workflows/ci.yml"><img src="https://github.com/Heliopsy/vitalsink-homeassistant/actions/workflows/ci.yml/badge.svg" alt="CI"></a><br>
      <a href="https://github.com/Heliopsy/vitalsink-homeassistant/actions/workflows/codeql.yml"><img src="https://github.com/Heliopsy/vitalsink-homeassistant/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
    </td>
    <td>
      <a href="https://github.com/Heliopsy/vitalsink-homeassistant/releases/latest"><img src="https://img.shields.io/github/v/release/Heliopsy/vitalsink-homeassistant" alt="Latest release"></a><br>
      <a href="#install"><img src="https://img.shields.io/badge/Home%20Assistant-2026.10%2B-18bcf2" alt="Home Assistant 2026.10 or newer"></a><br>
      <a href="#install"><img src="https://img.shields.io/badge/HACS-custom-41bdf5" alt="HACS: custom repository"></a>
    </td>
    <td>
      <a href="https://scorecard.dev/viewer/?uri=github.com/Heliopsy/vitalsink-homeassistant"><img src="https://api.scorecard.dev/projects/github.com/Heliopsy/vitalsink-homeassistant/badge" alt="OpenSSF Scorecard"></a><br>
      <a href="SECURITY.md"><img src="https://img.shields.io/badge/security-policy-blue" alt="Security policy"></a><br>
      <a href="docs/privacy.md"><img src="https://img.shields.io/badge/telemetry-none-brightgreen" alt="No telemetry"></a>
    </td>
    <td>
      <a href="CONTRIBUTORS.md"><img src="https://img.shields.io/github/contributors/Heliopsy/vitalsink-homeassistant" alt="Contributors"></a><br>
      <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/pull%20requests-welcome-brightgreen" alt="Pull requests welcome"></a><br>
      <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
    </td>
  </tr>
</table>

Your walking pad, scale and other sensors in Home Assistant, next to your watch in [vitalsink](https://github.com/Heliopsy/vitalsink), the health data server that you run yourself.

![Walking pads, scales and other sensors go through Home Assistant. This integration takes what you choose, finds each workout, asks if it was you, and waits on disk while the server is away. Then it sends over HTTPS to your vitalsink server.](docs/images/overview.svg)

## Highlights

- **Walks become workouts.** A walking pad, treadmill, bike or rower gives one workout with time, distance, calories, steps and a speed curve. A pause or lost Bluetooth does not split it. [How](docs/workouts.md)
- **Any sensor.** Weight, blood pressure, pulse, steps and more. It suggests what fits.
- **Others use the machine too?** Then each workout waits until you say "This was me".
- **Older data.** Sends what Home Assistant still remembers, and shows you first what that is. [More](docs/older-data.md)
- **Nothing gets lost.** While your server is away, up to 50,000 records wait on disk.
- **No YAML.** You set it up by clicking, in English or Bulgarian.
- **Private.** It contacts only the address that you enter. No telemetry, no health values in the log. [Privacy](docs/privacy.md)

| Choose what to send | See older data before you send it |
|---|---|
| <img src="docs/images/people.webp" width="400" alt="Form: Do other people use this machine too? No, only me, or: Yes, ask who it was"> | <img src="docs/images/preview.webp" width="400" alt="Preview: 4 measurements and 4 workouts of a walking pad, with day, time and minutes"> |

> **What has been tested.** One person has paired a real KingSmith WalkingPad, and its older walks arrived in vitalsink. Everything else was tested with invented data, against Home Assistant 2026.12 and vitalsink 0.6.0.

## Install

You need Home Assistant 2026.10 or newer, and a [vitalsink](https://github.com/Heliopsy/vitalsink) server with `VITALSINK_ADAPTERS=generic`.

| Your Home Assistant | Open it there |
|---|---|
| 2026.11 or newer | [![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Heliopsy&repository=vitalsink-homeassistant&category=integration) |
| 2026.10 with [HACS](https://www.hacs.xyz) | [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Heliopsy&repository=vitalsink-homeassistant&category=integration) |

Download it there and restart Home Assistant. Without the buttons, see [Setup](docs/setup.md#install).

## Set up

1. In vitalsink, open **Devices > Connect something > Home Assistant** and create a code. In vitalsink 0.6.0 and older, choose **Your own script** instead.
2. In Home Assistant, add the integration and enter the address and the code.

   [![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vitalsink)
3. The next form asks what to send. If it knows your walking pad, the sensors are already filled in.
4. Optional: click the gear next to the connection to send older data.

With pictures: [Setup](docs/setup.md)

## Supported machines

| Known, with sensors filled in | Any other device |
|---|---|
| KingSmith WalkingPad, fitness machines with FTMS | Should work if Home Assistant has a sensor for its state, speed, time, distance or steps. You choose the sensors yourself |
| Withings, eufy, Xiaomi, Omron, Medisana, Body Miscale | Should work if the sensor has a unit that vitalsink accepts |

Which integrations, and what was tried: [Devices](docs/devices.md)

## Something is wrong

Look at the device page of vitalsink in Home Assistant, and under **Settings > Repairs**. Then see [Troubleshooting](docs/troubleshooting.md). Your machine is not recognised? [Tell us](https://github.com/Heliopsy/vitalsink-homeassistant/issues/new?template=device.yml).

## Docs

| | |
|---|---|
| [Setup](docs/setup.md) | Install, pair, choose, question on your phone |
| [Devices](docs/devices.md) | What is known and what was tried |
| [How a workout is found](docs/workouts.md) | Pauses, lost connections, steps |
| [Older data](docs/older-data.md) | Send what Home Assistant remembers |
| [Privacy](docs/privacy.md) | What is sent and what is stored |
| [Troubleshooting](docs/troubleshooting.md) | Messages and what to do |
| [Add a device](docs/presets.md) | One small file, no code |
| [Contributing](CONTRIBUTING.md) | Checks and tests |
| [Contributors](CONTRIBUTORS.md) | Who helped, and how to get on the list |
| [Code of Conduct](CODE_OF_CONDUCT.md) | How we treat each other |
| [Changelog](CHANGELOG.md) | What each version changed |
| [Roadmap](ROADMAP.md) | What may come next |
| [Security](SECURITY.md) | Report a problem in private |

## License

[MIT](LICENSE)
