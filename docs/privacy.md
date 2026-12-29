# Privacy

## What is sent, and where

- Only the sensors that you choose, only to the address that you enter.
- Only over HTTPS. `http://` works for `localhost` alone. Redirects are not followed.
- vitalsink gets the name that you give a device, the measurements, and the times. It does not get entity ids or the name of your home.
- No telemetry.

## What is stored in Home Assistant

Everything is in the folder `.storage` of your Home Assistant, unencrypted like the data of other integrations, and so also in its backups:

- the address and the token that vitalsink gave at pairing
- records that wait to be sent, were refused, or wait for your answer
- daily totals, and the times of workouts, so that nothing is sent twice

Delete the connection and all of this is deleted. To make the token useless too, block the device in vitalsink.

## Logs and diagnostics

Health values, the token and the address are never written to the log. Diagnostics have counts, kinds of values and settings, but no address, token, names or measured values.

If a workout waits for your answer, Home Assistant shows its time and length on the device page and in a notification. Everyone who can log in to your Home Assistant can see that.
