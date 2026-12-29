# Devices

A device must already be in Home Assistant, through its own integration. The devices below are known, so their sensors are filled in for you. Other devices should work too, you only choose more yourself.

## Machines

| Device | Integration | Read from version | Tried with a real one |
|---|---|---|---|
| KingSmith WalkingPad | [hass-walkingpad](https://github.com/mcdax/hass-walkingpad) | 1.2.4 | Pairing and the preview of older walks, by one person |
| Treadmills, bikes and rowers with FTMS | [hassio-ftms](https://github.com/dudanov/hassio-ftms) | 0.24.6 | No |

## Values

| Device | Integration | Read from version | Tried with a real one |
|---|---|---|---|
| Withings | [withings](https://www.home-assistant.io/integrations/withings/) | 2026.10.4 | No |
| eufy scales | [eufylife_ble](https://www.home-assistant.io/integrations/eufylife_ble/) | 2026.10.4 | No |
| Xiaomi scales | [xiaomi_ble](https://www.home-assistant.io/integrations/xiaomi_ble/) | 2026.10.4 | No |
| Omron | [hass-omron](https://github.com/eigger/hass-omron) | 4.10.6 | No |
| Medisana blood pressure monitors | [medisanabp_ble](https://github.com/bkbilly/medisanabp_ble) | 1.3.0 | No |
| Body measurements calculated from a scale | [bodymiscale](https://github.com/dckiller51/bodymiscale) | 2026.12.2 | No |

"Read from version" is the version of that integration whose source the names of the sensors come from.

Does yours work, or not? Please [tell us](https://github.com/Heliopsy/vitalsink-homeassistant/issues/new?template=device.yml). To add it yourself, see [Add a device](presets.md).
