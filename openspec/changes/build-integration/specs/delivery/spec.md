# delivery

## ADDED Requirements

### Requirement: Nothing is lost while the server is away
Items SHALL wait on disk in order, up to a limit, and be sent again with growing pauses.

#### Scenario: Server away, then a restart
- **WHEN** the server is unreachable and Home Assistant restarts
- **THEN** all waiting items are sent once the server is back

#### Scenario: Queue full
- **WHEN** the limit is reached
- **THEN** the oldest items are dropped and a repair issue says so

### Requirement: Within the limits of the server
A message SHALL hold one source, at most 500 readings and 100 workouts, and stay below `max_bytes`.

#### Scenario: Large queue
- **WHEN** 1,200 readings wait
- **THEN** they are sent in three messages, oldest first

### Requirement: Refused items are shown
An item that the server refuses SHALL be kept aside and shown, and SHALL NOT stop the others.

#### Scenario: One bad item
- **WHEN** the server answers 422 and names an item
- **THEN** the others are sent, and a repair issue offers to try again or to discard it

### Requirement: Show how it is going
Sensors SHALL show when data was last sent, how many items wait, how many were refused, and the last problem.

#### Scenario: Server away
- **WHEN** an upload fails
- **THEN** the last problem says "unreachable" and the number of waiting items is above 0
