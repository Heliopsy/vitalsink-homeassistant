# history

## ADDED Requirements

### Requirement: Send older data
A person SHALL be able to send what the recorder still holds since a date, by clicking and through an action.

#### Scenario: Preview
- **WHEN** a person chooses a date
- **THEN** the number of values, days and workouts is shown before anything is queued

#### Scenario: Repeat
- **WHEN** the same period is sent twice, or was already sent live
- **THEN** ids are the same, no workout appears twice and no day total becomes smaller

#### Scenario: Shared machine
- **WHEN** older workouts of a shared machine are found
- **THEN** they are left out unless the person says that all of them were theirs, and dropped ones always stay out
