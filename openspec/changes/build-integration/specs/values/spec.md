# values

## ADDED Requirements

### Requirement: Suggest what fits
The form SHALL offer only entities whose unit fits a metric, suggest the metric, and offer only metrics that accept the unit.

#### Scenario: Scale and room thermometer
- **WHEN** a home has a scale in kg, a room thermometer at 21 °C and an electricity meter in kWh
- **THEN** only the scale is offered, with weight suggested

#### Scenario: Not in the list
- **WHEN** a person asks for everything with a fitting unit
- **THEN** all entities with an accepted unit are offered

#### Scenario: Sensors of a machine
- **WHEN** a sensor belongs to a known machine or to a workout source
- **THEN** it is not offered as a single value, unless a person asks for everything

### Requirement: Single measurements
Each new measurement SHALL be sent once with the time it changed.

#### Scenario: Restart
- **WHEN** an entity becomes unavailable and returns with the same value
- **THEN** nothing is sent

#### Scenario: Weight settles
- **WHEN** a weight changes several times within 10 seconds
- **THEN** only the last value is sent

#### Scenario: Blood pressure
- **WHEN** systolic and diastolic change together, or only one of them changes
- **THEN** both are sent as one record

#### Scenario: Pulse every second
- **WHEN** a flowing value changes more often than the chosen period
- **THEN** the first value of each period is sent

### Requirement: Counters are never counted twice
A counter SHALL become one total per local day, whatever the counter does.

#### Scenario: Reset
- **WHEN** a counter falls from 900 to 0 and rises to 200
- **THEN** 200 are added to the day

#### Scenario: Midnight and daylight saving time
- **WHEN** a day has 23, 24 or 25 hours
- **THEN** its total starts at local midnight and has its own id

#### Scenario: Late delivery of a daily total
- **WHEN** a daily total still rises shortly after midnight without having fallen
- **THEN** the rise belongs to yesterday
