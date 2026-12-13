from __future__ import annotations

from uuid import UUID

from galaxy_frog.domain.workspace_run_options import (
    WorkspaceAutomaticPolicyOption,
    WorkspaceChatPreferences,
    WorkspaceOptionAvailability,
    WorkspacePendingRunSettings,
    WorkspaceRunCandidateOption,
    WorkspaceRunCapabilities,
    WorkspaceRunConfigurationError,
    WorkspaceRunExecutionConfig,
    WorkspaceRunOptionsResponse,
    WorkspaceRunTarget,
)

DEFAULT_EVIDENCE_SUMMARY = (
    "Answers stay grounded in the pinned passage attached to the question in this composer."
)


def _find_installed_revision(installed: dict[str, str], model: str) -> str | None:
    return installed.get(model) or installed.get(f"{model}:latest")


def _evaluate_configured_local_candidate(
    *,
    configured_local_model: str,
    configured_local_revision: str | None,
    ollama_is_local: bool,
    installed_ollama_models: dict[str, str] | None,
    ollama_probe_error: str | None,
) -> WorkspaceRunCandidateOption:
    status: WorkspaceOptionAvailability
    reason_code: str | None = None
    reason: str | None = None
    installed_revision: str | None = None

    if not ollama_is_local:
        status = "unavailable"
        reason_code = "ollama_origin_not_local"
        reason = "Local Ollama origin must resolve to loopback."
    elif installed_ollama_models is None:
        status = "unavailable"
        reason_code = "ollama_unreachable"
        reason = ollama_probe_error or "Local Ollama service is unreachable."
    else:
        installed_revision = _find_installed_revision(
            installed_ollama_models, configured_local_model
        )
        if installed_revision is None:
            status = "unavailable"
            reason_code = "local_model_not_installed"
            reason = f"Local model {configured_local_model} is not installed in Ollama."
        elif (
            configured_local_revision is not None
            and installed_revision != configured_local_revision
        ):
            status = "incompatible"
            reason_code = "local_model_revision_mismatch"
            reason = (
                f"Installed {configured_local_model} revision does not match required revision."
            )
        else:
            status = "ready"

    ready = status == "ready"
    return WorkspaceRunCandidateOption(
        provider="ollama",
        label=f"Ollama · {configured_local_model}",
        model=configured_local_model,
        required_revision=configured_local_revision,
        installed_revision=installed_revision,
        status=status,
        reason_code=reason_code,
        reason=reason,
        available_under_automatic=ready,
        available_under_manual=ready,
    )


def _evaluate_cloud_candidate(
    *,
    configured_cloud_model: str | None,
    effective_execution: WorkspaceRunExecutionConfig,
    supports_manual_cloud: bool,
    cloud_credentials_configured: bool,
) -> WorkspaceRunCandidateOption:
    excluded_by_policy = (
        effective_execution.mode == "automatic"
        and effective_execution.automatic_policy == "local_only"
    )
    if excluded_by_policy:
        status: WorkspaceOptionAvailability = "policy_excluded"
        reason_code: str | None = "excluded_by_local_only_policy"
        reason: str | None = "Excluded by the Local only automatic policy."
    elif not supports_manual_cloud:
        status = "unavailable"
        reason_code = "cloud_execution_disabled"
        reason = "Cloud Gemini execution is gated until reviewed cloud admission is enabled."
    elif configured_cloud_model is None:
        status = "unavailable"
        reason_code = "cloud_model_not_configured"
        reason = "Cloud Gemini model is not configured on the server."
    elif not cloud_credentials_configured:
        status = "unavailable"
        reason_code = "cloud_credentials_missing"
        reason = "Gemini API credentials are not configured on the server."
    else:
        status = "ready"
        reason_code = None
        reason = None

    manual_ready = (
        supports_manual_cloud
        and configured_cloud_model is not None
        and cloud_credentials_configured
    )
    return WorkspaceRunCandidateOption(
        provider="gemini",
        label=(
            f"Gemini · {configured_cloud_model}"
            if configured_cloud_model is not None
            else "Gemini (cloud text)"
        ),
        model=configured_cloud_model or "gemini-text",
        required_revision=None,
        installed_revision=None,
        status=status,
        reason_code=reason_code,
        reason=reason,
        available_under_automatic=False,
        available_under_manual=manual_ready,
    )


def _evaluate_effective_target(
    *,
    effective_execution: WorkspaceRunExecutionConfig,
    local_candidate: WorkspaceRunCandidateOption,
    cloud_candidate: WorkspaceRunCandidateOption,
    configured_local_model: str,
    installed_ollama_models: dict[str, str] | None,
) -> tuple[
    WorkspaceOptionAvailability,
    str | None,
    str | None,
    WorkspaceRunTarget | None,
    WorkspaceRunCandidateOption | None,
]:
    if effective_execution.mode == "automatic":
        if effective_execution.automatic_policy == "local_with_cloud_fallback":
            return (
                "unavailable",
                "cloud_fallback_disabled",
                "Automatic cloud fallback is gated until cloud execution and fallback are enabled.",
                None,
                None,
            )
        if local_candidate.status != "ready":
            return (
                local_candidate.status,
                local_candidate.reason_code,
                local_candidate.reason,
                None,
                None,
            )
        return (
            "ready",
            None,
            None,
            WorkspaceRunTarget(
                provider="ollama",
                model=local_candidate.model,
                required_revision=local_candidate.required_revision,
            ),
            None,
        )

    assert effective_execution.manual_target is not None
    target = effective_execution.manual_target

    if target.provider == "gemini":
        if cloud_candidate.status != "ready":
            return (
                cloud_candidate.status,
                cloud_candidate.reason_code,
                cloud_candidate.reason,
                None,
                None,
            )
        if target.model != cloud_candidate.model:
            return (
                "incompatible",
                "unsupported_cloud_model",
                f"Cloud model {target.model} does not match configured {cloud_candidate.model}.",
                None,
                None,
            )
        return ("ready", None, None, target, None)

    if target.model != configured_local_model:
        if (
            installed_ollama_models is not None
            and _find_installed_revision(installed_ollama_models, target.model) is not None
        ):
            extra = WorkspaceRunCandidateOption(
                provider="ollama",
                label=f"Ollama · {target.model}",
                model=target.model,
                required_revision=target.required_revision,
                installed_revision=_find_installed_revision(installed_ollama_models, target.model),
                status="incompatible",
                reason_code="unsupported_local_model",
                reason=(
                    f"{target.model} is installed in Ollama but is not configured for local "
                    "workspace answer generation."
                ),
                available_under_automatic=False,
                available_under_manual=False,
            )
            return ("incompatible", extra.reason_code, extra.reason, None, None)

        missing_candidate = WorkspaceRunCandidateOption(
            provider="ollama",
            label=f"Ollama · {target.model}",
            model=target.model,
            required_revision=target.required_revision,
            installed_revision=None,
            status="unavailable",
            reason_code="remembered_model_unavailable",
            reason=(
                f"Configured selection {target.model} is no longer installed or configured on "
                "this workspace."
            ),
            available_under_automatic=False,
            available_under_manual=False,
        )
        return (
            "unavailable",
            missing_candidate.reason_code,
            missing_candidate.reason,
            None,
            missing_candidate,
        )

    if local_candidate.status != "ready":
        return (
            local_candidate.status,
            local_candidate.reason_code,
            local_candidate.reason,
            None,
            None,
        )

    if (
        target.required_revision is not None
        and local_candidate.installed_revision != target.required_revision
    ):
        return (
            "incompatible",
            "local_model_revision_mismatch",
            f"Installed {target.model} revision does not match saved required revision.",
            None,
            None,
        )

    return ("ready", None, None, target, None)


def evaluate_workspace_run_options(
    *,
    chat_id: UUID,
    preferences: WorkspaceChatPreferences,
    pending_settings: WorkspacePendingRunSettings,
    configured_local_model: str,
    configured_local_revision: str | None,
    configured_cloud_model: str | None,
    ollama_is_local: bool,
    installed_ollama_models: dict[str, str] | None,
    ollama_probe_error: str | None = None,
    supports_manual_cloud: bool = False,
    supports_cloud_fallback: bool = False,
    cloud_credentials_configured: bool = False,
    evidence_summary: str = DEFAULT_EVIDENCE_SUMMARY,
) -> WorkspaceRunOptionsResponse:
    has_pending_override = pending_settings.execution is not None
    effective_execution = pending_settings.execution or preferences.execution

    local_candidate = _evaluate_configured_local_candidate(
        configured_local_model=configured_local_model,
        configured_local_revision=configured_local_revision,
        ollama_is_local=ollama_is_local,
        installed_ollama_models=installed_ollama_models,
        ollama_probe_error=ollama_probe_error,
    )
    cloud_candidate = _evaluate_cloud_candidate(
        configured_cloud_model=configured_cloud_model,
        effective_execution=effective_execution,
        supports_manual_cloud=supports_manual_cloud,
        cloud_credentials_configured=cloud_credentials_configured,
    )

    candidates: list[WorkspaceRunCandidateOption] = [local_candidate]
    if installed_ollama_models is not None:
        local_aliases = {configured_local_model, f"{configured_local_model}:latest"}
        for installed_model in sorted(installed_ollama_models):
            if installed_model in local_aliases:
                continue
            candidates.append(
                WorkspaceRunCandidateOption(
                    provider="ollama",
                    label=f"Ollama · {installed_model}",
                    model=installed_model,
                    required_revision=None,
                    installed_revision=installed_ollama_models[installed_model],
                    status="incompatible",
                    reason_code="unsupported_local_model",
                    reason=(
                        f"{installed_model} is installed in Ollama but is not configured for "
                        "local workspace answer generation."
                    ),
                    available_under_automatic=False,
                    available_under_manual=False,
                )
            )
    candidates.append(cloud_candidate)

    (
        effective_status,
        effective_reason_code,
        effective_reason,
        effective_target,
        stale_candidate,
    ) = _evaluate_effective_target(
        effective_execution=effective_execution,
        local_candidate=local_candidate,
        cloud_candidate=cloud_candidate,
        configured_local_model=configured_local_model,
        installed_ollama_models=installed_ollama_models,
    )
    if stale_candidate is not None:
        candidates.append(stale_candidate)

    fallback_status: WorkspaceOptionAvailability = (
        "ready"
        if supports_cloud_fallback
        and (local_candidate.status == "ready" or cloud_credentials_configured)
        else "unavailable"
    )
    automatic_policies = [
        WorkspaceAutomaticPolicyOption(
            policy="local_only",
            label="Local only",
            description="Run answers exclusively in local Ollama. Cloud providers are excluded.",
            status=local_candidate.status,
            reason_code=local_candidate.reason_code,
            reason=local_candidate.reason,
            candidate_order=["ollama"],
        ),
        WorkspaceAutomaticPolicyOption(
            policy="local_with_cloud_fallback",
            label="Local with approved Gemini fallback",
            description=(
                "Try local Ollama first, then offer reviewed Gemini fallback if local fails."
            ),
            status=fallback_status,
            reason_code=None if supports_cloud_fallback else "cloud_fallback_disabled",
            reason=(
                None
                if supports_cloud_fallback
                else "Automatic cloud fallback is gated until reviewed cloud fallback is enabled."
            ),
            candidate_order=["ollama", "gemini"],
        ),
    ]

    return WorkspaceRunOptionsResponse(
        chat_id=chat_id,
        effective_execution=effective_execution,
        has_pending_override=has_pending_override,
        effective_status=effective_status,
        effective_reason_code=effective_reason_code,
        effective_reason=effective_reason,
        effective_target=effective_target,
        preferences=preferences,
        pending_settings=pending_settings,
        capabilities=WorkspaceRunCapabilities(
            supports_response_options=False,
            supports_manual_cloud=supports_manual_cloud,
            supports_cloud_fallback=supports_cloud_fallback,
        ),
        automatic_policies=automatic_policies,
        candidates=candidates,
        evidence_summary=evidence_summary,
    )


def validate_execution_for_save(
    execution: WorkspaceRunExecutionConfig,
    *,
    configured_local_model: str,
    configured_local_revision: str | None,
    configured_cloud_model: str | None,
    supports_manual_cloud: bool,
    supports_cloud_fallback: bool,
) -> None:
    if execution.mode == "automatic":
        if (
            execution.automatic_policy == "local_with_cloud_fallback"
            and not supports_cloud_fallback
        ):
            raise WorkspaceRunConfigurationError(
                "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE",
                "Automatic cloud fallback is gated until reviewed cloud fallback is enabled.",
            )
        return

    assert execution.manual_target is not None
    target = execution.manual_target
    if target.provider == "gemini":
        if not supports_manual_cloud:
            raise WorkspaceRunConfigurationError(
                "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE",
                "Cloud Gemini execution is gated until reviewed cloud admission is enabled.",
            )
        if configured_cloud_model is None:
            raise WorkspaceRunConfigurationError(
                "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE",
                "Cloud Gemini model is not configured on the server.",
            )
        if target.model != configured_cloud_model:
            raise WorkspaceRunConfigurationError(
                "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE",
                f"Cloud model {target.model} is not configured for workspace answers.",
            )
        return

    if target.model != configured_local_model:
        raise WorkspaceRunConfigurationError(
            "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE",
            f"Local model {target.model} is not configured for local workspace answer generation.",
        )
    if (
        target.required_revision is not None
        and configured_local_revision is not None
        and target.required_revision != configured_local_revision
    ):
        raise WorkspaceRunConfigurationError(
            "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE",
            "Required local model revision does not match configured revision.",
        )
