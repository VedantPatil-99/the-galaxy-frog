"""Immutable local chat intent and the public projection of a saved turn."""

from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from galaxy_frog.domain.generation.workspace_answer import WorkspaceAnswerDraft
from galaxy_frog.domain.workspace_chat import PromptText
from galaxy_frog.domain.workspace_prepared_input import WorkspacePreparedPassage
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceAutomaticPolicy,
    WorkspaceExecutionMode,
    WorkspaceRunExecutionConfig,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextSource

TerminalRunStatus = Literal["completed", "stopped", "failed", "uncertain"]
RunStatus = Literal["queued", "preparing", "running", TerminalRunStatus]
ACTIVE_RUN_STATUSES = ("queued", "preparing", "running")
RETRYABLE_RUN_STATUSES = ("stopped", "failed", "uncertain")
RunFailure = Literal[
    "access_changed",
    "evidence_unavailable",
    "model_unavailable",
    "answer_unverified",
    "dispatch_unknown",
    "recovery_exhausted",
    "cloud_review_required",
    "cloud_quota_unavailable",
    "provider_rejected",
]


class WorkspacePassagePin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: UUID
    version_id: UUID
    block_id: UUID


class WorkspaceTurnSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    submission_key: UUID
    question: PromptText
    draft_revision: Annotated[int, Field(strict=True, ge=0, lt=2_147_483_647)]
    passage: WorkspacePassagePin | None = None
    prepared_input_id: UUID | None = None
    selected_anchor_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    execution: WorkspaceRunExecutionConfig | None = None
    pending_settings_revision: Annotated[int, Field(strict=True, ge=0, lt=2_147_483_647)] | None = (
        None
    )

    @model_validator(mode="after")
    def validate_evidence_source(self) -> WorkspaceTurnSubmit:
        if self.passage is not None and self.prepared_input_id is not None:
            raise ValueError("Choose either a pinned passage or a prepared input, not both.")
        if self.passage is not None and self.selected_anchor_id is not None:
            raise ValueError("Selected temporal anchor requires scoped preparation.")
        return self

    @field_validator("question")
    @classmethod
    def nonempty_question(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("Enter a question.")
        return text

    def fingerprint(self) -> str:
        exclude: set[str] | dict[str, bool | set[str]] = {
            "submission_key",
            "prepared_input_id",
            "selected_anchor_id",
        }
        if self.prepared_input_id is not None or self.selected_anchor_id is not None:
            exclude = {"submission_key"}
        elif self.passage is not None and (
            self.execution is None or self.execution.source_scope.mode == "all_eligible"
        ):
            # Preserve accepted one-passage submissions across the additive migration.
            exclude = {
                "submission_key": True,
                "prepared_input_id": True,
                "selected_anchor_id": True,
                "execution": {"source_scope"},
            }
        intent = self.model_dump_json(exclude=exclude)
        return sha256(intent.encode("utf-8")).hexdigest()


class WorkspaceRunRetry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    submission_key: UUID


class WorkspaceLocalRunSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: Literal["ollama", "gemini"] = "ollama"
    cloud_model: str | None = None
    policy: Literal["local-pasted-text-v1"] = "local-pasted-text-v1"
    model: str
    required_revision: str | None
    execution_mode: WorkspaceExecutionMode = "automatic"
    automatic_policy: WorkspaceAutomaticPolicy = "local_only"


class WorkspaceRunEvidence(BaseModel):
    source: WorkspaceTextSource
    block_id: UUID
    start_char: int
    end_char: int
    excerpt: str


class WorkspaceRunAttempt(BaseModel):
    provider: Literal["ollama", "gemini"]
    model: str
    status: Literal["unavailable", "possible_dispatch", "completed", "failed", "uncertain"]
    at: datetime
    usage: dict[str, int] | None = None


class WorkspaceRunExecutionView(BaseModel):
    claims: int
    attempts: tuple[WorkspaceRunAttempt, ...] = ()
    possible_dispatch_at: datetime | None


class WorkspaceRunView(BaseModel):
    run_id: UUID
    status: RunStatus
    revision: int
    settings: WorkspaceLocalRunSettings
    model_revision_at_dispatch: str | None
    retry_of_run_id: UUID | None
    execution: WorkspaceRunExecutionView
    failure: RunFailure | None
    evidence: WorkspaceRunEvidence | None
    prepared_input_id: UUID | None = None
    evidence_items: tuple[WorkspacePreparedPassage, ...] = ()
    requested_execution: WorkspaceRunExecutionConfig | None = None
    answer: WorkspaceAnswerDraft | None


class WorkspaceTurnView(BaseModel):
    turn_id: UUID
    sequence: int
    question: str
    passage: WorkspacePassagePin | None = None
    prepared_input_id: UUID | None = None
    created_at: datetime
    run: WorkspaceRunView


class WorkspaceTurnsPage(BaseModel):
    turns: tuple[WorkspaceTurnView, ...]
    next_before: int | None
