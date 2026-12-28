# workouts

## ADDED Requirements

### Requirement: One workout per use
The integration SHALL send one workout with totals and a curve when a machine was used.

#### Scenario: Pause
- **WHEN** the machine pauses for less than the limit and goes on
- **THEN** one workout is sent, also if the counters started again

#### Scenario: Bluetooth drop
- **WHEN** the entities become unavailable and return with higher counters
- **THEN** one workout is sent with everything that was counted

#### Scenario: Restart of Home Assistant
- **WHEN** Home Assistant restarts during a workout
- **THEN** one workout is sent with the start from before the restart

#### Scenario: Old totals on the display
- **WHEN** a workout starts while the counters still show the last one
- **THEN** the old totals are not counted

#### Scenario: Accidental start
- **WHEN** the machine ran for less than the minimum
- **THEN** nothing is sent

### Requirement: Presets are data
Known devices SHALL be described in JSON files. A new one SHALL need no code.

#### Scenario: Walking pad
- **WHEN** a device of the integration `king_smith` exists
- **THEN** the form offers it by name with all its entities filled in

### Requirement: Ask who it was
For a shared machine a workout SHALL be sent only after a person confirmed it.

#### Scenario: Mine
- **WHEN** a person presses "This was me"
- **THEN** the workout is queued, and removed from the lists of other people

#### Scenario: Not mine or no answer
- **WHEN** a person presses "Not me", or the chosen time passes
- **THEN** the workout is dropped and never sent, also not through history

#### Scenario: Setup
- **WHEN** a workout source is added
- **THEN** the form asks if other people use the machine and has no answer filled in
