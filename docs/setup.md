# Setup

## Install

Use one of the buttons in the [README](../README.md#install), or:

- **Home Assistant 2026.11 or newer:** open **Settings > Marketplace**, choose **Add from link** and paste `https://github.com/Heliopsy/vitalsink-homeassistant`. Download it and restart.
- **Home Assistant 2026.10 with HACS:** add the same address under **Custom repositories** with the category **Integration**. Download it and restart.
- **By hand:** copy `custom_components/vitalsink` into the folder `custom_components` next to your `configuration.yaml`, and restart.

## Pair

1. In vitalsink, open **Devices > Connect something > Home Assistant** and create a code. It works once, for 20 minutes. In vitalsink 0.6.0 and older, choose **Your own script**.
2. In Home Assistant, open **Settings > Devices & services > Add integration** and search for **vitalsink**.
3. Enter a name, the address of vitalsink and the code. The address must start with `https://`. Only `localhost` may do without.

<img src="images/pair.webp" width="500" alt="Form Connect vitalsink with the fields Name, Address of vitalsink and Pairing code">

One connection belongs to one person. For a second person, add the integration again with a code from their account.

## Choose what to send

After pairing, the next form opens by itself. To add more later, open **Settings > Devices & services > vitalsink**.

### Add a machine for workouts

For a walking pad, treadmill, bike or rower.

1. **Which machine?** Known ones are listed. For another one, choose **Something else** and pick the device.
2. **Which sensor shows what?** Check the suggestions. Leave empty what the machine does not have.

   <img src="images/sensors.webp" width="500" alt="Form Which sensor shows what, with the state, speed and heart rate of a walking pad filled in">
3. **When is it running?** Only asked if the machine has a sensor for its state.
4. **Whose workouts are they?** Say yes if others use it too.

   <img src="images/people.webp" width="500" alt="Form Whose workouts are they, with the question if other people use this machine too">

**More settings** has the shortest workout (2 minutes), the longest break (10 minutes) and how long a question waits (48 hours).

### Add values

For weight, blood pressure, pulse, steps and other sensors.

1. Give the device a name and choose its sensors. If yours is missing, switch on **Mine is missing, show more**.

   <img src="images/values.webp" width="500" alt="Form What do you want to send, with the name Scale and the sensor Scale weight">
2. Check what they measure.
3. For counters such as steps, say if they start at 0 every day. vitalsink gets one total per day.

For a scale that several people use, choose a sensor that belongs to one person. The question "was this you?" exists only for workouts.

## Was this you?

If others use the machine too, a finished workout waits. Home Assistant shows a notification, and the device page of the machine has two buttons.

<img src="images/machine.webp" width="800" alt="Device page of a shared walking pad with the buttons This was me and Not me, and one workout without an answer">

Without an answer the workout is deleted after 48 hours and never sent. If two people have a connection each, "This was me" of one also answers for the other.

### The question on your phone

This automation is optional. Change the names to yours.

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

It was not tried with a phone yet.
