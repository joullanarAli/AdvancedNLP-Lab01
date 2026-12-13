
"""Tests for durable SQLite application state."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness.task import (
    EvidenceRecord,
    ProcessedRange,
    QueueStatus,
    TaskKind,
    TaskSpec,
    TaskState,
    TaskStatus,
    URLRecord,
)

from harness.state_store import (
    OperationConflictError,
    RevisionConflictError,
    StateStore,
    StateStoreError,
    TaskAlreadyExistsError,
    TaskNotFoundError,
)


@pytest.fixture
def store(tmp_path):
    return StateStore(tmp_path / "tasks.sqlite3")


@pytest.fixture
def state(store):
    spec = TaskSpec.create(
        kind=TaskKind.MIXED,
        goal="Study search and agent state storage",
        desired_result="Evidence-backed overview",
        constraints=("Use verified evidence only",),
        local_documents=("workspace/data/courses",),
    )

    return store.create_task(TaskState(spec=spec))


@pytest.fixture
def running(store, state):
    return store.transition(
        state.spec.task_id,
        TaskStatus.RUNNING,
    )


def test_database_created(store):
    assert store.db_path.exists()
    assert store.db_path.is_file()


def test_create_and_load(store, state):
    restored = store.load_task(state.spec.task_id)

    assert restored == state
    assert restored.revision == 0
    assert restored.status == TaskStatus.QUEUED


def test_missing_task(store):
    with pytest.raises(TaskNotFoundError):
        store.load_task("missing-task")


def test_duplicate_task_rejected(store, state):
    with pytest.raises(TaskAlreadyExistsError):
        store.create_task(state)

    assert len(store.list_tasks()) == 1


def test_duplicate_thread_rejected(store, state):
    data = state.spec.model_dump()
    data["task_id"] = "another-task"

    duplicate = TaskState(
        spec=TaskSpec.model_validate(data)
    )

    with pytest.raises(TaskAlreadyExistsError):
        store.create_task(duplicate)


def test_new_task_requires_revision_zero(store):
    spec = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Example goal",
        desired_result="Example result",
    )

    state = TaskState(
        spec=spec,
        revision=1,
    )

    with pytest.raises(StateStoreError):
        store.create_task(state)


def test_new_task_requires_queued_status(store):
    spec = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Example goal",
        desired_result="Example result",
    )

    state = TaskState(
        spec=spec,
        status=TaskStatus.RUNNING,
    )

    with pytest.raises(StateStoreError):
        store.create_task(state)


def test_status_filter(store, running):
    assert len(
        store.list_tasks(TaskStatus.RUNNING)
    ) == 1

    assert store.list_tasks(TaskStatus.QUEUED) == []


def test_persistent_progress(store, running):
    running.progress.plan = [
        "Inspect documents",
        "Extract evidence",
    ]

    running.progress.completed_items = [
        "Inspect documents"
    ]

    running.progress.summary = "Saved summary"
    running.usage.input_tokens = 1200
    running.usage.output_tokens = 300

    saved = store.save_task(running)

    restored = store.load_task(
        running.spec.task_id
    )

    assert restored == saved
    assert restored.revision == 2
    assert restored.usage.total_tokens == 1500


def test_stale_revision_rejected(store, running):
    task_id = running.spec.task_id

    first = store.load_task(task_id)
    stale = store.load_task(task_id)

    first.usage.steps += 1
    store.save_task(first)

    with pytest.raises(RevisionConflictError):
        store.save_task(stale)

    assert store.load_task(task_id).usage.steps == 1


def test_counter_decrease_rejected(store, running):
    running.usage.input_tokens = 1000
    running = store.save_task(running)

    running.usage.input_tokens = 0

    with pytest.raises(StateStoreError):
        store.save_task(running)

    restored = store.load_task(
        running.spec.task_id
    )

    assert restored.usage.input_tokens == 1000


def test_reservation_reconciliation(store, running):
    running.usage.reserved_tokens = 500
    running = store.save_task(running)

    running.usage.reserved_tokens = 0
    running.usage.input_tokens = 300
    running.usage.output_tokens = 100

    saved = store.save_task(running)

    assert saved.usage.reserved_tokens == 0
    assert saved.usage.total_tokens == 400


def test_unauthorized_configuration_change(
    store, running
):
    original = running.spec

    running.spec = original.model_copy(
        update={"goal": "Unauthorized goal"}
    )

    with pytest.raises(StateStoreError):
        store.save_task(running)

    assert (
        store.load_task(original.task_id).spec
        == original
    )


def test_invalid_persistent_transition(store, state):
    state.status = TaskStatus.COMPLETED

    with pytest.raises(StateStoreError):
        store.save_task(state)

    assert (
        store.load_task(state.spec.task_id).status
        == TaskStatus.QUEUED
    )


def test_terminal_state_cannot_change(store, running):
    completed = store.transition(
        running.spec.task_id,
        TaskStatus.COMPLETED,
    )

    completed.progress.summary = "Changed summary"

    with pytest.raises(StateStoreError):
        store.save_task(completed)


def test_pause_requires_reason(store, running):
    running.status = TaskStatus.PAUSED

    with pytest.raises(StateStoreError):
        store.save_task(running)


def test_pause_resume_retains_usage(store, running):
    running.usage.input_tokens = 1500
    running.usage.output_tokens = 500
    running.usage.steps = 4

    running = store.save_task(running)

    paused = store.transition(
        running.spec.task_id,
        TaskStatus.PAUSED,
        reason="Manual pause",
    )

    resumed = store.transition(
        paused.spec.task_id,
        TaskStatus.RUNNING,
    )

    assert resumed.usage.total_tokens == 2000
    assert resumed.usage.steps == 4
    assert resumed.status == TaskStatus.RUNNING


def test_state_and_event_transaction_rollback(
    store, running, monkeypatch
):
    task_id = running.spec.task_id

    before = store.load_task(task_id)
    event_count = len(store.get_events(task_id))

    running.usage.steps += 1

    def fail_event(*args, **kwargs):
        raise RuntimeError("Simulated event failure")

    monkeypatch.setattr(
        store,
        "_append_event",
        fail_event,
    )

    with pytest.raises(RuntimeError):
        store.save_task(running)

    assert store.load_task(task_id) == before

    assert len(
        store.get_events(task_id)
    ) == event_count


def test_operation_deduplication(store, running):
    task_id = running.spec.task_id
    request = {"path": "workspace/data/report.md"}

    first = store.begin_operation(
        task_id,
        "write-001",
        "write",
        request,
    )

    assert first["created"] is True

    store.finish_operation(
        task_id,
        "write-001",
        result={"ok": True},
    )

    repeated = store.begin_operation(
        task_id,
        "write-001",
        "write",
        request,
    )

    assert repeated["created"] is False
    assert repeated["operation"]["status"] == "completed"
    assert repeated["operation"]["result"] == {"ok": True}

    assert len(store.list_operations(task_id)) == 1


def test_operation_request_conflict(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "write-001",
        "write",
        {"path": "report.md"},
    )

    with pytest.raises(OperationConflictError):
        store.begin_operation(
            task_id,
            "write-001",
            "write",
            {"path": "another.md"},
        )


def test_operation_type_conflict(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "operation-001",
        "write",
        {"path": "report.md"},
    )

    with pytest.raises(OperationConflictError):
        store.begin_operation(
            task_id,
            "operation-001",
            "move",
            {"path": "report.md"},
        )


def test_operation_requires_running_task(store, state):
    with pytest.raises(StateStoreError):
        store.begin_operation(
            state.spec.task_id,
            "operation-001",
            "write",
            {"path": "report.md"},
        )


def test_operation_finish_is_idempotent(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "operation-001",
        "write",
        {},
    )

    first = store.finish_operation(
        task_id,
        "operation-001",
        result={"ok": True},
    )

    event_count = len(store.get_events(task_id))

    repeated = store.finish_operation(
        task_id,
        "operation-001",
        result={"ok": True},
    )

    assert first == repeated

    assert len(
        store.get_events(task_id)
    ) == event_count


def test_conflicting_final_result(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "operation-001",
        "write",
        {},
    )

    store.finish_operation(
        task_id,
        "operation-001",
        result={"ok": True},
    )

    with pytest.raises(OperationConflictError):
        store.finish_operation(
            task_id,
            "operation-001",
            result={"ok": False},
        )


def test_failed_operation_persisted(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "fetch-001",
        "web_fetch",
        {"url": "https://example.com"},
    )

    store.finish_operation(
        task_id,
        "fetch-001",
        error="HTTP timeout",
    )

    restored = StateStore(store.db_path)

    operation = restored.get_operation(
        task_id,
        "fetch-001",
    )

    assert operation["status"] == "failed"
    assert operation["error"] == "HTTP timeout"


def test_unfinished_operation_persisted(store, running):
    task_id = running.spec.task_id

    store.begin_operation(
        task_id,
        "write-001",
        "write",
        {"path": "report.md"},
    )

    restored = StateStore(store.db_path)

    operations = restored.list_operations(
        task_id,
        status="running",
    )

    assert len(operations) == 1
    assert operations[0]["operation_key"] == "write-001"

    repeated = restored.begin_operation(
        task_id,
        "write-001",
        "write",
        {"path": "report.md"},
    )

    assert repeated["created"] is False
    assert repeated["operation"]["status"] == "running"


def test_operation_transaction_rollback(
    store, running, monkeypatch
):
    task_id = running.spec.task_id

    def fail_event(*args, **kwargs):
        raise RuntimeError("Simulated event failure")

    monkeypatch.setattr(
        store,
        "_append_event",
        fail_event,
    )

    with pytest.raises(RuntimeError):
        store.begin_operation(
            task_id,
            "operation-001",
            "write",
            {},
        )

    assert store.get_operation(
        task_id,
        "operation-001",
    ) is None


def test_cross_process_recovery(tmp_path):
    db_path = tmp_path / "recovery.sqlite3"

    project_root = Path(__file__).resolve().parents[1]

    writer = """
import sys

from harness.task import (
    EvidenceRecord,
    ProcessedRange,
    QueueStatus,
    TaskKind,
    TaskSpec,
    TaskState,
    TaskStatus,
    URLRecord,
)
from harness.state_store import StateStore

store = StateStore(sys.argv[1])

spec = TaskSpec.create(
    kind=TaskKind.MIXED,
    goal="Research search and agent state storage",
    desired_result="Evidence-backed overview",
    constraints=("Use verified evidence only",),
)

state = store.create_task(TaskState(spec=spec))
task_id = state.spec.task_id

state = store.transition(task_id, TaskStatus.RUNNING)

state.usage.input_tokens = 1200
state.usage.output_tokens = 300
state.usage.steps = 3
state.usage.tool_calls = 5
state.usage.search_requests = 2
state.usage.http_requests = 1

state.progress.summary = "Control fact SEARCH-742"
state.progress.plan = ["Read documents", "Research web"]
state.progress.completed_items = ["Read documents"]

state.progress.search_queries = [
    "LLM agent state storage"
]

state.progress.url_queue = [
    URLRecord(
        url="https://example.com/read",
        discovered_from="LLM agent state storage",
        status=QueueStatus.DONE,
        artifact_id="source-001",
        content_hash="a" * 64,
    ),
    URLRecord(
        url="https://example.com/pending",
        discovered_from="LLM agent state storage",
    ),
]

state.progress.processed_ranges = [
    ProcessedRange(
        document_id="doc-001",
        path="workspace/data/search.md",
        content_hash="b" * 64,
        start_line=1,
        end_line=20,
        start_page=1,
        end_page=2,
    )
]

state.progress.evidence = [
    EvidenceRecord(
        claim="Control fact SEARCH-742",
        quote="Control fact SEARCH-742",
        source_kind=TaskKind.LOCAL,
        source_ref="workspace/data/search.md",
        document_id="doc-001",
        content_hash="b" * 64,
        start_line=10,
        end_line=10,
    )
]

state.progress.artifact_ids = ["source-001"]
state.progress.operation_keys = ["fetch-001"]

state = store.save_task(state)

store.begin_operation(
    task_id,
    "fetch-001",
    "web_fetch",
    {"url": "https://example.com/read"},
)

store.finish_operation(
    task_id,
    "fetch-001",
    result={"artifact_id": "source-001"},
)

store.transition(
    task_id,
    TaskStatus.PAUSED,
    reason="Process restart test",
)

print(task_id)
"""

    first = subprocess.run(
        [
            sys.executable,
            "-c",
            writer,
            str(db_path),
        ],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    task_id = first.stdout.strip()

    assert task_id
    assert db_path.exists()

    reader = """
import sys
import json

from harness.task import TaskStatus
from harness.state_store import StateStore

store = StateStore(sys.argv[1])
task_id = sys.argv[2]

state = store.load_task(task_id)

assert state.status == TaskStatus.PAUSED
assert state.usage.total_tokens == 1500
assert state.usage.steps == 3
assert state.usage.tool_calls == 5
assert state.usage.search_requests == 2
assert state.usage.http_requests == 1

assert state.progress.summary == "Control fact SEARCH-742"

assert state.spec.constraints == (
    "Use verified evidence only",
)

assert len(state.progress.url_queue) == 2
assert state.progress.url_queue[0].status.value == "done"
assert state.progress.url_queue[1].status.value == "pending"

assert len(state.progress.processed_ranges) == 1
assert state.progress.processed_ranges[0].end_line == 20

assert len(state.progress.evidence) == 1
assert state.progress.evidence[0].start_line == 10

assert state.progress.artifact_ids == ["source-001"]
assert state.progress.operation_keys == ["fetch-001"]

assert state.progress.search_queries == [
    "LLM agent state storage"
]

state = store.transition(task_id, TaskStatus.RUNNING)

repeated = store.begin_operation(
    task_id,
    "fetch-001",
    "web_fetch",
    {"url": "https://example.com/read"},
)

assert repeated["created"] is False
assert repeated["operation"]["status"] == "completed"

assert repeated["operation"]["result"] == {
    "artifact_id": "source-001"
}

print(json.dumps({
    "task_id": state.spec.task_id,
    "thread_id": state.spec.thread_id,
    "status": state.status.value,
    "tokens": state.usage.total_tokens,
    "steps": state.usage.steps,
    "queue_size": len(state.progress.url_queue),
    "evidence_count": len(state.progress.evidence),
    "operation_count": len(store.list_operations(task_id)),
}))
"""

    second = subprocess.run(
        [
            sys.executable,
            "-c",
            reader,
            str(db_path),
            task_id,
        ],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    result = json.loads(second.stdout)

    assert result["task_id"] == task_id
    assert result["status"] == "running"
    assert result["tokens"] == 1500
    assert result["steps"] == 3
    assert result["queue_size"] == 2
    assert result["evidence_count"] == 1
    assert result["operation_count"] == 1

    persisted = StateStore(db_path).load_task(task_id)

    assert (
        persisted.spec.thread_id
        == result["thread_id"]
    )

    print("\nCross-process recovery results:")
    print(json.dumps(result, indent=2))
    print("CROSS-PROCESS RECOVERY PASSED")


def test_transaction_aware_state_save(tmp_path):
    store = StateStore(tmp_path / "state.sqlite")

    spec = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Analyze search documents",
        desired_result="Evidence-backed overview",
    )

    state = store.create_task(TaskState(spec=spec))

    state = store.transition(
        state.spec.task_id,
        TaskStatus.RUNNING,
    )

    state.usage.input_tokens = 500
    state.usage.output_tokens = 100

    with store._transaction() as connection:
        saved = store._save_task_in_transaction(
            connection,
            state,
            event_type="transaction_test",
        )

    restored = store.load_task(state.spec.task_id)

    assert restored.revision == saved.revision
    assert restored.usage.total_tokens == 600
    assert restored.status == TaskStatus.RUNNING

    events = store.get_events(state.spec.task_id)

    assert events[-1]["event_type"] == "transaction_test"


def test_transaction_aware_save_rollback(tmp_path):
    store = StateStore(tmp_path / "state.sqlite")

    spec = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Test atomic persistence",
        desired_result="Verified rollback",
    )

    state = store.create_task(TaskState(spec=spec))

    state = store.transition(
        state.spec.task_id,
        TaskStatus.RUNNING,
    )

    original_revision = state.revision

    original_event_count = len(
        store.get_events(state.spec.task_id)
    )

    state.usage.reserved_tokens = 1000

    with pytest.raises(RuntimeError, match="Simulated failure"):
        with store._transaction() as connection:
            store._save_task_in_transaction(
                connection,
                state,
                event_type="reservation_test",
            )

            raise RuntimeError("Simulated failure")

    restored = store.load_task(state.spec.task_id)

    assert restored.revision == original_revision
    assert restored.usage.reserved_tokens == 0

    assert len(
        store.get_events(state.spec.task_id)
    ) == original_event_count

def test_atomic_operation_and_state_update(tmp_path):
    store = StateStore(tmp_path / "state.sqlite")

    spec = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Test atomic operation updates",
        desired_result="Consistent persistent state",
    )

    state = store.create_task(TaskState(spec=spec))

    state = store.transition(
        state.spec.task_id,
        TaskStatus.RUNNING,
    )

    task_id = state.spec.task_id

    store.begin_operation(
        task_id,
        "atomic-test-001",
        "model_call",
        {"estimated_tokens": 1000},
    )

    state.usage.reserved_tokens = 1000

    with store._transaction() as connection:
        store._save_task_in_transaction(
            connection,
            state,
            event_type="reservation_test",
        )

        cursor = connection.execute(
            """
            UPDATE operations
            SET status = 'completed',
                result_json = ?
            WHERE task_id = ?
              AND operation_key = ?
            """,
            (
                '{"test": true}',
                task_id,
                "atomic-test-001",
            ),
        )

        assert cursor.rowcount == 1

    restored = store.load_task(task_id)

    operation = store.get_operation(
        task_id,
        "atomic-test-001",
    )

    assert restored.usage.reserved_tokens == 1000
    assert operation["status"] == "completed"
    assert operation["result"] == {"test": True}

def test_resource_accounting_audit_event(tmp_path):
    store = StateStore(tmp_path / "state.sqlite")

    spec = TaskSpec.create(
        kind=TaskKind.MIXED,
        goal="Verify resource accounting",
        desired_result="Complete audit event",
    )

    state = store.create_task(TaskState(spec=spec))

    state = store.transition(
        state.spec.task_id,
        TaskStatus.RUNNING,
    )

    state.usage.input_tokens = 1200
    state.usage.output_tokens = 300
    state.usage.reserved_tokens = 500

    state.usage.model_calls = 2
    state.usage.steps = 2
    state.usage.tool_calls = 3
    state.usage.search_requests = 1
    state.usage.http_requests = 2

    saved = store.save_task(
        state,
        event_type="resource_accounting_test",
    )

    events = store.get_events(saved.spec.task_id)
    payload = events[-1]["payload"]

    assert payload["total_tokens"] == 1500
    assert payload["reserved_tokens"] == 500
    assert payload["committed_tokens"] == 2000

    assert payload["model_calls"] == 2
    assert payload["steps"] == 2
    assert payload["tool_calls"] == 3
    assert payload["search_requests"] == 1
    assert payload["http_requests"] == 2
