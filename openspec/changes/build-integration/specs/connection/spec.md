# connection

## ADDED Requirements

### Requirement: Pair with a code
The integration SHALL exchange an address and a pairing code for a token and keep the token in the config entry.

#### Scenario: Right code
- **WHEN** a person enters an https address and a valid code
- **THEN** an entry is created and holds the token but not the code

#### Scenario: What comes next
- **WHEN** an entry was created
- **THEN** the form for a machine opens if a known one exists, else the form for values

#### Scenario: Something is wrong
- **WHEN** the server cannot be reached, its certificate is not trusted, the code is refused, or the generic format is off
- **THEN** the form stays open and names that problem

### Requirement: Encrypted connection only
The integration SHALL accept plain http only for the same machine (`localhost`, `127.0.0.0/8`, `::1`).

#### Scenario: Plain http in the network
- **WHEN** a person enters `http://` with any other host
- **THEN** the address is refused before anything is sent

### Requirement: Only the configured address
The integration SHALL contact no other host and SHALL NOT follow redirects.

#### Scenario: Redirect
- **WHEN** the server answers with a redirect
- **THEN** it is treated as an error and the other address is not contacted

### Requirement: Ask again when the token is refused
The integration SHALL stop sending and ask for a new code when the token is refused, and SHALL keep the waiting items.

#### Scenario: Device revoked
- **WHEN** an upload is answered with 401
- **THEN** a reauthentication starts, and after a new code the waiting items are sent

### Requirement: Private diagnostics and logs
Diagnostics SHALL NOT contain the token, the address, entity ids, names or measured values. Logs SHALL NOT contain measured values or the token.

#### Scenario: Download diagnostics
- **WHEN** diagnostics are downloaded with items waiting
- **THEN** they contain only counts, kinds, metric names and settings
