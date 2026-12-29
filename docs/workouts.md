# How a workout is found

![The speed of a walking pad over time. A pause of 4 minutes and 12 minutes without Bluetooth stay inside one workout. After 10 minutes of standing still it is sent.](images/workout.svg)

- **Start:** the machine runs. Its state tells that, or its speed, or counters that go up.
- **Pause or stop:** up to 10 minutes still belong to the workout. You can change this.
- **Lost connection or restart of Home Assistant:** up to 30 minutes. After that the workout is sent. If the machine is still running when it returns, a second workout starts, and nothing is counted twice.
- **End:** when the machine last ran, not when the break was over. That is why a workout arrives about 10 minutes after you stop.
- **Too short:** workouts under 2 minutes are ignored. You can change this.

## What a workout has

Start, end, distance, calories, a curve of speed and pulse, and the average and highest pulse, as far as the machine has sensors for them.

Totals are what the counters gained during the workout. If your machine shows its total since it was bought, switch off **Counters start at 0 for each workout** under **More settings**.

## Steps

Steps are sent for the same time as the workout. vitalsink shows the steps of one device per day and never adds two together, so your watch and the walking pad do not count twice. If the walking pad is the first device that you connect, it may be the one that is shown.
