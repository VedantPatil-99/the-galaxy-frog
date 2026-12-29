from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from galaxy_frog.domain.generation.workspace_answer import WORKSPACE_ANSWER_MAX_PASSAGE_CHARS
from galaxy_frog.domain.workspace_documents import WorkspaceDocumentSource
from galaxy_frog.domain.workspace_run_options import (
    EvidenceIdentifier,
    WorkspaceEvidenceKind,
    WorkspaceRunExecutionConfig,
    WorkspaceSourceKind,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextSource

PreparedPromptText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000, pattern=r"^[^\x00]+$"),
]


class WorkspacePreparedSourceVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: WorkspaceSourceKind
    source_id: UUID
    version_id: EvidenceIdentifier
    title: str
    content_sha256: Annotated[str, Field(min_length=64, max_length=64)]


class WorkspacePreparedCueLineage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cue_id: str
    origin: Literal["caption", "asr"]
    track_id: str | None = None
    transcription_run_id: UUID | None = None


class WorkspacePreparedPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reference: Annotated[str, StringConstraints(pattern=r"^E[1-6]$")]
    kind: WorkspaceEvidenceKind
    source_id: UUID
    version_id: EvidenceIdentifier
    evidence_id: EvidenceIdentifier
    title: str
    source: WorkspaceTextSource | WorkspaceDocumentSource | None = None
    section_number: int | None = None
    page_number: int | None = None
    start_char: int | None = None
    end_char: int | None = None
    start_ms: int | None = None
    end_ms: int | None = None
    cues: tuple[WorkspacePreparedCueLineage, ...] = ()
    excerpt: Annotated[str, Field(min_length=1, max_length=WORKSPACE_ANSWER_MAX_PASSAGE_CHARS)]
    passage_sha256: Annotated[str, Field(min_length=64, max_length=64)]


class WorkspacePreparedAnchorChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    anchor_id: Annotated[str, Field(min_length=64, max_length=64)]
    source_id: UUID
    source_title: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str
    match_kind: Literal["literal", "semantic"]


class WorkspacePreparedInputCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question: PreparedPromptText
    execution: WorkspaceRunExecutionConfig | None = None
    selected_anchor_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None

    @field_validator("question")
    @classmethod
    def nonempty_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a question.")
        return value


class WorkspacePreparedInputView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    prepared_input_id: UUID
    notebook_id: UUID
    chat_id: UUID
    question: str
    question_sha256: str
    execution: WorkspaceRunExecutionConfig
    source_versions: tuple[WorkspacePreparedSourceVersion, ...]
    passages: tuple[WorkspacePreparedPassage, ...]
    evidence_sha256: str
    selected_anchor: WorkspacePreparedAnchorChoice | None = None
    availability_status: Literal["current", "stale"] = "current"
    stale_reason: str | None = None
    created_at: datetime


class WorkspacePreparedInputNotFound(Exception):
    """Requested prepared input does not exist in the owned chat."""


class WorkspacePreparedInputConflict(Exception):
    """Prepared input does not match the submitted question or scope."""


class WorkspaceSourceScopeError(Exception):
    """Requested source or passage scope is empty, unavailable, or stale."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 409,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class WorkspaceInsufficientEvidenceError(Exception):
    """Authorized scope contains no grounded evidence matching the question."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class WorkspaceTemporalScopeError(Exception):
    """Temporal constraint requires explicit user resolution or cannot widen."""

    def __init__(
        self,
        message: str,
        *,
        anchors: tuple[WorkspacePreparedAnchorChoice, ...] = (),
        status: Literal["anchor_selection_required", "anchor_unresolved"] = "anchor_unresolved",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.anchors = anchors
        self.status = status


class WorkspaceTemporalAnchorInvalidError(Exception):
    """Selected temporal anchor does not match an authorized moment in scope."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
