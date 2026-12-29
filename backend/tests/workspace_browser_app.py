"""Real workspace FastAPI and worker with synthetic Auth for the browser regression."""

import asyncio
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import FastAPI, Request, Response
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.test_workspace_auth import AUTH_URL, KEY, auth_settings

from galaxy_frog.adapters.workspace_auth import SupabaseIdentityVerifier
from galaxy_frog.api.app import create_app
from galaxy_frog.api.workspace_auth import get_workspace_identity_verifier
from galaxy_frog.db.workspace import WorkspaceNotebookRow
from galaxy_frog.db.workspace_text import WorkspaceTextSourceRow
from galaxy_frog.domain.workspace_gemini import WorkspaceGeminiReview, WorkspaceGeminiTerms
from galaxy_frog.entrypoints.workspace_chat_worker import run_workspace_chat_worker

database = os.environ["DATABASE_URL"]
if urlsplit(database).hostname not in {"localhost", "127.0.0.1", "::1"}:
    raise RuntimeError("The browser regression requires a disposable loopback database.")

settings = auth_settings(
    database_url=database,
    ollama_base_url=os.environ["WORKSPACE_BROWSER_OLLAMA"],
    generation_model="fixture-local:4b",
    generation_model_revision="fixture-digest",
    ingestion_poll_seconds=0.25,
)
browser_cloud = os.getenv("WORKSPACE_BROWSER_GEMINI") == "1"
browser_manual = os.getenv("WORKSPACE_BROWSER_MANUAL") == "1"
if browser_cloud:
    model = "gemini-3.5-flash-lite"
    project = "fixture-" + os.environ["WORKSPACE_BROWSER_ACCOUNT"].replace("-", "")[:20]
    key = "synthetic-browser-fixture"
    now = datetime.now(UTC)
    limits = {"requests_per_minute": 4, "requests_per_day": 10, "input_tokens_per_minute": 50_000}
    terms = WorkspaceGeminiTerms.model_validate(
        {
            "project_id": project,
            "model": model,
            "verified_until": now + timedelta(hours=1),
            "credentials_verified": True,
            "credential_sha256": sha256(key.encode()).hexdigest(),
            "private_content_permitted": True,
            "tier": "paid",
            "terms_effective": now.date(),
            "processing_and_retention": "Synthetic Gemini review for browser verification.",
            "pricing_effective": now.date(),
            "input_usd_per_million": "0.30",
            "output_usd_per_million": "2.50",
            "output_token_limit": 512,
            "account_limits": limits,
            "project_limits": limits,
        }
    )
    settings = settings.model_copy(
        update={
            "gemini_api_key": SecretStr(key),
            "gemini_project_id": project,
            "gemini_generation_model": model,
            "workspace_gemini_terms": terms,
        }
    )


async def fake_browser_gemini(review: WorkspaceGeminiReview) -> tuple[object, dict[str, int]]:
    assert browser_cloud
    quote = "Controlled glacier excerpt."
    if browser_manual:
        quote = review.prepared.passages[0].excerpt[:280].strip()
    else:
        assert quote in review.provider_input
        assert "Excluded glacier excerpt." not in review.provider_input
    return {
        "blocks": [
            {
                "text": "Reviewed browser answer.",
                "citations": [
                    {"reference": "E1", "quote": quote},
                ],
            }
        ]
    }, {"input_tokens": 50, "output_tokens": 12}


app = create_app(settings)
app_lifespan = app.router.lifespan_context
_drop_next_acknowledgement = not browser_manual


@app.delete("/_fixture/text/{notebook_id}/{source_id}/{version_id}")
async def erase_fixture_text(
    notebook_id: UUID, source_id: UUID, version_id: UUID, request: Request
) -> Response:
    if request.headers.get("authorization") != f"Bearer {os.environ['WORKSPACE_BROWSER_TOKEN']}":
        return Response(status_code=404)
    fixture_owner = UUID(os.environ["WORKSPACE_BROWSER_ACCOUNT"])
    notebook = select(WorkspaceNotebookRow.id).where(
        WorkspaceNotebookRow.id == notebook_id, WorkspaceNotebookRow.owner_id == fixture_owner
    )
    engine: AsyncEngine = request.app.state.database_engine
    async with async_sessionmaker(engine).begin() as session:
        erased = await session.scalar(
            delete(WorkspaceTextSourceRow)
            .where(
                WorkspaceTextSourceRow.id == source_id,
                WorkspaceTextSourceRow.version_id == version_id,
                WorkspaceTextSourceRow.notebook_id.in_(notebook),
            )
            .returning(WorkspaceTextSourceRow.id)
        )
    return Response(status_code=204 if erased is not None else 404)


@app.middleware("http")
async def drop_first_turn_acknowledgement(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    global _drop_next_acknowledgement
    response = await call_next(request)
    if (
        _drop_next_acknowledgement
        and request.method == "POST"
        and request.url.path.endswith("/turns")
        and response.status_code == 202
    ):
        _drop_next_acknowledgement = False
        return Response(status_code=202, headers={"Cache-Control": "no-store"})
    return response


@asynccontextmanager
async def browser_lifespan(application: FastAPI) -> AsyncGenerator[None]:
    async with app_lifespan(application):
        engine: AsyncEngine = application.state.database_engine
        stop = asyncio.Event()
        worker = asyncio.create_task(
            run_workspace_chat_worker(
                settings,
                async_sessionmaker(engine),
                stop,
                gemini=fake_browser_gemini if browser_cloud else None,
            )
        )
        try:
            yield
        finally:
            stop.set()
            await worker


def synthetic_user(request: httpx.Request) -> httpx.Response:
    if request.headers.get("authorization") != f"Bearer {os.environ['WORKSPACE_BROWSER_TOKEN']}":
        return httpx.Response(401)
    return httpx.Response(
        200,
        json={
            "id": os.environ["WORKSPACE_BROWSER_ACCOUNT"],
            "email": "owner@example.com",
            "aud": "authenticated",
            "role": "authenticated",
            "email_confirmed_at": "2026-11-19T00:00:00Z",
            "is_anonymous": False,
        },
    )


async def verifier() -> AsyncGenerator[SupabaseIdentityVerifier]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(synthetic_user)) as client:
        yield SupabaseIdentityVerifier(client, url=AUTH_URL, publishable_key=KEY)


app.router.lifespan_context = browser_lifespan
app.dependency_overrides[get_workspace_identity_verifier] = verifier
