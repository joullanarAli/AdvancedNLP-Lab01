# Distributed Consensus

## Raft consensus

Raft maintains consistency across distributed replicas.
A leader manages log replication to follower nodes.
A majority quorum is required to commit log entries.

## Fault tolerance

Leader election allows the system to recover after leader failure.
Persistent logs support recovery after process restarts.

## Control identifier

Control code: LAB04-FINAL-CONSENSUS-01.
