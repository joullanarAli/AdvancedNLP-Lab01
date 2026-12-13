
"""Tests for the Lab 02 persistent task contract."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from harness.task import (
    ALLOWED_TRANSITIONS,
    EvidenceRecord,
    ProcessedRange,
    ResourceUsage,
    TaskKind,
    TaskLimits,
    TaskSpec,
    TaskState,
    TaskStatus,
)


@pytest.fixture
def spec():
    return TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal="Study information retrieval",
        desired_result="Evidence-backed overview",
        constraints=("Use verified evidence only",),
        local_documents=("workspace/data/courses",),
    )


def test_default_limits():
    limits = TaskLimits()

    assert limits.max_total_tokens == 250_000
    assert limits.working_context_tokens == 16_384
    assert limits.output_reserve_tokens == 4_096
    assert limits.estimation_margin_tokens == 1_024
    assert limits.max_input_tokens == 11_264


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_total_tokens", 0),
        ("max_steps", -1),
        ("max_tool_calls", 0),
        ("max_search_requests", -1),
        ("max_http_requests", -1),
        ("working_context_tokens", 0),
        ("output_reserve_tokens", 0),
        ("estimation_margin_tokens", -1),
        ("max_tool_output_tokens", 0),
        ("max_step_output_tokens", 0),
        ("llm_timeout_seconds", 0),
        ("tool_timeout_seconds", -1),
        ("http_timeout_seconds", 0),
        ("max_runtime_seconds", 0),
        ("max_retries", -1),
        ("retry_backoff_seconds", -1),
        ("max_redirects", -1),
        ("max_download_bytes", 0),
    ],
)
def test_invalid_resource_limits(field, value):
    with pytest.raises(ValidationError):
        TaskLimits(**{field: value})


def test_invalid_context_allocation():
    with pytest.raises(ValidationError):
        TaskLimits(
            working_context_tokens=4096,
            output_reserve_tokens=4096,
            estimation_margin_tokens=1024,
        )


def test_invalid_output_allocation():
    with pytest.raises(ValidationError):
        TaskLimits(
            max_tool_output_tokens=5000,
            max_step_output_tokens=4000,
        )


def test_zero_web_budget_allowed():
    limits = TaskLimits(
        max_search_requests=0,
        max_http_requests=0,
    )

    assert limits.max_search_requests == 0
    assert limits.max_http_requests == 0


def test_limits_are_immutable():
    limits = TaskLimits()

    with pytest.raises(ValidationError):
        limits.max_total_tokens = 999999


def test_unknown_configuration_rejected():
    with pytest.raises(ValidationError):
        TaskLimits(unrecognized_limit=100)


def test_task_identity_and_root(spec):
    assert spec.task_id
    assert spec.thread_id
    assert spec.task_id != spec.thread_id
    assert spec.root == Path.cwd().resolve()
    assert spec.root.is_absolute()


def test_unique_task_identity(spec):
    second = TaskSpec.create(
        kind=TaskKind.LOCAL,
        goal=spec.goal,
        desired_result=spec.desired_result,
    )

    assert second.task_id != spec.task_id
    assert second.thread_id != spec.thread_id


@pytest.mark.parametrize(
    "field,value",
    [
        ("goal", ""),
        ("goal", "   "),
        ("desired_result", ""),
        ("desired_result", "   "),
        ("root", Path("relative/path")),
    ],
)
def test_invalid_task_spec(spec, field, value):
    data = spec.model_dump()
    data[field] = value

    with pytest.raises(ValidationError):
        TaskSpec.model_validate(data)


def test_task_spec_is_immutable(spec):
    with pytest.raises(ValidationError):
        spec.goal = "Modified without authorization"


def test_topic_only_web_task():
    spec = TaskSpec.create(
        kind=TaskKind.WEB,
        goal="Research state storage for LLM agents",
        desired_result="Compare approaches and limitations",
    )

    assert spec.local_documents == ()
    assert spec.kind == TaskKind.WEB


def test_initial_task_state(spec):
    state = TaskState(spec=spec)

    assert state.status == TaskStatus.QUEUED
    assert state.revision == 0
    assert state.usage.total_tokens == 0
    assert state.progress.url_queue == []
    assert state.progress.evidence == []


def test_independent_mutable_defaults(spec):
    first = TaskState(spec=spec)
    second = TaskState(spec=spec)

    first.progress.plan.append("Inspect documents")
    first.usage.steps = 1

    assert second.progress.plan == []
    assert second.usage.steps == 0


def test_token_accounting():
    usage = ResourceUsage(
        input_tokens=1200,
        output_tokens=300,
        estimated_tokens=100,
        reserved_tokens=500,
    )

    assert usage.total_tokens == 1600
    assert usage.committed_tokens == 2100


def test_negative_usage_rejected():
    with pytest.raises(ValidationError):
        ResourceUsage(input_tokens=-1)

    usage = ResourceUsage()

    with pytest.raises(ValidationError):
        usage.steps = -1


@pytest.mark.parametrize(
    "source,target",
    [
        (source, target)
        for source in TaskStatus
        for target in TaskStatus
    ],
)
def test_all_status_transitions(spec, source, target):
    state = TaskState(
        spec=spec,
        status=source,
    )

    if target in ALLOWED_TRANSITIONS[source]:
        state.transition(
            target,
            reason="Test transition",
        )

        assert state.status == target

    else:
        with pytest.raises(ValueError):
            state.transition(
                target,
                reason="Test transition",
            )

        assert state.status == source


@pytest.mark.parametrize(
    "target",
    [
        TaskStatus.PAUSED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    ],
)
def test_stop_requires_reason(spec, target):
    state = TaskState(
        spec=spec,
        status=TaskStatus.RUNNING,
    )

    with pytest.raises(ValueError):
        state.transition(target)

    assert state.status == TaskStatus.RUNNING


def test_pause_resume_retains_usage(spec):
    state = TaskState(spec=spec)

    state.transition(TaskStatus.RUNNING)

    state.usage.input_tokens = 1200
    state.usage.output_tokens = 300
    state.usage.steps = 2

    state.transition(
        TaskStatus.PAUSED,
        reason="Budget reached",
    )

    state.transition(TaskStatus.RUNNING)

    assert state.usage.total_tokens == 1500
    assert state.usage.steps == 2
    assert state.stop_reason is None


def test_processed_range():
    item = ProcessedRange(
        document_id="document-001",
        path="workspace/data/courses/search.md",
        content_hash="a" * 64,
        start_line=10,
        end_line=20,
        start_page=1,
        end_page=2,
    )

    assert item.start_line == 10
    assert item.end_line == 20


@pytest.mark.parametrize(
    "changes",
    [
        {"start_line": 0},
        {"end_line": 5},
        {"content_hash": "invalid"},
        {"start_page": 2, "end_page": None},
        {"start_page": 3, "end_page": 2},
    ],
)
def test_invalid_processed_range(changes):
    data = {
        "document_id": "document-001",
        "path": "workspace/data/search.md",
        "content_hash": "a" * 64,
        "start_line": 10,
        "end_line": 20,
    }

    data.update(changes)

    with pytest.raises(ValidationError):
        ProcessedRange(**data)


def test_local_evidence():
    evidence = EvidenceRecord(
        claim="BM25 uses term frequency saturation.",
        quote="Term frequency saturation in BM25.",
        source_kind=TaskKind.LOCAL,
        source_ref="workspace/data/search.md",
        document_id="document-001",
        content_hash="a" * 64,
        start_line=3,
        end_line=3,
    )

    assert evidence.document_id == "document-001"
    assert evidence.start_line == 3


def test_local_evidence_requires_provenance():
    with pytest.raises(ValidationError):
        EvidenceRecord(
            claim="Example claim",
            quote="Example quotation",
            source_kind=TaskKind.LOCAL,
            source_ref="workspace/data/search.md",
        )


def test_web_evidence_requires_artifact():
    with pytest.raises(ValidationError):
        EvidenceRecord(
            claim="Example claim",
            quote="Example quotation",
            source_kind=TaskKind.WEB,
            source_ref="https://example.com",
        )


def test_web_evidence():
    evidence = EvidenceRecord(
        claim="Example claim",
        quote="Example quotation",
        source_kind=TaskKind.WEB,
        source_ref="https://example.com",
        content_hash="b" * 64,
        artifact_id="artifact-001",
    )

    assert evidence.artifact_id == "artifact-001"


def test_mixed_evidence_rejected():
    with pytest.raises(ValidationError):
        EvidenceRecord(
            claim="Example claim",
            quote="Example quotation",
            source_kind=TaskKind.MIXED,
            source_ref="example",
        )


def test_serialization_roundtrip(spec):
    state = TaskState(spec=spec)

    state.transition(TaskStatus.RUNNING)
    state.usage.input_tokens = 100
    state.progress.summary = "Verified summary"

    restored = TaskState.model_validate_json(
        state.model_dump_json()
    )

    assert restored == state
    assert restored.spec.root == spec.root
    assert restored.usage.total_tokens == 100

@pytest.mark.parametrize(
    "field",
    [
        "llm_timeout_seconds",
        "tool_timeout_seconds",
        "http_timeout_seconds",
        "max_runtime_seconds",
        "retry_backoff_seconds",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        float("inf"),
        float("-inf"),
        float("nan"),
    ],
)
def test_nonfinite_limits_rejected(field, value):
    with pytest.raises(ValidationError):
        TaskLimits(**{field: value})


@pytest.mark.parametrize(
    "value",
    [
        float("inf"),
        float("-inf"),
        float("nan"),
    ],
)
def test_nonfinite_usage_rejected(value):
    with pytest.raises(ValidationError):
        ResourceUsage(elapsed_seconds=value)


def test_processed_range_is_immutable():
    item = ProcessedRange(
        document_id="document-001",
        path="workspace/data/search.md",
        content_hash="a" * 64,
        start_line=10,
        end_line=20,
    )

    with pytest.raises(ValidationError):
        item.start_line = 100

    assert item.start_line == 10
    assert item.end_line == 20


def test_evidence_is_immutable():
    evidence = EvidenceRecord(
        claim="BM25 uses term frequency saturation.",
        quote="Term frequency saturation in BM25.",
        source_kind=TaskKind.LOCAL,
        source_ref="workspace/data/search.md",
        document_id="document-001",
        content_hash="a" * 64,
        start_line=3,
        end_line=3,
    )

    original_quote = evidence.quote

    with pytest.raises(ValidationError):
        evidence.quote = "Unverified quotation"

    assert evidence.quote == original_quote