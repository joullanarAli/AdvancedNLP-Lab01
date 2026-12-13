
"""Persistent task contracts for the Lab 02 harness."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskKind(str, Enum):
    LOCAL = "local"
    WEB = "web"
    MIXED = "mixed"


ALLOWED_TRANSITIONS = {
    TaskStatus.QUEUED: {
        TaskStatus.RUNNING,
        TaskStatus.CANCELLED,
    },
    TaskStatus.RUNNING: {
        TaskStatus.PAUSED,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.PAUSED: {
        TaskStatus.RUNNING,
        TaskStatus.CANCELLED,
    },
    TaskStatus.COMPLETED: set(),
    TaskStatus.FAILED: set(),
    TaskStatus.CANCELLED: set(),
}


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        allow_inf_nan=False,
    )


class TaskLimits(ContractModel):
    """User-configurable resource limits."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        allow_inf_nan=False,
    )

    max_total_tokens: int = Field(default=250_000, gt=0)
    max_steps: int = Field(default=100, gt=0)
    max_tool_calls: int = Field(default=300, gt=0)

    max_search_requests: int = Field(default=20, ge=0)
    max_http_requests: int = Field(default=60, ge=0)

    working_context_tokens: int = Field(
        default=16_384, gt=0
    )
    output_reserve_tokens: int = Field(
        default=4_096, gt=0
    )
    estimation_margin_tokens: int = Field(
        default=1_024, ge=0
    )

    max_tool_output_tokens: int = Field(
        default=1_500, gt=0
    )
    max_step_output_tokens: int = Field(
        default=4_000, gt=0
    )

    llm_timeout_seconds: float = Field(
        default=60, gt=0
    )
    tool_timeout_seconds: float = Field(
        default=30, gt=0
    )
    http_timeout_seconds: float = Field(
        default=20, gt=0
    )
    max_runtime_seconds: float = Field(
        default=1_800, gt=0
    )

    max_retries: int = Field(default=2, ge=0)
    retry_backoff_seconds: float = Field(
        default=1, ge=0
    )
    max_redirects: int = Field(default=5, ge=0)
    max_download_bytes: int = Field(
        default=2_000_000, gt=0
    )

    @model_validator(mode="after")
    def validate_limits(self) -> TaskLimits:
        if (
            self.output_reserve_tokens
            + self.estimation_margin_tokens
            >= self.working_context_tokens
        ):
            raise ValueError(
                "Context must leave room for input tokens"
            )

        if (
            self.max_tool_output_tokens
            > self.max_step_output_tokens
        ):
            raise ValueError(
                "Per-tool output limit exceeds step limit"
            )

        return self

    @property
    def max_input_tokens(self) -> int:
        return (
            self.working_context_tokens
            - self.output_reserve_tokens
            - self.estimation_margin_tokens
        )


class ResourceUsage(ContractModel):
    """Cumulative counters, retained across restarts."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    reserved_tokens: int = Field(default=0, ge=0)
    estimated_tokens: int = Field(default=0, ge=0)

    model_calls: int = Field(default=0, ge=0)
    failed_model_calls: int = Field(default=0, ge=0)
    compaction_calls: int = Field(default=0, ge=0)
    compactions: int = Field(default=0, ge=0)

    steps: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    failed_tool_calls: int = Field(default=0, ge=0)

    search_requests: int = Field(default=0, ge=0)
    http_requests: int = Field(default=0, ge=0)
    redirects: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    cache_hits: int = Field(default=0, ge=0)

    downloaded_bytes: int = Field(default=0, ge=0)
    elapsed_seconds: float = Field(default=0, ge=0)

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.estimated_tokens
        )

    @property
    def committed_tokens(self) -> int:
        return self.total_tokens + self.reserved_tokens


class QueueStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"
    SKIPPED = "skipped"


class URLRecord(ContractModel):
    url: str = Field(min_length=1)
    title: str = ""
    snippet: str = ""

    discovered_from: str = Field(min_length=1)
    discovered_at: datetime = Field(
        default_factory=utc_now
    )

    status: QueueStatus = QueueStatus.PENDING

    selection_reason: str = ""
    rejection_reason: str = ""

    final_url: str | None = None
    content_hash: str | None = None
    artifact_id: str | None = None

    attempts: int = Field(default=0, ge=0)
    error: str | None = None


class ProcessedRange(ContractModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )
    document_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    content_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)

    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)

    processed_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_range(self) -> ProcessedRange:
        if self.end_line < self.start_line:
            raise ValueError("Invalid line range")

        if (self.start_page is None) != (
            self.end_page is None
        ):
            raise ValueError(
                "Both page boundaries must be supplied"
            )

        if (
            self.start_page is not None
            and self.end_page is not None
            and self.end_page < self.start_page
        ):
            raise ValueError("Invalid page range")

        return self


class EvidenceRecord(ContractModel):
    
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )
    evidence_id: str = Field(
        default_factory=lambda: uuid4().hex
    )

    claim: str = Field(min_length=1)
    quote: str = Field(min_length=1)

    source_kind: TaskKind
    source_ref: str = Field(min_length=1)

    document_id: str | None = None
    content_hash: str | None = None

    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)

    start_page: int | None = Field(default=None, ge=1)
    end_page: int | None = Field(default=None, ge=1)

    artifact_id: str | None = None

    created_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_provenance(self) -> EvidenceRecord:
        if self.source_kind == TaskKind.MIXED:
            raise ValueError(
                "Evidence must identify one source type"
            )

        if self.source_kind == TaskKind.LOCAL:
            if not self.document_id or not self.content_hash:
                raise ValueError(
                    "Local evidence requires document identity"
                )

            if self.start_line is None or self.end_line is None:
                raise ValueError(
                    "Local evidence requires line boundaries"
                )

        if self.source_kind == TaskKind.WEB:
            if not self.artifact_id or not self.content_hash:
                raise ValueError(
                    "Web evidence requires saved source content"
                )

        if self.content_hash is not None:
            import re

            if not re.fullmatch(
                r"[a-f0-9]{64}", self.content_hash
            ):
                raise ValueError("Invalid content hash")

        for start, end in (
            (self.start_line, self.end_line),
            (self.start_page, self.end_page),
        ):
            if (start is None) != (end is None):
                raise ValueError("Incomplete source range")

            if (
                start is not None
                and end is not None
                and end < start
            ):
                raise ValueError("Invalid source range")

        return self


class TaskProgress(ContractModel):
    plan: list[str] = Field(default_factory=list)
    completed_items: list[str] = Field(
        default_factory=list
    )

    summary: str = ""
    decisions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)

    search_queries: list[str] = Field(default_factory=list)
    url_queue: list[URLRecord] = Field(default_factory=list)

    processed_ranges: list[ProcessedRange] = Field(
        default_factory=list
    )
    evidence: list[EvidenceRecord] = Field(
        default_factory=list
    )

    artifact_ids: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    operation_keys: list[str] = Field(default_factory=list)

    completion_criteria: list[str] = Field(
        default_factory=list
    )
    omissions: list[str] = Field(default_factory=list)


class TaskSpec(ContractModel):
    """Immutable user-authorized task configuration."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    task_id: str = Field(
        default_factory=lambda: uuid4().hex
    )
    thread_id: str = Field(
        default_factory=lambda: uuid4().hex
    )

    kind: TaskKind
    goal: str = Field(min_length=1)
    desired_result: str = Field(min_length=1)

    root: Path

    constraints: tuple[str, ...] = ()
    local_documents: tuple[str, ...] = ()

    limits: TaskLimits = Field(
        default_factory=TaskLimits
    )

    created_at: datetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_spec(self) -> TaskSpec:
        if not self.goal.strip():
            raise ValueError("Task goal cannot be blank")

        if not self.desired_result.strip():
            raise ValueError("Desired result cannot be blank")

        if not self.root.is_absolute():
            raise ValueError(
                "Task root must be an absolute path"
            )

        if self.root != self.root.resolve():
            raise ValueError(
                "Task root must be normalized and resolved"
            )

        return self

    @classmethod
    def create(
        cls,
        *,
        kind: TaskKind,
        goal: str,
        desired_result: str,
        constraints: tuple[str, ...] = (),
        local_documents: tuple[str, ...] = (),
        limits: TaskLimits | None = None,
    ) -> TaskSpec:
        return cls(
            kind=kind,
            goal=goal,
            desired_result=desired_result,
            root=Path.cwd().resolve(),
            constraints=constraints,
            local_documents=local_documents,
            limits=limits or TaskLimits(),
        )


class TaskState(ContractModel):
    spec: TaskSpec

    status: TaskStatus = TaskStatus.QUEUED

    progress: TaskProgress = Field(
        default_factory=TaskProgress
    )
    usage: ResourceUsage = Field(
        default_factory=ResourceUsage
    )

    stop_reason: str | None = None

    revision: int = Field(default=0, ge=0)

    updated_at: datetime = Field(
        default_factory=utc_now
    )

    def transition(
        self,
        target: TaskStatus,
        reason: str | None = None,
    ) -> None:
        if target not in ALLOWED_TRANSITIONS[self.status]:
            raise ValueError(
                f"Invalid transition: "
                f"{self.status.value} -> {target.value}"
            )

        if target in {
            TaskStatus.PAUSED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        } and not (reason and reason.strip()):
            raise ValueError(
                "Stopping a task requires a reason"
            )

        self.status = target
        self.stop_reason = reason
        self.updated_at = utc_now()
