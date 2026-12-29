"""Behavior tests for the FastAPI application foundation."""

from typing import cast

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from galaxy_frog.adapters.dispatch.local import LocalJobDispatcher
from galaxy_frog.adapters.dispatch.qstash import QStashJobDispatcher, QStashSignatureVerifier
from galaxy_frog.adapters.video_sources.youtube import YouTubeSource
from galaxy_frog.api import app as app_module
from galaxy_frog.api.app import app, create_app
from galaxy_frog.config import Settings


@pytest.mark.asyncio
async def test_create_app_uses_validated_settings_without_database() -> None:
    application = create_app(Settings(app_env="development", database_url=None))

    assert application.title == "Galaxy Frog API"
    assert application.version == "0.1.0"
    assert application.debug is False
    assert application.state.database_engine is None
    assert isinstance(application.state.job_dispatcher, LocalJobDispatcher)
    assert application.state.dispatch_signature_verifier is None
    source = cast(YouTubeSource, application.state.video_sources[0])
    assert source.js_runtime == "node"

    async with application.router.lifespan_context(application):
        assert application.state.database_engine is None


@pytest.mark.asyncio
async def test_lifespan_owns_and_disposes_database_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class DisposableEngine:
        disposed = False

        async def dispose(self) -> None:
            self.disposed = True

    fake_engine = DisposableEngine()

    def fake_create_database_engine(_settings: Settings) -> AsyncEngine:
        return cast(AsyncEngine, fake_engine)

    monkeypatch.setattr(
        app_module,
        "create_database_engine",
        fake_create_database_engine,
    )
    application = create_app(
        Settings(
            app_env="test",
            database_url=SecretStr(
                "postgresql+asyncpg://galaxy_frog:secret@localhost:5432/galaxy_frog"
            ),
        )
    )

    async with application.router.lifespan_context(application):
        assert application.state.database_engine is fake_engine

    assert fake_engine.disposed is True


@pytest.mark.asyncio
async def test_docs_and_openapi_are_available() -> None:
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        docs_response: Response = await client.get("/docs")
        schema_response: Response = await client.get("/openapi.json")

    assert docs_response.status_code == 200
    assert schema_response.status_code == 200

    schema = cast(dict[str, object], schema_response.json())
    info = cast(dict[str, object], schema["info"])

    assert info["title"] == "Galaxy Frog API"
    assert info["version"] == "0.1.0"
    paths = cast(dict[str, object], schema["paths"])
    assert set(paths) == {
        "/health/live",
        "/health/ready",
        "/v1/jobs/{job_id}",
        "/v1/jobs/{job_id}/cancel",
        "/v1/jobs/{job_id}/events",
        "/v1/jobs/{job_id}/retry",
        "/v1/provider-consents",
        "/v1/provider-consents/options",
        "/v1/provider-consents/{consent_id}",
        "/v1/provider-profiles",
        "/v1/provider-profiles/{profile_id}",
        "/v1/provider-runs/{operation}/{run_id}",
        "/v1/provider-runs/import/{run_id}/consent",
        "/v1/providers/capabilities",
        "/v1/providers/health",
        "/v1/artifacts/{artifact_id}/regenerate",
        "/v1/videos/import",
        "/v1/videos/{video_id}/artifact-runs/{run_id}",
        "/v1/videos/{video_id}/artifacts",
        "/v1/videos/{video_id}/artifacts/{artifact_id}",
        "/v1/videos/{video_id}/artifacts/{artifact_id}/export",
        "/v1/videos/{video_id}/chapters",
        "/v1/videos/{video_id}",
        "/v1/videos/{video_id}/explain-moment",
        "/v1/videos/{video_id}/frames/{sequence}/image",
        "/v1/videos/{video_id}/questions",
        "/v1/videos/{video_id}/search",
        "/v1/videos/{video_id}/retrieval-traces/{trace_id}",
        "/v1/videos/{video_id}/transcript",
        "/v1/workspace/status",
        "/v1/workspace/session",
        "/v1/workspace/notebooks",
        "/v1/workspace/notebooks/{notebook_id}",
        "/v1/workspace/notebooks/{notebook_id}/chats",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/draft",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/pending-settings",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/preferences",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/run-options",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/gemini-review",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/turns",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/runs/{run_id}",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/runs/{run_id}/stop",
        "/v1/workspace/notebooks/{notebook_id}/chats/{chat_id}/runs/{run_id}/retry",
        "/v1/workspace/notebooks/{notebook_id}/search",
        "/v1/workspace/notebooks/{notebook_id}/answers",
        "/v1/workspace/notebooks/{notebook_id}/semantic-index",
        "/v1/workspace/notebooks/{notebook_id}/semantic-search",
        "/v1/workspace/notebooks/{notebook_id}/semantic-cloud-preview",
        "/v1/workspace/notebooks/{notebook_id}/semantic-cloud-confirm",
        "/v1/workspace/notebooks/{notebook_id}/text-sources",
        "/v1/workspace/notebooks/{notebook_id}/text-sources/{source_id}/versions/{version_id}",
        "/v1/workspace/notebooks/{notebook_id}/documents",
        "/v1/workspace/notebooks/{notebook_id}/documents/{source_id}/versions/{version_id}/sections/{section_number}",
        "/v1/workspace/notebooks/{notebook_id}/documents/{source_id}/versions/{version_id}/pages/{page_number}/image",
        "/v1/workspace/notebooks/{notebook_id}/documents/{source_id}/versions/{version_id}/pages/{page_number}/ocr",
        "/v1/workspace/notebooks/{notebook_id}/sources",
        "/v1/workspace/notebooks/{notebook_id}/sources/{video_id}/transcript",
        "/v1/workspace/notebooks/{notebook_id}/sources/{video_id}/frames",
        "/v1/workspace/notebooks/{notebook_id}/sources/{video_id}/frames/{sequence}/image",
    }

    ready_path = cast(dict[str, object], paths["/health/ready"])
    ready_operation = cast(dict[str, object], ready_path["get"])
    ready_responses = cast(dict[str, object], ready_operation["responses"])
    unavailable_response = cast(dict[str, object], ready_responses["503"])
    unavailable_content = cast(dict[str, object], unavailable_response["content"])
    unavailable_json = cast(dict[str, object], unavailable_content["application/json"])
    unavailable_schema = cast(dict[str, object], unavailable_json["schema"])

    assert unavailable_schema["$ref"] == "#/components/schemas/ErrorResponse"


def test_create_app_selects_qstash_only_when_explicitly_configured() -> None:
    application = create_app(
        Settings(
            job_dispatcher="qstash",
            qstash_token=SecretStr("token"),
            qstash_callback_url="https://frog.example/internal/qstash/dispatch",
            qstash_current_signing_key=SecretStr("current"),
            qstash_next_signing_key=SecretStr("next"),
        )
    )

    assert isinstance(application.state.job_dispatcher, QStashJobDispatcher)
    assert isinstance(application.state.dispatch_signature_verifier, QStashSignatureVerifier)
