# Older data

Home Assistant remembers 10 days unless you changed that. You can send this to vitalsink.

1. First [add what you want to send](setup.md#choose-what-to-send).
2. Open **Settings > Devices & services > vitalsink** and click the gear next to the name of the connection.
3. Choose the first day.

   <img src="images/older.webp" width="500" alt="Form Send older data, with a day and the switch All workouts in this time were mine">
4. Look at the preview. Nothing was sent yet.

   <img src="images/preview.webp" width="500" alt="Preview with 4 measurements and 4 workouts, each with day, time, minutes and machine">
5. Submit to send it, or close the window to stop.

## Good to know

- Doing it twice does no harm. Records keep their id, and workouts that were already sent are left out.
- Workouts of a machine that others use too are left out, unless you switch on **All workouts in this time were mine**. Workouts that you answered with "Not me" stay out.
- Older data only fills gaps in daily totals. It never lowers one.
- Two equal measurements directly after each other count as one, because Home Assistant does not tell them apart.
- Long-term statistics are not used.

There is also the action `vitalsink.send_history` for scripts, with the option to only show what would be sent.
