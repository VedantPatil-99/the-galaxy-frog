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
    WorkspaceRunSourceCandidate,
    WorkspaceRunTarget,
    WorkspaceSourceKind,
    WorkspaceSourceScopeConfig,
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
    supports_cloud_fallback: bool,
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
        available_under_automatic=manual_ready and supports_cloud_fallback,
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
            if not cloud_candidate.available_under_automatic:
                return (
                    "unavailable",
                    "cloud_fallback_disabled",
                    "Reviewed Gemini fallback is unavailable.",
                    None,
                    None,
                )
            if local_candidate.status != "ready":
                return (
                    "ready",
                    None,
                    None,
                    WorkspaceRunTarget(
                        provider="gemini",
                        model=cloud_candidate.model,
                    ),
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


def _evaluate_source_scope(
    source_scope: WorkspaceSourceScopeConfig,
    source_candidates: tuple[WorkspaceRunSourceCandidate, ...],
) -> tuple[str, str | None, str | None, int, str]:
    eligible_count = sum(1 for item in source_candidates if item.eligible)
    by_key = {(item.kind, item.source_id): item for item in source_candidates}

    if source_scope.mode == "all_eligible":
        if eligible_count == 0:
            return (
                "unavailable",
                "source_scope_empty",
                "No eligible sources in this notebook yet.",
                0,
                "All eligible sources (0 ready in notebook).",
            )
        return (
            "ready",
            None,
            None,
            eligible_count,
            f"All {eligible_count} eligible source(s) in this notebook.",
        )

    if source_scope.mode == "specific_sources":
        selected_count = len(source_scope.sources)
        for target in source_scope.sources:
            candidate = by_key.get((target.kind, target.source_id))
            if candidate is None:
                return (
                    "unavailable",
                    "source_scope_unavailable",
                    "One or more selected sources were removed or are unavailable in this notebook.",
                    eligible_count,
                    f"{selected_count} specific source(s) selected (contains unavailable source).",
                )
            if not candidate.eligible:
                return (
                    "unavailable",
                    "source_scope_unavailable",
                    candidate.ineligible_reason
                    or f"{candidate.title} has no indexed evidence available.",
                    eligible_count,
                    f"{selected_count} specific source(s) selected (contains ineligible source).",
                )
            if (
                target.expected_version_id is not None
                and target.expected_version_id != candidate.version_id
            ):
                return (
                    "unavailable",
                    "source_scope_stale",
                    f"{candidate.title} was updated since selection. Review and re-apply scope.",
                    eligible_count,
                    f"{selected_count} specific source(s) selected (version updated).",
                )
        return (
            "ready",
            None,
            None,
            eligible_count,
            f"{selected_count} specific source(s) selected in this notebook.",
        )

    passage_count = len(source_scope.passages)
    for passage in source_scope.passages:
        source_kind: WorkspaceSourceKind = (
            "document" if passage.kind == "page_ocr" else passage.kind
        )
        candidate = by_key.get((source_kind, passage.source_id))
        if (
            candidate is None
            or not candidate.eligible
            or (source_kind != "video" and candidate.version_id != passage.version_id)
        ):
            return (
                "unavailable",
                "passage_scope_stale",
                "One or more selected passages reference a removed or updated source.",
                eligible_count,
                f"{passage_count} exact passage(s) pinned (contains stale passage).",
            )
    return (
        "ready",
        None,
        None,
        eligible_count,
        f"{passage_count} exact passage(s) pinned for next question only.",
    )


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
    evidence_summary: str | None = None,
    source_candidates: tuple[WorkspaceRunSourceCandidate, ...] = (),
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
        supports_cloud_fallback=supports_cloud_fallback,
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
        "ready" if cloud_candidate.available_under_automatic else "unavailable"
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
                "Use reviewed Gemini only if Ollama is conclusively unavailable before dispatch."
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

    (
        effective_source_scope_status,
        effective_source_reason_code,
        effective_source_reason,
        eligible_source_count,
        computed_evidence_summary,
    ) = _evaluate_source_scope(effective_execution.source_scope, source_candidates)

    return WorkspaceRunOptionsResponse(
        chat_id=chat_id,
        effective_execution=effective_execution,
        has_pending_override=has_pending_override,
        effective_status=effective_status,
        effective_reason_code=effective_reason_code,
        effective_reason=effective_reason,
        effective_target=effective_target,
        effective_source_scope_status=(
            "ready" if effective_source_scope_status == "ready" else "unavailable"
        ),
        effective_source_reason_code=effective_source_reason_code,
        effective_source_reason=effective_source_reason,
        eligible_source_count=eligible_source_count,
        source_candidates=list(source_candidates),
        preferences=preferences,
        pending_settings=pending_settings,
        capabilities=WorkspaceRunCapabilities(
            supports_response_options=False,
            supports_manual_cloud=supports_manual_cloud,
            supports_cloud_fallback=supports_cloud_fallback,
        ),
        automatic_policies=automatic_policies,
        candidates=candidates,
        evidence_summary=(
            evidence_summary if evidence_summary is not None else computed_evidence_summary
        ),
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
