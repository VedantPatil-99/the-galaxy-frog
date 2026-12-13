from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WorkspaceExecutionMode = Literal["automatic", "manual"]
WorkspaceAutomaticPolicy = Literal["local_only", "local_with_cloud_fallback"]
WorkspaceRunProvider = Literal["ollama", "gemini"]
WorkspaceOptionAvailability = Literal["ready", "unavailable", "incompatible", "policy_excluded"]
ShortIdentifier = Annotated[str, Field(min_length=1, max_length=120)]
RevisionInt = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
NextRevisionInt = Annotated[int, Field(strict=True, ge=0, lt=2_147_483_647)]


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

    @model_validator(mode="after")
    def validate_mode_target(self) -> WorkspaceRunExecutionConfig:
        if self.mode == "manual" and self.manual_target is None:
            raise ValueError("Manual execution requires a selected candidate target.")
        if self.mode == "automatic" and self.manual_target is not None:
            raise ValueError("Automatic execution cannot include a manual candidate target.")
        return self


class WorkspaceChatPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig
    revision: RevisionInt
    updated_at: datetime


class WorkspacePendingRunSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig | None = None
    revision: RevisionInt


class WorkspaceChatPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution: WorkspaceRunExecutionConfig
    expected_revision: NextRevisionInt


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


class WorkspaceRunOptionsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chat_id: UUID
    effective_execution: WorkspaceRunExecutionConfig
    has_pending_override: bool
    effective_status: WorkspaceOptionAvailability
    effective_reason_code: str | None = None
    effective_reason: str | None = None
    effective_target: WorkspaceRunTarget | None = None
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
