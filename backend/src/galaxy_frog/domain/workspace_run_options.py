from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from galaxy_frog.domain.generation.workspace_answer import WORKSPACE_ANSWER_MAX_PASSAGES

WorkspaceExecutionMode = Literal["automatic", "manual"]
WorkspaceAutomaticPolicy = Literal["local_only", "local_with_cloud_fallback"]
WorkspaceRunProvider = Literal["ollama", "gemini"]
WorkspaceOptionAvailability = Literal["ready", "unavailable", "incompatible", "policy_excluded"]
WorkspaceSourceKind = Literal["video", "text", "document"]
WorkspaceEvidenceKind = Literal["video", "text", "document", "page_ocr"]
WorkspaceSourceScopeMode = Literal["all_eligible", "specific_sources", "selected_passages"]
ShortIdentifier = Annotated[str, Field(min_length=1, max_length=120)]
EvidenceIdentifier = Annotated[str, Field(min_length=1, max_length=128)]
RevisionInt = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
NextRevisionInt = Annotated[int, Field(strict=True, ge=0, lt=2_147_483_647)]


class WorkspaceSourceScopeTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: WorkspaceSourceKind
    source_id: UUID
    expected_version_id: EvidenceIdentifier | None = None


class WorkspaceSelectedPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: WorkspaceEvidenceKind
    source_id: UUID
    evidence_id: EvidenceIdentifier
    version_id: EvidenceIdentifier
    section_number: Annotated[int, Field(strict=True, ge=1)] | None = None

    @model_validator(mode="after")
    def validate_section_for_kind(self) -> WorkspaceSelectedPassage:
        if self.kind in {"document", "page_ocr"} and self.section_number is None:
            raise ValueError("Document and OCR passages require a section number.")
        if self.kind in {"video", "text"} and self.section_number is not None:
            raise ValueError("Video and pasted text passages cannot specify a section number.")
        return self


class WorkspaceSourceScopeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: WorkspaceSourceScopeMode = "all_eligible"
    sources: tuple[WorkspaceSourceScopeTarget, ...] = Field(default=(), max_length=200)
    passages: tuple[WorkspaceSelectedPassage, ...] = Field(
        default=(), max_length=WORKSPACE_ANSWER_MAX_PASSAGES
    )

    @model_validator(mode="after")
    def validate_scope_fields(self) -> WorkspaceSourceScopeConfig:
        if self.mode == "all_eligible":
            if self.sources or self.passages:
                raise ValueError(
                    "All eligible sources cannot carry explicit source or passage lists."
                )
            return self
        if self.mode == "specific_sources":
            if not self.sources:
                raise ValueError("Select at least one source for specific source scope.")
            if self.passages:
                raise ValueError("Specific source scope cannot carry pinned passages.")
            if len({(item.kind, item.source_id) for item in self.sources}) != len(self.sources):
                raise ValueError("Choose distinct sources for specific source scope.")
            return self
        if not self.passages:
            raise ValueError("Select at least one passage for exact passage scope.")
        if self.sources:
            raise ValueError("Exact passage scope cannot carry a specific source list.")
        if len({(item.kind, item.source_id, item.evidence_id) for item in self.passages}) != len(
            self.passages
        ):
            raise ValueError("Choose distinct passages for exact passage scope.")
        return self


class WorkspaceRunTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: WorkspaceRunProvider
    model: ShortIdentifier
    required_revision: ShortIdentifier | None = None

    @field_validator("model")
    @classmethod
    def strip_nonempty_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model name cannot be blank.")
        return cleaned

    @field_validator("required_revision")
    @classmethod
    def strip_nonempty_revision(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Required revision cannot be blank.")
        return cleaned


class WorkspaceRunExecutionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: WorkspaceExecutionMode = "automatic"
    automatic_policy: WorkspaceAutomaticPolicy = "local_only"
    manual_target: WorkspaceRunTarget | None = None
    source_scope: WorkspaceSourceScopeConfig = Field(default_factory=WorkspaceSourceScopeConfig)

    @model_validator(mode="after")
    def validate_mode_target(self) -> WorkspaceRunExecutionConfig:
        if self.mode == "manual" and self.manual_target is None:
            raise ValueError("Manual execution requires a selected candidate target.")
        if self.mode == "automatic" and self.manual_target is not None:
            raise ValueError("Automatic execution cannot include a manual candidate target.")
        return self

    def reusable_copy(self) -> WorkspaceRunExecutionConfig:
        if self.source_scope.mode != "selected_passages":
            return self
        return self.model_copy(update={"source_scope": WorkspaceSourceScopeConfig()})


class WorkspaceChatPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig
    revision: RevisionInt
    updated_at: datetime

    @model_validator(mode="after")
    def validate_reusable_scope(self) -> WorkspaceChatPreferences:
        if self.execution.source_scope.mode == "selected_passages":
            raise ValueError(
                "Exact passages apply to one question only and cannot be saved in chat preferences."
            )
        return self


class WorkspacePendingRunSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig | None = None
    revision: RevisionInt


class WorkspacePendingPassages(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scope: WorkspaceSourceScopeConfig
    expected_pending_revision: NextRevisionInt

    @model_validator(mode="after")
    def exact_passages_only(self) -> WorkspacePendingPassages:
        if self.scope.mode != "selected_passages":
            raise ValueError("Choose exact passages for the pending question.")
        return self


class WorkspaceChatPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig
    expected_revision: NextRevisionInt
    pending_passages: WorkspacePendingPassages | None = None

    @model_validator(mode="after")
    def validate_reusable_scope(self) -> WorkspaceChatPreferencesUpdate:
        if self.execution.source_scope.mode == "selected_passages":
            raise ValueError(
                "Exact passages apply to one question only and cannot be remembered for the chat."
            )
        return self


class WorkspacePendingRunSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig | None = None
    expected_revision: NextRevisionInt


class WorkspaceRunCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    supports_response_options: bool = False
    supports_manual_cloud: bool = False
    supports_cloud_fallback: bool = False
    unsupported_notice: str = "Response style and retrieval depth are controlled by server policy."


class WorkspaceAutomaticPolicyOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    policy: WorkspaceAutomaticPolicy
    label: str
    description: str
    status: WorkspaceOptionAvailability
    reason_code: str | None = None
    reason: str | None = None
    candidate_order: list[WorkspaceRunProvider]


class WorkspaceRunCandidateOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: WorkspaceRunProvider
    label: str
    model: str
    required_revision: str | None = None
    installed_revision: str | None = None
    status: WorkspaceOptionAvailability
    reason_code: str | None = None
    reason: str | None = None
    available_under_automatic: bool
    available_under_manual: bool


class WorkspaceRunSourceCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: WorkspaceSourceKind
    source_id: UUID
    title: str
    version_id: str
    eligible: bool
    ineligible_reason: str | None = None
    passage_count: int = Field(ge=0)
    subtitle: str | None = None


class WorkspaceRunOptionsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chat_id: UUID
    effective_execution: WorkspaceRunExecutionConfig
    has_pending_override: bool
    effective_status: WorkspaceOptionAvailability
    effective_reason_code: str | None = None
    effective_reason: str | None = None
    effective_target: WorkspaceRunTarget | None = None
    effective_source_scope_status: Literal["ready", "unavailable"] = "ready"
    effective_source_reason_code: str | None = None
    effective_source_reason: str | None = None
    eligible_source_count: int = Field(default=0, ge=0)
    source_candidates: list[WorkspaceRunSourceCandidate] = Field(default=[])
    preferences: WorkspaceChatPreferences
    pending_settings: WorkspacePendingRunSettings
    capabilities: WorkspaceRunCapabilities
    automatic_policies: list[WorkspaceAutomaticPolicyOption]
    candidates: list[WorkspaceRunCandidateOption]
    evidence_summary: str


class WorkspacePreferenceConflict(Exception):
    """The chat's remembered preferences changed concurrently."""


class WorkspaceRunSettingsConflict(Exception):
    """The chat's pending next-question settings changed concurrently."""


class WorkspaceRunConfigurationError(Exception):
    """Requested execution settings are incompatible or gated by server policy."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class WorkspaceRuntimeExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    configured_local_model: str
    configured_local_revision: str | None = None
    configured_cloud_model: str | None = None
    supports_manual_cloud: bool = False
    supports_cloud_fallback: bool = False
