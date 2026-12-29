from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr

import galaxy_frog.api.routes.workspace_chats as workspace_chats_route
from galaxy_frog.api.app import create_app
from galaxy_frog.api.routes.workspace import (
    get_verified_workspace_creator,
    get_workspace_repository,
)
from galaxy_frog.application import provider_registry
from galaxy_frog.config import Settings
from galaxy_frog.domain.workspace import Notebook, VerifiedWorkspaceIdentity
from galaxy_frog.domain.workspace_chat import WorkspaceChat, WorkspacePromptDraft
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceChatPreferences,
    WorkspacePendingRunSettings,
    WorkspacePreferenceConflict,
    WorkspaceRunExecutionConfig,
    WorkspaceRunSettingsConflict,
)

OWNER_ID = UUID("00000000-0000-4000-8000-000000000010")
NOTEBOOK_ID = UUID("00000000-0000-4000-8000-000000000020")
CHAT_ID = UUID("00000000-0000-4000-8000-000000000030")
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def _make_chat(
    *,
    preferences: WorkspaceRunExecutionConfig | None = None,
    pending: WorkspaceRunExecutionConfig | None = None,
) -> WorkspaceChat:
    return WorkspaceChat(
        chat_id=CHAT_ID,
        title="Notebook chat",
        has_draft=False,
        created_at=NOW,
        updated_at=NOW,
        draft=WorkspacePromptDraft(text="", revision=0),
        preferences=WorkspaceChatPreferences(
            execution=preferences or WorkspaceRunExecutionConfig(),
            revision=0,
            updated_at=NOW,
        ),
        pending_settings=WorkspacePendingRunSettings(execution=pending, revision=0),
    )


def _client_for(
    settings: Settings,
    chat_repo: object,
) -> httpx.AsyncClient:
    app = create_app(settings)
    identity = VerifiedWorkspaceIdentity(
        account_id=OWNER_ID,
        email="owner@example.com",
        token_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    repo = SimpleNamespace(
        session=SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock()),
        get_notebook=AsyncMock(
            return_value=Notebook(
                notebook_id=NOTEBOOK_ID,
                owner_id=OWNER_ID,
                title="Test notebook",
                created_at=NOW,
                updated_at=NOW,
            )
        ),
    )
    app.dependency_overrides[get_verified_workspace_creator] = lambda: identity
    app.dependency_overrides[get_workspace_repository] = lambda: repo
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    )


def _settings(*, ollama_base_url: str = "http://127.0.0.1:11434") -> Settings:
    return Settings(
        database_url=SecretStr("postgresql+asyncpg://user:pass@127.0.0.1:5432/db"),
        ollama_base_url=ollama_base_url,
        generation_model="qwen3:8b",
        generation_model_revision="sha256:local-1",
        gemini_generation_model="gemini-2.5-flash",
    )


@pytest.mark.asyncio
async def test_run_options_probes_local_ollama_handles_timeouts_and_rejects_non_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat = _make_chat()
    chat_repo = SimpleNamespace(
        notebook_id=NOTEBOOK_ID,
        session=SimpleNamespace(commit=AsyncMock()),
        get=AsyncMock(return_value=chat),
    )
    monkeypatch.setattr(
        workspace_chats_route, "WorkspaceChatRepository", Mock(return_value=chat_repo)
    )
    monkeypatch.setattr(
        workspace_chats_route, "load_notebook_source_candidates", AsyncMock(return_value=())
    )
    probe = AsyncMock(return_value={"qwen3:8b": "sha256:local-1", "bge-m3": "sha256:embed"})
    monkeypatch.setattr(workspace_chats_route, "inspect_ollama_models", probe)

    async with _client_for(_settings(), chat_repo) as client:
        res = await client.get(f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/run-options")
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        body = res.json()
        assert body["effective_status"] == "ready"
        assert body["capabilities"]["supports_response_options"] is False
        assert {c["model"]: c["status"] for c in body["candidates"]} == {
            "qwen3:8b": "ready",
            "bge-m3": "incompatible",
            "gemini-2.5-flash": "policy_excluded",
        }
        probe.assert_awaited_once_with("http://127.0.0.1:11434")

    probe_timeout = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(workspace_chats_route, "inspect_ollama_models", probe_timeout)
    async with _client_for(_settings(), chat_repo) as client:
        res = await client.get(f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/run-options")
        assert res.status_code == 200
        body = res.json()
        assert body["effective_status"] == "unavailable"
        assert body["effective_reason_code"] == "ollama_unreachable"

    # Real httpx.ConnectError through inspect_ollama_models reports ollama_unreachable (not local_model_not_installed)
    monkeypatch.setattr(
        workspace_chats_route,
        "inspect_ollama_models",
        provider_registry.inspect_ollama_models,
    )
    real_async_client = httpx.AsyncClient

    def _refused_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        if "transport" in kwargs:
            return real_async_client(*args, **kwargs)  # type: ignore[arg-type]

        def _fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        return real_async_client(
            transport=httpx.MockTransport(_fail),
            timeout=kwargs.get("timeout"),  # type: ignore[arg-type]
            trust_env=bool(kwargs.get("trust_env", False)),
        )

    with monkeypatch.context() as mp:
        mp.setattr(provider_registry.httpx, "AsyncClient", _refused_client)
        async with _client_for(_settings(), chat_repo) as client:
            res = await client.get(
                f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/run-options"
            )
            assert res.status_code == 200
            body = res.json()
            assert body["effective_status"] == "unavailable"
            assert body["effective_reason_code"] == "ollama_unreachable"

    async with _client_for(
        _settings(ollama_base_url="https://remote.example.com"), chat_repo
    ) as client:
        res = await client.get(f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/run-options")
        assert res.status_code == 200
        body = res.json()
        assert body["effective_status"] == "unavailable"
        assert body["effective_reason_code"] == "ollama_origin_not_local"


@pytest.mark.asyncio
async def test_pending_settings_and_preferences_validate_reject_and_report_conflicts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chat_repo = SimpleNamespace(
        session=SimpleNamespace(commit=AsyncMock()),
        save_pending_settings=AsyncMock(side_effect=WorkspaceRunSettingsConflict),
        save_preferences=AsyncMock(side_effect=WorkspacePreferenceConflict),
    )
    monkeypatch.setattr(
        workspace_chats_route, "WorkspaceChatRepository", Mock(return_value=chat_repo)
    )

    async with _client_for(_settings(), chat_repo) as client:
        # Clearing pending settings (execution=None) bypasses execution policy rejection and hits conflict cleanly
        clear_conflict = await client.put(
            f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/pending-settings",
            json={"execution": None, "expected_revision": 0},
        )
        assert clear_conflict.status_code == 409
        assert clear_conflict.json()["error"]["code"] == "WORKSPACE_RUN_SETTINGS_CONFLICT"

        pref_conflict = await client.put(
            f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/preferences",
            json={
                "execution": {
                    "mode": "automatic",
                    "automatic_policy": "local_only",
                    "manual_target": None,
                },
                "expected_revision": 0,
            },
        )
        assert pref_conflict.status_code == 409
        assert pref_conflict.json()["error"]["code"] == "WORKSPACE_PREFERENCE_CONFLICT"

        # Gated Gemini choice rejected before hitting DB
        gated_gemini = await client.put(
            f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/pending-settings",
            json={
                "execution": {
                    "mode": "manual",
                    "automatic_policy": "local_only",
                    "manual_target": {"provider": "gemini", "model": "gemini-2.5-flash"},
                },
                "expected_revision": 0,
            },
        )
        assert gated_gemini.status_code == 409
        assert gated_gemini.json()["error"]["code"] == "WORKSPACE_RUN_CONFIGURATION_UNAVAILABLE"

        # Incompatible non-configured Ollama model rejected before hitting DB
        bad_model = await client.put(
            f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/preferences",
            json={
                "execution": {
                    "mode": "manual",
                    "automatic_policy": "local_only",
                    "manual_target": {"provider": "ollama", "model": "bge-m3"},
                },
                "expected_revision": 0,
            },
        )
        assert bad_model.status_code == 409
        assert bad_model.json()["error"]["code"] == "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE"

    # Also test successful PUT pending_settings with execution != None
    saved_pending = WorkspacePendingRunSettings(
        execution=WorkspaceRunExecutionConfig(mode="automatic", automatic_policy="local_only"),
        revision=1,
    )
    chat_repo_ok = SimpleNamespace(
        session=SimpleNamespace(commit=AsyncMock()),
        save_pending_settings=AsyncMock(return_value=saved_pending),
    )
    monkeypatch.setattr(
        workspace_chats_route, "WorkspaceChatRepository", Mock(return_value=chat_repo_ok)
    )
    async with _client_for(_settings(), chat_repo_ok) as client:
        ok = await client.put(
            f"/v1/workspace/notebooks/{NOTEBOOK_ID}/chats/{CHAT_ID}/pending-settings",
            json={
                "execution": {
                    "mode": "automatic",
                    "automatic_policy": "local_only",
                    "manual_target": None,
                },
                "expected_revision": 0,
            },
        )
        assert ok.status_code == 200
        assert ok.json()["revision"] == 1
        chat_repo_ok.session.commit.assert_awaited_once()
