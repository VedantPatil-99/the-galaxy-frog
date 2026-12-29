from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from galaxy_frog.application.workspace_run_options import (
    evaluate_workspace_run_options,
    validate_execution_for_save,
)
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceChatPreferences,
    WorkspacePendingRunSettings,
    WorkspaceRunConfigurationError,
    WorkspaceRunExecutionConfig,
    WorkspaceRunTarget,
)

CHAT_ID = UUID("00000000-0000-4000-8000-000000000101")
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def _prefs(
    execution: WorkspaceRunExecutionConfig | None = None,
    revision: int = 0,
) -> WorkspaceChatPreferences:
    return WorkspaceChatPreferences(
        execution=execution or WorkspaceRunExecutionConfig(),
        revision=revision,
        updated_at=NOW,
    )


def _pending(
    execution: WorkspaceRunExecutionConfig | None = None,
    revision: int = 0,
) -> WorkspacePendingRunSettings:
    return WorkspacePendingRunSettings(execution=execution, revision=revision)


def test_execution_config_requires_manual_target_iff_manual() -> None:
    auto = WorkspaceRunExecutionConfig()
    assert auto.mode == "automatic"
    assert auto.automatic_policy == "local_only"
    assert auto.manual_target is None

    with pytest.raises(ValidationError):
        WorkspaceRunExecutionConfig(mode="manual", manual_target=None)

    with pytest.raises(ValidationError):
        WorkspaceRunExecutionConfig(
            mode="automatic",
            manual_target=WorkspaceRunTarget(provider="ollama", model="qwen3:8b"),
        )

    with pytest.raises(ValidationError):
        WorkspaceRunTarget(provider="ollama", model="   ")

    with pytest.raises(ValidationError):
        WorkspaceRunTarget(provider="ollama", model="qwen3:8b", required_revision="   ")

    trimmed = WorkspaceRunTarget(
        provider="ollama", model="  qwen3:8b  ", required_revision="  sha256:abc  "
    )
    assert trimmed.model == "qwen3:8b"
    assert trimmed.required_revision == "sha256:abc"

    no_rev = WorkspaceRunTarget(provider="ollama", model="qwen3:8b", required_revision=None)
    assert no_rev.required_revision is None


def test_evaluate_run_options_automatic_local_ready_with_cloud_excluded_and_capabilities() -> None:
    response = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:111",
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:111", "bge-m3:latest": "sha256:embed"},
    )

    assert response.has_pending_override is False
    assert response.effective_status == "ready"
    assert response.effective_reason_code is None
    assert response.effective_target == WorkspaceRunTarget(
        provider="ollama", model="qwen3:8b", required_revision="sha256:111"
    )
    assert response.capabilities.supports_response_options is False
    assert response.capabilities.supports_manual_cloud is False
    assert response.capabilities.supports_cloud_fallback is False

    by_policy = {opt.policy: opt for opt in response.automatic_policies}
    assert by_policy["local_only"].status == "ready"
    assert by_policy["local_only"].candidate_order == ["ollama"]
    assert by_policy["local_with_cloud_fallback"].status == "unavailable"
    assert by_policy["local_with_cloud_fallback"].reason_code == "cloud_fallback_disabled"

    by_model = {(c.provider, c.model): c for c in response.candidates}
    local_candidate = by_model[("ollama", "qwen3:8b")]
    assert local_candidate.status == "ready"
    assert local_candidate.installed_revision == "sha256:111"
    assert local_candidate.available_under_automatic is True
    assert local_candidate.available_under_manual is True

    embed_candidate = by_model[("ollama", "bge-m3:latest")]
    assert embed_candidate.status == "incompatible"
    assert embed_candidate.reason_code == "unsupported_local_model"
    assert embed_candidate.available_under_automatic is False
    assert embed_candidate.available_under_manual is False

    gemini_candidate = by_model[("gemini", "gemini-2.5-flash")]
    assert gemini_candidate.status == "policy_excluded"
    assert gemini_candidate.reason_code == "excluded_by_local_only_policy"


def test_evaluate_run_options_detects_revision_mismatch_and_missing_local_model() -> None:
    mismatch = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:expected",
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:actual"},
    )
    assert mismatch.effective_status == "incompatible"
    assert mismatch.effective_reason_code == "local_model_revision_mismatch"
    assert mismatch.effective_target is None

    not_installed = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="ollama", model="qwen3:8b"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={},
    )
    assert not_installed.effective_status == "unavailable"
    assert not_installed.effective_reason_code == "local_model_not_installed"


def test_evaluate_run_options_pending_override_wins_without_mutating_preferences() -> None:
    prefs = _prefs(WorkspaceRunExecutionConfig(mode="automatic", automatic_policy="local_only"))
    pending = _pending(
        WorkspaceRunExecutionConfig(
            mode="manual",
            automatic_policy="local_only",
            manual_target=WorkspaceRunTarget(
                provider="ollama", model="qwen3:8b", required_revision="sha256:111"
            ),
        ),
        revision=3,
    )
    response = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=prefs,
        pending_settings=pending,
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:111",
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b:latest": "sha256:111"},
    )

    assert response.has_pending_override is True
    assert response.effective_execution.mode == "manual"
    assert response.preferences.execution.mode == "automatic"
    assert response.pending_settings.revision == 3
    assert response.effective_status == "ready"
    assert response.effective_target == WorkspaceRunTarget(
        provider="ollama", model="qwen3:8b", required_revision="sha256:111"
    )


def test_evaluate_run_options_never_substitutes_remembered_stale_model_or_revision() -> None:
    stale_model_prefs = _prefs(
        WorkspaceRunExecutionConfig(
            mode="manual",
            manual_target=WorkspaceRunTarget(
                provider="ollama", model="old-model:7b", required_revision="sha256:old"
            ),
        )
    )
    missing_response = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=stale_model_prefs,
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:new",
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:new"},
    )
    assert missing_response.effective_status == "unavailable"
    assert missing_response.effective_reason_code == "remembered_model_unavailable"
    assert missing_response.effective_target is None
    assert any(
        c.provider == "ollama" and c.model == "old-model:7b" and c.status == "unavailable"
        for c in missing_response.candidates
    )

    installed_non_configured_prefs = _prefs(
        WorkspaceRunExecutionConfig(
            mode="manual",
            manual_target=WorkspaceRunTarget(provider="ollama", model="bge-m3:latest"),
        )
    )
    incompat_response = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=installed_non_configured_prefs,
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:new",
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:new", "bge-m3:latest": "sha256:embed"},
    )
    assert incompat_response.effective_status == "incompatible"
    assert incompat_response.effective_reason_code == "unsupported_local_model"

    stale_rev_prefs = _prefs(
        WorkspaceRunExecutionConfig(
            mode="manual",
            manual_target=WorkspaceRunTarget(
                provider="ollama", model="qwen3:8b", required_revision="sha256:old"
            ),
        )
    )
    rev_response = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=stale_rev_prefs,
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:new"},
    )
    assert rev_response.effective_status == "incompatible"
    assert rev_response.effective_reason_code == "local_model_revision_mismatch"


def test_evaluate_run_options_cloud_modes_and_ollama_probe_failures() -> None:
    unreachable = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models=None,
        ollama_probe_error="Connection refused",
    )
    assert unreachable.effective_status == "unavailable"
    assert unreachable.effective_reason_code == "ollama_unreachable"
    assert unreachable.effective_reason == "Connection refused"

    non_local = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=False,
        installed_ollama_models=None,
    )
    assert non_local.effective_status == "unavailable"
    assert non_local.effective_reason_code == "ollama_origin_not_local"

    gated_fallback = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="automatic", automatic_policy="local_with_cloud_fallback"
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
    )
    assert gated_fallback.effective_status == "unavailable"
    assert gated_fallback.effective_reason_code == "cloud_fallback_disabled"

    manual_cloud_gated = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-2.5-flash"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
    )
    assert manual_cloud_gated.effective_status == "unavailable"
    assert manual_cloud_gated.effective_reason_code == "cloud_execution_disabled"

    manual_cloud_no_model = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-text"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model=None,
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
        supports_manual_cloud=True,
        cloud_credentials_configured=True,
    )
    assert manual_cloud_no_model.effective_status == "unavailable"
    assert manual_cloud_no_model.effective_reason_code == "cloud_model_not_configured"

    manual_cloud_no_creds = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-2.5-flash"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
        supports_manual_cloud=True,
        cloud_credentials_configured=False,
    )
    assert manual_cloud_no_creds.effective_status == "unavailable"
    assert manual_cloud_no_creds.effective_reason_code == "cloud_credentials_missing"

    manual_cloud_wrong_model = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-other"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
        supports_manual_cloud=True,
        supports_cloud_fallback=True,
        cloud_credentials_configured=True,
    )
    assert manual_cloud_wrong_model.effective_status == "incompatible"
    assert manual_cloud_wrong_model.effective_reason_code == "unsupported_cloud_model"
    assert manual_cloud_wrong_model.automatic_policies[1].status == "ready"

    manual_cloud_ready = evaluate_workspace_run_options(
        chat_id=CHAT_ID,
        preferences=_prefs(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-2.5-flash"),
            )
        ),
        pending_settings=_pending(),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        ollama_is_local=True,
        installed_ollama_models={"qwen3:8b": "sha256:1"},
        supports_manual_cloud=True,
        cloud_credentials_configured=True,
    )
    assert manual_cloud_ready.effective_status == "ready"
    assert manual_cloud_ready.effective_target == WorkspaceRunTarget(
        provider="gemini", model="gemini-2.5-flash"
    )


def test_validate_execution_for_save_enforces_policies_and_compatibility() -> None:
    validate_execution_for_save(
        WorkspaceRunExecutionConfig(),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:111",
        configured_cloud_model="gemini-2.5-flash",
        supports_manual_cloud=False,
        supports_cloud_fallback=False,
    )
    validate_execution_for_save(
        WorkspaceRunExecutionConfig(
            mode="manual",
            manual_target=WorkspaceRunTarget(
                provider="ollama", model="qwen3:8b", required_revision="sha256:111"
            ),
        ),
        configured_local_model="qwen3:8b",
        configured_local_revision="sha256:111",
        configured_cloud_model="gemini-2.5-flash",
        supports_manual_cloud=False,
        supports_cloud_fallback=False,
    )
    validate_execution_for_save(
        WorkspaceRunExecutionConfig(mode="automatic", automatic_policy="local_with_cloud_fallback"),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        supports_manual_cloud=True,
        supports_cloud_fallback=True,
    )
    validate_execution_for_save(
        WorkspaceRunExecutionConfig(
            mode="manual",
            manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-2.5-flash"),
        ),
        configured_local_model="qwen3:8b",
        configured_local_revision=None,
        configured_cloud_model="gemini-2.5-flash",
        supports_manual_cloud=True,
        supports_cloud_fallback=False,
    )

    with pytest.raises(WorkspaceRunConfigurationError) as exc_fallback:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="automatic", automatic_policy="local_with_cloud_fallback"
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision=None,
            configured_cloud_model="gemini-2.5-flash",
            supports_manual_cloud=False,
            supports_cloud_fallback=False,
        )
    assert exc_fallback.value.code == "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE"

    with pytest.raises(WorkspaceRunConfigurationError) as exc_cloud:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-2.5-flash"),
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision=None,
            configured_cloud_model="gemini-2.5-flash",
            supports_manual_cloud=False,
            supports_cloud_fallback=False,
        )
    assert exc_cloud.value.code == "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE"

    with pytest.raises(WorkspaceRunConfigurationError) as exc_cloud_unconfigured:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-text"),
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision=None,
            configured_cloud_model=None,
            supports_manual_cloud=True,
            supports_cloud_fallback=False,
        )
    assert exc_cloud_unconfigured.value.code == "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE"

    with pytest.raises(WorkspaceRunConfigurationError) as exc_cloud_model:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="gemini", model="gemini-other"),
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision=None,
            configured_cloud_model="gemini-2.5-flash",
            supports_manual_cloud=True,
            supports_cloud_fallback=False,
        )
    assert exc_cloud_model.value.code == "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE"

    with pytest.raises(WorkspaceRunConfigurationError) as exc_model:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(provider="ollama", model="bge-m3"),
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision=None,
            configured_cloud_model="gemini-2.5-flash",
            supports_manual_cloud=False,
            supports_cloud_fallback=False,
        )
    assert exc_model.value.code == "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE"

    with pytest.raises(WorkspaceRunConfigurationError) as exc_rev:
        validate_execution_for_save(
            WorkspaceRunExecutionConfig(
                mode="manual",
                manual_target=WorkspaceRunTarget(
                    provider="ollama", model="qwen3:8b", required_revision="sha256:wrong"
                ),
            ),
            configured_local_model="qwen3:8b",
            configured_local_revision="sha256:expected",
            configured_cloud_model="gemini-2.5-flash",
            supports_manual_cloud=False,
            supports_cloud_fallback=False,
        )
    assert exc_rev.value.code == "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE"
