
"""Durable SQLite task storage for the Lab 02 harness."""

from __future__ import annotations

import json
import sqlite3

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from harness.task import (
    ALLOWED_TRANSITIONS,
    TaskState,
    TaskStatus,
    utc_now,
)


SCHEMA_VERSION = 1


class StateStoreError(RuntimeError):
    """Base exception for persistent state errors."""


class TaskNotFoundError(StateStoreError):
    """Requested task does not exist."""


class TaskAlreadyExistsError(StateStoreError):
    """Task identity already exists."""


class RevisionConflictError(StateStoreError):
    """An outdated task revision was submitted."""


class OperationConflictError(StateStoreError):
    """Operation identity conflicts with existing data."""


class BudgetExceededError(StateStoreError):
    """A requested model call cannot fit its budget."""


class StateStore:
    """SQLite-backed persistent application state."""

    def __init__(
        self,
        db_path: str | Path,
    ) -> None:
        self.db_path = Path(db_path).resolve()

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._initialize()

    @contextmanager
    def _connection(
        self,
    ) -> Iterator[sqlite3.Connection]:

        connection = sqlite3.connect(
            self.db_path,
            timeout=10,
            isolation_level=None,
        )

        connection.row_factory = sqlite3.Row

        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA synchronous = FULL")

        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(
        self,
    ) -> Iterator[sqlite3.Connection]:

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            try:
                yield connection
                connection.commit()

            except BaseException:
                connection.rollback()
                raise

    def _initialize(self) -> None:

        with self._connection() as connection:

            connection.execute("PRAGMA journal_mode = WAL")

            version = connection.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version not in (0, SCHEMA_VERSION):
                raise StateStoreError(
                    f"Unsupported schema version: {version}"
                )

            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    state_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,

                    FOREIGN KEY (task_id)
                        REFERENCES tasks(task_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS operations (
                    task_id TEXT NOT NULL,
                    operation_key TEXT NOT NULL,
                    operation_type TEXT NOT NULL,
                    request_json TEXT NOT NULL,

                    status TEXT NOT NULL CHECK (
                        status IN (
                            'running',
                            'completed',
                            'failed'
                        )
                    ),

                    result_json TEXT,
                    error TEXT,

                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,

                    PRIMARY KEY (
                        task_id,
                        operation_key
                    ),

                    FOREIGN KEY (task_id)
                        REFERENCES tasks(task_id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS
                    idx_tasks_status
                ON tasks(status);

                CREATE INDEX IF NOT EXISTS
                    idx_events_task
                ON task_events(task_id, event_id);

                CREATE INDEX IF NOT EXISTS
                    idx_operations_status
                ON operations(task_id, status);
                """
            )

            connection.execute(
                f"PRAGMA user_version = {SCHEMA_VERSION}"
            )

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )

    @staticmethod
    def _get_task_row(
        connection: sqlite3.Connection,
        task_id: str,
    ) -> sqlite3.Row:

        row = connection.execute(
            """
            SELECT *
            FROM tasks
            WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()

        if row is None:
            raise TaskNotFoundError(task_id)

        return row

    @staticmethod
    def _decode_state(
        row: sqlite3.Row,
    ) -> TaskState:

        state = TaskState.model_validate_json(
            row["state_json"]
        )

        if (
            state.spec.task_id != row["task_id"]
            or state.spec.thread_id != row["thread_id"]
            or state.revision != row["revision"]
            or state.status.value != row["status"]
        ):
            raise StateStoreError(
                "Stored task metadata is inconsistent"
            )

        return state

    def _append_event(
        self,
        connection: sqlite3.Connection,
        *,
        task_id: str,
        revision: int,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:

        connection.execute(
            """
            INSERT INTO task_events (
                task_id,
                revision,
                event_type,
                payload_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                task_id,
                revision,
                event_type,
                self._json(payload),
                utc_now().isoformat(),
            ),
        )

    def create_task(
        self,
        state: TaskState,
    ) -> TaskState:

        state = TaskState.model_validate_json(
            state.model_dump_json()
        )

        if state.revision != 0:
            raise StateStoreError(
                "New tasks must start at revision zero"
            )

        if state.status != TaskStatus.QUEUED:
            raise StateStoreError(
                "New tasks must start in queued status"
            )

        with self._transaction() as connection:

            try:
                connection.execute(
                    """
                    INSERT INTO tasks (
                        task_id,
                        thread_id,
                        status,
                        revision,
                        state_json,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        state.spec.task_id,
                        state.spec.thread_id,
                        state.status.value,
                        state.revision,
                        state.model_dump_json(),
                        state.spec.created_at.isoformat(),
                        state.updated_at.isoformat(),
                    ),
                )

            except sqlite3.IntegrityError as exc:
                raise TaskAlreadyExistsError(
                    state.spec.task_id
                ) from exc

            self._append_event(
                connection,
                task_id=state.spec.task_id,
                revision=state.revision,
                event_type="task_created",
                payload={
                    "status": state.status.value,
                    "thread_id": state.spec.thread_id,
                },
            )

        return state

    def load_task(
        self,
        task_id: str,
    ) -> TaskState:

        with self._connection() as connection:
            row = self._get_task_row(
                connection,
                task_id,
            )

            return self._decode_state(row)

    def list_tasks(
        self,
        status: TaskStatus | None = None,
    ) -> list[TaskState]:

        with self._connection() as connection:

            if status is None:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM tasks
                    ORDER BY created_at DESC
                    """
                ).fetchall()

            else:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM tasks
                    WHERE status = ?
                    ORDER BY created_at DESC
                    """,
                    (status.value,),
                ).fetchall()

            return [
                self._decode_state(row)
                for row in rows
            ]

    @staticmethod
    def _validate_update(
        previous: TaskState,
        updated: TaskState,
    ) -> None:

        if previous.spec != updated.spec:
            raise StateStoreError(
                "Task configuration cannot be changed "
                "through ordinary state updates"
            )

        if previous.status != updated.status:

            if updated.status not in ALLOWED_TRANSITIONS[
                previous.status
            ]:
                raise StateStoreError(
                    "Invalid persistent status transition"
                )

        elif previous.status in {
            TaskStatus.COMPLETED,
            TaskStatus.CANCELLED,
            TaskStatus.FAILED,
        }:
            raise StateStoreError(
                "Terminal task state cannot be modified"
            )

        if updated.status in {
            TaskStatus.PAUSED,
            TaskStatus.CANCELLED,
            TaskStatus.FAILED,
        } and not (
            updated.stop_reason
            and updated.stop_reason.strip()
        ):
            raise StateStoreError(
                "Stopped task requires a reason"
            )

        old_usage = previous.usage.model_dump()
        new_usage = updated.usage.model_dump()

        # Reservations may decrease after reconciliation.
        for field, old_value in old_usage.items():

            if field == "reserved_tokens":
                continue

            if new_usage[field] < old_value:
                raise StateStoreError(
                    f"Resource counter decreased: {field}"
                )

    def _save_task_in_transaction(
        self,
        connection: sqlite3.Connection,
        state: TaskState,
        *,
        event_type: str = "state_saved",
        payload: dict[str, Any] | None = None,
        budget_update: bool = False,
    ) -> TaskState:
        """
        Save task state using an existing transaction.

        The caller owns the transaction and is responsible
        for committing or rolling back all related changes.
        """

        candidate = TaskState.model_validate_json(
            state.model_dump_json()
        )

        task_id = candidate.spec.task_id

        row = self._get_task_row(
            connection,
            task_id,
        )

        previous = self._decode_state(row)

        if candidate.revision != previous.revision:
            raise RevisionConflictError(
                f"Expected revision {previous.revision}, "
                f"received {candidate.revision}"
            )

        self._validate_update(
            previous,
            candidate,
        )

        active = connection.execute("""SELECT request_json FROM operations WHERE task_id=?
            AND operation_type='budget_model_call' AND status='running'""", (task_id,)).fetchall()
        managed = sum(json.loads(r['request_json'])['reserved_tokens'] for r in active)
        if candidate.usage.reserved_tokens < managed:
            raise StateStoreError("Cannot release active model reservations")
        if not budget_update and active and candidate.usage.reserved_tokens != previous.usage.reserved_tokens:
            raise StateStoreError("Active reservations require budget reconciliation")
        if active and candidate.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            raise StateStoreError("Reconcile active model reservations before terminal transition")

        candidate.revision += 1
        candidate.updated_at = utc_now()

        cursor = connection.execute(
            """
            UPDATE tasks
            SET
                status = ?,
                revision = ?,
                state_json = ?,
                updated_at = ?
            WHERE task_id = ?
                AND revision = ?
            """,
            (
                candidate.status.value,
                candidate.revision,
                candidate.model_dump_json(),
                candidate.updated_at.isoformat(),
                task_id,
                previous.revision,
            ),
        )

        if cursor.rowcount != 1:
            raise RevisionConflictError(task_id)

        self._append_event(
            connection,
            task_id=task_id,
            revision=candidate.revision,
            event_type=event_type,
            payload={
                **(payload or {}),
                "previous_status": previous.status.value,
                "status": candidate.status.value,
                "stop_reason": candidate.stop_reason,
                "total_tokens": candidate.usage.total_tokens,
                "reserved_tokens": (
                    candidate.usage.reserved_tokens
                ),
                "committed_tokens": (
                    candidate.usage.committed_tokens
                ),
                "steps": candidate.usage.steps,
                "model_calls": candidate.usage.model_calls,
                "tool_calls": candidate.usage.tool_calls,
                "search_requests": (
                    candidate.usage.search_requests
                ),
                "http_requests": (
                    candidate.usage.http_requests
                ),
            },
        )

        return candidate

    def save_task(
        self,
        state: TaskState,
        *,
        event_type: str = "state_saved",
        payload: dict[str, Any] | None = None,
    ) -> TaskState:
        """Save task state in an independent transaction."""

        with self._transaction() as connection:
            return self._save_task_in_transaction(
                connection,
                state,
                event_type=event_type,
                payload=payload,
            )

    def transition(
        self,
        task_id: str,
        target: TaskStatus,
        reason: str | None = None,
    ) -> TaskState:

        state = self.load_task(task_id)

        state.transition(
            target,
            reason=reason,
        )

        return self.save_task(
            state,
            event_type="status_changed",
        )

    def get_events(
        self,
        task_id: str,
    ) -> list[dict[str, Any]]:

        with self._connection() as connection:

            self._get_task_row(
                connection,
                task_id,
            )

            rows = connection.execute(
                """
                SELECT *
                FROM task_events
                WHERE task_id = ?
                ORDER BY event_id
                """,
                (task_id,),
            ).fetchall()

            events = []

            for row in rows:
                event = dict(row)

                event["payload"] = json.loads(
                    event.pop("payload_json")
                )

                events.append(event)

            return events

    @staticmethod
    def _decode_operation(
        row: sqlite3.Row,
    ) -> dict[str, Any]:

        operation = dict(row)

        operation["request"] = json.loads(
            operation.pop("request_json")
        )

        result_json = operation.pop("result_json")

        operation["result"] = (
            json.loads(result_json)
            if result_json is not None
            else None
        )

        return operation

    def get_operation(
        self,
        task_id: str,
        operation_key: str,
    ) -> dict[str, Any] | None:

        with self._connection() as connection:

            row = connection.execute(
                """
                SELECT *
                FROM operations
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (task_id, operation_key),
            ).fetchone()

            if row is None:
                return None

            return self._decode_operation(row)

    def begin_operation(
        self,
        task_id: str,
        operation_key: str,
        operation_type: str,
        request: dict[str, Any],
    ) -> dict[str, Any]:

        if not operation_key.strip():
            raise ValueError(
                "Operation key cannot be blank"
            )

        if not operation_type.strip():
            raise ValueError(
                "Operation type cannot be blank"
            )

        if operation_type == "budget_model_call":
            raise StateStoreError("Use reserve_model_call for budget operations")

        request_json = self._json(request)

        with self._transaction() as connection:

            task = self._get_task_row(
                connection,
                task_id,
            )

            row = connection.execute(
                """
                SELECT *
                FROM operations
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (task_id, operation_key),
            ).fetchone()

            if row is not None:

                if (
                    row["operation_type"] != operation_type
                    or row["request_json"] != request_json
                ):
                    raise OperationConflictError(
                        "Operation key reused for "
                        "a different request"
                    )

                return {
                    "created": False,
                    "operation": self._decode_operation(row),
                }

            if task["status"] != TaskStatus.RUNNING.value:
                raise StateStoreError(
                    "New operations require a running task"
                )

            now = utc_now().isoformat()

            connection.execute(
                """
                INSERT INTO operations (
                    task_id,
                    operation_key,
                    operation_type,
                    request_json,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, 'running', ?, ?)
                """,
                (
                    task_id,
                    operation_key,
                    operation_type,
                    request_json,
                    now,
                    now,
                ),
            )

            self._append_event(
                connection,
                task_id=task_id,
                revision=task["revision"],
                event_type="operation_started",
                payload={
                    "operation_key": operation_key,
                    "operation_type": operation_type,
                },
            )

            row = connection.execute(
                """
                SELECT *
                FROM operations
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (task_id, operation_key),
            ).fetchone()

            return {
                "created": True,
                "operation": self._decode_operation(row),
            }

    def finish_operation(
        self,
        task_id: str,
        operation_key: str,
        *,
        result: Any = None,
        error: str | None = None,
    ) -> dict[str, Any]:

        target_status = (
            "failed" if error is not None
            else "completed"
        )

        result_json = self._json(result)

        with self._transaction() as connection:

            task = self._get_task_row(
                connection,
                task_id,
            )

            row = connection.execute(
                """
                SELECT *
                FROM operations
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (task_id, operation_key),
            ).fetchone()

            if row is None:
                raise StateStoreError(
                    "Operation was not started"
                )

            if row["operation_type"] == "budget_model_call":
                raise StateStoreError("Use reconcile_model_call for budget operations")

            if row["status"] != "running":

                if (
                    row["status"] == target_status
                    and row["result_json"] == result_json
                    and row["error"] == error
                ):
                    return self._decode_operation(row)

                raise OperationConflictError(
                    "Operation already has a final result"
                )

            connection.execute(
                """
                UPDATE operations
                SET
                    status = ?,
                    result_json = ?,
                    error = ?,
                    updated_at = ?
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (
                    target_status,
                    result_json,
                    error,
                    utc_now().isoformat(),
                    task_id,
                    operation_key,
                ),
            )

            self._append_event(
                connection,
                task_id=task_id,
                revision=task["revision"],
                event_type="operation_finished",
                payload={
                    "operation_key": operation_key,
                    "status": target_status,
                    "error": error,
                },
            )

            row = connection.execute(
                """
                SELECT *
                FROM operations
                WHERE task_id = ?
                    AND operation_key = ?
                """,
                (task_id, operation_key),
            ).fetchone()

            return self._decode_operation(row)

    def list_operations(
        self,
        task_id: str,
        status: str | None = None,
    ) -> list[dict[str, Any]]:

        with self._connection() as connection:

            self._get_task_row(
                connection,
                task_id,
            )

            if status is None:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM operations
                    WHERE task_id = ?
                    ORDER BY created_at
                    """,
                    (task_id,),
                ).fetchall()

            else:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM operations
                    WHERE task_id = ?
                        AND status = ?
                    ORDER BY created_at
                    """,
                    (task_id, status),
                ).fetchall()

            return [
                self._decode_operation(row)
                for row in rows
            ]

    def reserve_model_call(self, task_id: str, operation_key: str, *,
                           input_tokens: int, compaction: bool = False) -> dict:
        """Reserve one attempt. Only created=True authorizes execution."""
        if not isinstance(operation_key, str) or not operation_key.strip():
            raise ValueError("Operation key cannot be blank")
        if type(input_tokens) is not int or input_tokens < 0:
            raise ValueError("input_tokens must be a nonnegative integer")
        if type(compaction) is not bool:
            raise ValueError("compaction must be boolean")
        denied = None
        with self._transaction() as connection:
            state = self._decode_state(self._get_task_row(connection, task_id))
            limits = state.spec.limits
            amount = input_tokens + limits.output_reserve_tokens + limits.estimation_margin_tokens
            request = {"input_tokens": input_tokens, "compaction": compaction,
                       "reserved_tokens": amount, "max_output_tokens": limits.output_reserve_tokens}
            row = self._budget_operation(connection, task_id, operation_key)
            if row is not None:
                if row['operation_type'] != 'budget_model_call' or row['request_json'] != self._json(request):
                    raise OperationConflictError("Operation key reused for a different request")
                return {"created": False, "operation": self._decode_operation(row)}
            if state.status != TaskStatus.RUNNING:
                raise StateStoreError("New model calls require a running task")
            if amount > limits.working_context_tokens:
                # Context compaction may still be possible; do not pause here.
                raise BudgetExceededError("Working context limit exceeded")
            if state.usage.committed_tokens + amount > limits.max_total_tokens:
                denied = "Total token budget exhausted"
                state.transition(TaskStatus.PAUSED, reason=denied)
                self._save_task_in_transaction(connection, state, event_type="budget_denied")
            else:
                now = utc_now().isoformat()
                connection.execute("""INSERT INTO operations
                    (task_id, operation_key, operation_type, request_json, status, created_at, updated_at)
                    VALUES (?, ?, 'budget_model_call', ?, 'running', ?, ?)""",
                    (task_id, operation_key, self._json(request), now, now))
                state.usage.reserved_tokens += amount
                state.usage.model_calls += 1
                if compaction:
                    state.usage.compaction_calls += 1
                self._save_task_in_transaction(connection, state, event_type="model_reserved",
                    payload={"operation_key": operation_key, **request}, budget_update=True)
                return {"created": True, "operation": self._decode_operation(
                    self._budget_operation(connection, task_id, operation_key))}
        # Raise only after committing the pause.
        raise BudgetExceededError(denied)

    @staticmethod
    def _budget_operation(connection, task_id, operation_key):
        return connection.execute("SELECT * FROM operations WHERE task_id=? AND operation_key=?",
                                  (task_id, operation_key)).fetchone()

    def reconcile_model_call(self, task_id: str, operation_key: str, *,
                             input_tokens: int | None = None, output_tokens: int | None = None,
                             error: str | None = None) -> dict:
        """Charge reported usage, or the full reservation if usage is unknown."""
        if (input_tokens is None) != (output_tokens is None):
            raise ValueError("Supply both usage counters or neither")
        for value in (input_tokens, output_tokens):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("Usage must be a nonnegative integer")
        if error is not None and (not isinstance(error, str) or not error.strip()):
            raise ValueError("Error must be a nonblank string")
        with self._transaction() as connection:
            return self._reconcile_model_in_transaction(connection, task_id, operation_key,
                                                        input_tokens, output_tokens, error)

    def _reconcile_model_in_transaction(self, connection, task_id, operation_key,
                                        input_tokens, output_tokens, error):
        state = self._decode_state(self._get_task_row(connection, task_id))
        row = self._budget_operation(connection, task_id, operation_key)
        if row is None or row['operation_type'] != 'budget_model_call':
            raise OperationConflictError("No model reservation for this key")
        amount = json.loads(row['request_json'])['reserved_tokens']
        estimated = amount if input_tokens is None else 0
        result = {"input_tokens": input_tokens, "output_tokens": output_tokens,
                  "estimated_tokens": estimated,
                  "charged_tokens": estimated + (input_tokens or 0) + (output_tokens or 0)}
        status = 'failed' if error is not None else 'completed'
        if row['status'] != 'running':
            if row['status'] == status and row['result_json'] == self._json(result) and row['error'] == error:
                return self._decode_operation(row)
            raise OperationConflictError("Model reservation already reconciled differently")
        if state.usage.reserved_tokens < amount:
            raise StateStoreError("Inconsistent reservation balance")
        state.usage.reserved_tokens -= amount
        state.usage.input_tokens += input_tokens or 0
        state.usage.output_tokens += output_tokens or 0
        state.usage.estimated_tokens += estimated
        if error is not None:
            state.usage.failed_model_calls += 1
        connection.execute("""UPDATE operations SET status=?, result_json=?, error=?, updated_at=?
                              WHERE task_id=? AND operation_key=?""",
                           (status, self._json(result), error, utc_now().isoformat(), task_id, operation_key))
        if state.status == TaskStatus.RUNNING and state.usage.committed_tokens >= state.spec.limits.max_total_tokens:
            state.transition(TaskStatus.PAUSED, reason="Total token budget exhausted")
        self._save_task_in_transaction(connection, state, event_type="model_reconciled",
            payload={"operation_key": operation_key, **result, "error": error,
                     "reservation_overrun": result['charged_tokens'] > amount}, budget_update=True)
        return self._decode_operation(self._budget_operation(connection, task_id, operation_key))

    def recover_model_reservations(self, task_id: str) -> list[dict]:
        """Explicit recovery, only after the former worker has stopped."""
        with self._transaction() as connection:
            self._get_task_row(connection, task_id)
            rows = connection.execute("""SELECT operation_key FROM operations WHERE task_id=?
                AND operation_type='budget_model_call' AND status='running' ORDER BY operation_key""",
                (task_id,)).fetchall()
            return [self._reconcile_model_in_transaction(connection, task_id, row['operation_key'],
                     None, None, 'Interrupted model attempt; usage unknown') for row in rows]
