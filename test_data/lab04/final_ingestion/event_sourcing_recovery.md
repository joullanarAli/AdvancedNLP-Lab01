# Event Sourcing and Durable State Recovery

## Overview
Event sourcing records state changes as immutable events.
The event history provides a durable representation of system state.

## Event Storage
Events are appended to a persistent event log.
Each event has a stable identifier and sequence number.
Previously recorded events are not modified.

## State Reconstruction
Applications reconstruct state by replaying recorded events.
Snapshots reduce the cost of replaying long event histories.
Recovery continues from the latest consistent checkpoint.

## Idempotency
Repeated operations must not produce duplicate state changes.
Stable operation identifiers support duplicate detection.
Consumers record completed operations before acknowledging success.

## Failure Recovery
A worker may fail after completing only part of an operation.
Durable checkpoints allow another worker to resume processing.
Resource usage must remain associated with the original task.

## Consistency
Atomic writes prevent partially persisted state.
Concurrency control protects shared resources.
Recovery procedures verify the integrity of persisted records.

## Applications
Event sourcing supports financial transaction processing.
It is useful in distributed workflow orchestration.
It also supports audit trails and historical state reconstruction.

## Verification
Control code: LAB04-FINAL-RECOVERY-03
