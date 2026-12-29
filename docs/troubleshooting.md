# Troubleshooting

Start at the device page of your connection: **Settings > Devices & services > vitalsink**, then the device with the name of the connection. It shows what waits, what was refused, when it last sent something and the last problem. If something needs you, it is also under **Settings > Repairs**.

## Pairing

| Message | What to do |
|---|---|
| No answer from this address | Home Assistant itself must reach vitalsink. A VPN on your phone or computer does not help it |
| Home Assistant does not trust the certificate | vitalsink needs a certificate that Home Assistant trusts. See the docs of vitalsink about the network |
| The code is wrong, was already used or is too old | Create a new one. It works once, for 20 minutes |
| This address is not encrypted | Use the address with `https://` |
| The way for scripts is turned off there | The person who runs vitalsink sets `VITALSINK_ADAPTERS=generic` and restarts it |

## My machine is not recognised

1. Is it in Home Assistant, with sensors that change while it runs? If not, add its own integration first.
2. Choose **Something else** and pick the device. If the sensors stay empty, fill them in yourself.
3. Please [tell us](https://github.com/Heliopsy/vitalsink-homeassistant/issues/new?template=device.yml), so that others do not have to.

## A workout is missing

- It arrives about 10 minutes after you stop, or up to 30 minutes after a lost connection.
- Was it shorter than 2 minutes?
- Does it wait for your answer? See the device page of the machine.
- Check that the workout sensor on that page says **Running** while the machine runs. If not, look at **When is it running?** in the settings of the machine.
- Still missing? [Send older data](older-data.md) and look at the preview.

## A walk is split in two

Raise **Break that still belongs to the workout** under **More settings**.

## vitalsink wants a new code

This happens if the device was blocked or deleted in vitalsink. Home Assistant asks for a new code. Create it for the same person. What waits is sent afterwards.

## vitalsink was away

Up to 50,000 records wait on disk and are sent when it is back. If there were more, the oldest are gone, and **Settings > Repairs** says how many. [Older data](older-data.md) can send them again.

## Report a problem

On the page of the integration, open the menu of the connection and download the diagnostics. They have [no health values](privacy.md#logs-and-diagnostics). Attach them to an [issue](https://github.com/Heliopsy/vitalsink-homeassistant/issues/new/choose). Issues are public, so check screenshots first.
