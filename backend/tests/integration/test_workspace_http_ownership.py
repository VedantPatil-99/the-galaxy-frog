"""Synthetic Auth plus real PostgreSQL proves private workspace HTTP isolation."""

import asyncio
import logging
import os
from base64 import urlsafe_b64encode
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from tests.test_workspace_auth import AUTH_URL, KEY, auth_settings
from tests.test_workspace_documents import sample_pdf

from galaxy_frog.adapters.workspace_auth import SupabaseIdentityVerifier
from galaxy_frog.adapters.workspace_documents import (
    DocumentProcessingTimeout,
    DocumentProcessingUnavailable,
    WorkspaceDocumentProcessor,
)
from galaxy_frog.api.app import create_app
from galaxy_frog.api.routes import workspace
from galaxy_frog.api.workspace_auth import get_workspace_identity_verifier
from galaxy_frog.config import Settings
from galaxy_frog.db import workspace_page_ocr
from galaxy_frog.db.engine import create_database_engine
from galaxy_frog.db.workspace import WorkspaceAccountRow, WorkspaceNotebookRow
from galaxy_frog.db.workspace_documents import WorkspaceDocumentRepository, WorkspaceDocumentRow
from galaxy_frog.db.workspace_page_ocr import WorkspacePageOCRRow
from galaxy_frog.db.workspace_runs import WorkspaceChatRunRow, WorkspaceChatTurnRow
from galaxy_frog.db.workspace_text import WorkspaceTextSourceRow
from galaxy_frog.domain.workspace import NotebookNotFound
from galaxy_frog.domain.workspace_documents import (
    DocumentNotFound,
    DocumentStorageUnavailable,
    ParsedDocument,
    StoredDocumentSection,
)
from galaxy_frog.domain.workspace_ocr import (
    PageOCRFailed,
    PageOCROutcomeUnknown,
    PageOCRResult,
    WorkspacePageOCRProvider,
)
from galaxy_frog.domain.workspace_run import WorkspaceTurnSubmit

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1", reason="requires migrated PostgreSQL"
)

_fixture_expiry = int((datetime.now(UTC) + timedelta(hours=12)).timestamp())
_fixture_claims = urlsafe_b64encode(f'{{"exp":{_fixture_expiry}}}'.encode()).decode().rstrip("=")
_DURABLE_BEARER = f"eyJhbGciOiJIUzI1NiJ9.{_fixture_claims}.fixture"
_DURABLE_OWNER = {"authorization": f"Bearer {_DURABLE_BEARER}"}


@pytest_asyncio.fixture
async def workspace_http(
    tmp_path: Path,
) -> AsyncGenerator[tuple[httpx.AsyncClient, dict[str, UUID]]]:
    owners = {"owner-token": uuid4(), "other-token": uuid4()}
    application = create_app(
        auth_settings(
            database_url=Settings().database_url,
            workspace_creator_emails=["owner@example.com", "other@example.com"],
            workspace_document_root=tmp_path / "document-store",
        )
    )

    def authenticated_user(request: httpx.Request) -> httpx.Response:
        token = request.headers["authorization"].removeprefix("Bearer ")
        if token == _DURABLE_BEARER:
            token = "owner-token"
        account = owners.get("owner-token" if token == "former-owner-token" else token)
        if account is None:
            return httpx.Response(401, json={"message": "Invalid session"})
        email = {
            "owner-token": "owner@example.com",
            "other-token": "other@example.com",
            "former-owner-token": "former@example.com",
        }[token]
        return httpx.Response(
            200,
            json={
                "id": str(account),
                "email": email,
                "aud": "authenticated",
                "role": "authenticated",
                "email_confirmed_at": "2026-11-19T00:00:00Z",
                "is_anonymous": False,
            },
        )

    async def verifier() -> AsyncGenerator[SupabaseIdentityVerifier]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(authenticated_user)) as auth:
            yield SupabaseIdentityVerifier(auth, url=AUTH_URL, publishable_key=KEY)

    application.dependency_overrides[get_workspace_identity_verifier] = verifier
    async with application.router.lifespan_context(application):
        engine: AsyncEngine = application.state.database_engine
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application), base_url="http://test"
            ) as client:
                yield client, owners
        finally:
            async with async_sessionmaker(engine)() as session:
                notebook_ids = select(WorkspaceNotebookRow.id).where(
                    WorkspaceNotebookRow.owner_id.in_(owners.values())
                )
                await session.execute(
                    delete(WorkspacePageOCRRow).where(
                        WorkspacePageOCRRow.version_id.in_(
                            select(WorkspaceDocumentRow.version_id).where(
                                WorkspaceDocumentRow.notebook_id.in_(notebook_ids)
                            )
                        )
                    )
                )
                await session.execute(
                    delete(WorkspaceDocumentRow).where(
                        WorkspaceDocumentRow.notebook_id.in_(notebook_ids)
                    )
                )
                await session.execute(
                    delete(WorkspaceTextSourceRow).where(
                        WorkspaceTextSourceRow.notebook_id.in_(notebook_ids)
                    )
                )
                await session.execute(
                    delete(WorkspaceNotebookRow).where(
                        WorkspaceNotebookRow.owner_id.in_(owners.values())
                    )
                )
                await session.execute(
                    delete(WorkspaceAccountRow).where(WorkspaceAccountRow.id.in_(owners.values()))
                )
                await session.commit()


@pytest.mark.asyncio
async def test_stop_is_idempotent_and_keeps_the_newer_draft(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    accepted = await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)
    run_path = f"{path}/runs/{accepted.json()['run']['run_id']}"
    newer = await client.put(
        f"{path}/draft", headers=_DURABLE_OWNER, json={"text": "My next question", "revision": 2}
    )
    stopped = await client.post(f"{run_path}/stop", headers=_DURABLE_OWNER)
    assert stopped.status_code == 200, stopped.text
    result = stopped.json()["run"]
    assert result["status"] == "stopped"
    assert result["execution"]["possible_dispatch_at"] is None
    assert result["revision"] > accepted.json()["run"]["revision"]
    assert result["answer"] is None and result["evidence"] is None
    assert (await client.post(f"{run_path}/stop", headers=_DURABLE_OWNER)).json() == stopped.json()
    assert (await client.get(run_path, headers=_DURABLE_OWNER)).json() == stopped.json()
    assert (await client.get(f"{path}/turns", headers=_DURABLE_OWNER)).json()["turns"] == [
        stopped.json()
    ]
    assert (await client.get(path, headers=_DURABLE_OWNER)).json()["draft"] == newer.json()
    other = {"authorization": "Bearer other-token"}
    assert (await client.post(f"{run_path}/stop", headers=other)).status_code == 404
    assert (await client.get(run_path, headers=other)).status_code == 404
    wrong_notebook, _ = await _grounded_chat(client, _DURABLE_OWNER)
    wrong_scope = f"{wrong_notebook.split('/chats/')[0]}/chats/{run_path.split('/chats/')[1]}"
    assert (await client.post(f"{wrong_scope}/stop", headers=_DURABLE_OWNER)).status_code == 404
    assert (await client.get(wrong_scope, headers=_DURABLE_OWNER)).status_code == 404


@pytest.mark.asyncio
async def test_explicit_retry_is_linked_and_does_not_write_the_current_draft(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    path, intent = await _grounded_chat(client, _DURABLE_OWNER)
    accepted = (await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=intent)).json()
    original = accepted["run"]["run_id"]
    run_path = f"{path}/runs/{original}"
    retry = {"submission_key": str(uuid4())}
    premature = await client.post(f"{run_path}/retry", headers=_DURABLE_OWNER, json=retry)
    assert (premature.status_code, premature.json()["error"]["code"]) == (
        409,
        "WORKSPACE_RUN_NOT_RETRYABLE",
    )
    await client.post(f"{run_path}/stop", headers=_DURABLE_OWNER)
    changed_intent = await client.post(
        f"{run_path}/retry",
        headers=_DURABLE_OWNER,
        json={"submission_key": intent["submission_key"]},
    )
    assert (changed_intent.status_code, changed_intent.json()["error"]["code"]) == (
        409,
        "WORKSPACE_SUBMISSION_CONFLICT",
    )
    later = await client.put(
        f"{path}/draft", headers=_DURABLE_OWNER, json={"text": "Keep this draft", "revision": 2}
    )

    result = await client.post(f"{run_path}/retry", headers=_DURABLE_OWNER, json=retry)
    assert result.status_code == 202, result.text
    saved = result.json()
    assert (saved["run"]["status"], saved["run"]["retry_of_run_id"]) == ("queued", original)
    assert saved["run"]["run_id"] != original and saved["turn_id"] != accepted["turn_id"]
    assert saved["question"] == accepted["question"] and saved["passage"] == accepted["passage"]
    assert (
        await client.post(f"{run_path}/retry", headers=_DURABLE_OWNER, json=retry)
    ).json() == saved
    assert (await client.get(path, headers=_DURABLE_OWNER)).json()["draft"] == later.json()
    latest = (await client.get(f"{path}/turns?limit=1", headers=_DURABLE_OWNER)).json()
    assert latest == {"turns": [saved], "next_before": 2}
    earlier = (await client.get(f"{path}/turns?before=2&limit=1", headers=_DURABLE_OWNER)).json()
    assert earlier["next_before"] is None
    assert [turn["turn_id"] for turn in earlier["turns"]] == [accepted["turn_id"]]
    notebook_path = path.split("/chats/")[0]
    another_chat = await client.post(
        f"{notebook_path}/chats",
        headers=_DURABLE_OWNER,
        json={"chat_id": str(uuid4()), "title": "Another chat in this notebook"},
    )
    assert another_chat.status_code == 201, another_chat.text
    wrong_chat = f"{notebook_path}/chats/{another_chat.json()['chat_id']}"
    other = {"authorization": "Bearer other-token"}
    guessed_run = f"{path}/runs/{uuid4()}"
    assert (await client.get(guessed_run, headers=_DURABLE_OWNER)).status_code == 404
    assert (await client.post(f"{guessed_run}/stop", headers=_DURABLE_OWNER)).status_code == 404
    assert (
        await client.post(f"{guessed_run}/retry", headers=_DURABLE_OWNER, json=retry)
    ).status_code == 404
    assert (await client.post(f"{run_path}/retry", headers=other, json=retry)).status_code == 404
    assert (
        await client.get(f"{wrong_chat}/runs/{original}", headers=_DURABLE_OWNER)
    ).status_code == 404
    assert (
        await client.post(f"{wrong_chat}/runs/{original}/stop", headers=_DURABLE_OWNER)
    ).status_code == 404
    assert (
        await client.post(f"{wrong_chat}/runs/{original}/retry", headers=_DURABLE_OWNER, json=retry)
    ).status_code == 404
    await client.post(f"{path}/runs/{saved['run']['run_id']}/stop", headers=_DURABLE_OWNER)
    engine = create_database_engine(Settings())
    try:
        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                update(WorkspaceTextSourceRow)
                .where(WorkspaceTextSourceRow.id == UUID(accepted["passage"]["source_id"]))
                .values(text="Ice melts downhill.")
            )
    finally:
        await engine.dispose()
    mismatched = await client.post(
        f"{run_path}/retry", headers=_DURABLE_OWNER, json={"submission_key": str(uuid4())}
    )
    assert (mismatched.status_code, mismatched.json()["error"]["code"]) == (
        409,
        "WORKSPACE_EVIDENCE_SELECTION_STALE",
    )


@pytest.mark.asyncio
async def test_chat_submission_saves_a_queued_turn_and_clears_its_draft(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    owner = _DURABLE_OWNER
    path, body = await _grounded_chat(client, owner)

    notebook_path = path.split("/chats/")[0]
    pdf = await client.post(
        f"{notebook_path}/documents",
        params={"filename": "Unsupported.pdf"},
        headers={**owner, "content-type": "application/octet-stream"},
        content=sample_pdf(),
    )
    assert pdf.status_code == 200
    document = pdf.json()
    section = (
        await client.get(
            f"{notebook_path}/documents/{document['source_id']}/versions/{document['version_id']}/sections/1",
            headers=owner,
        )
    ).json()
    document_pin = {
        "source_id": document["source_id"],
        "version_id": document["version_id"],
        "block_id": section["blocks"][0]["block_id"],
    }

    passage = WorkspaceTurnSubmit.model_validate(body).passage
    assert passage is not None
    wrong_block = passage.model_dump(mode="json")
    wrong_block["block_id"] = str(uuid4())
    for payload, status, code in (
        (
            {**body, "question": "What happens after the glacier moves?"},
            422,
            "WORKSPACE_TEMPORAL_SCOPE_REQUIRED",
        ),
        ({**body, "passage": wrong_block}, 409, "WORKSPACE_EVIDENCE_SELECTION_STALE"),
        ({**body, "passage": document_pin}, 409, "WORKSPACE_EVIDENCE_SELECTION_STALE"),
        (
            {
                **body,
                "passage": {
                    "source_id": str(uuid4()),
                    "version_id": str(uuid4()),
                    "block_id": str(uuid4()),
                },
            },
            409,
            "WORKSPACE_EVIDENCE_SELECTION_STALE",
        ),
    ):
        denied = await client.post(f"{path}/turns", headers=owner, json=payload)
        assert (denied.status_code, denied.json()["error"]["code"]) == (status, code)
        assert "Water flows downhill." not in denied.text
    assert (
        await client.post(f"{path}/turns", headers=owner, json={**body, "question": " "})
    ).status_code == 422
    assert (
        await client.post(
            f"{path}/turns", headers={"authorization": "Bearer owner-token"}, json=body
        )
    ).status_code == 401
    accepted = await client.post(f"{path}/turns", headers=owner, json=body)
    assert accepted.status_code == 202, accepted.text
    turn = accepted.json()
    assert (turn["sequence"], turn["question"], turn["run"]["status"]) == (
        1,
        "What moves?",
        "queued",
    )
    assert turn["passage"] == body["passage"]
    assert turn["run"]["settings"]["provider"] == "ollama"
    assert accepted.headers["cache-control"] == "no-store"
    reopened = await client.get(f"{path}/turns", headers=owner)
    assert reopened.json()["turns"] == [turn]
    assert (await client.get(f"{path}/turns?before=1", headers=owner)).json() == {
        "turns": [],
        "next_before": None,
    }
    assert (await client.get(path, headers=owner)).json()["draft"] == {"text": "", "revision": 2}


async def _grounded_chat(
    client: httpx.AsyncClient, owner: dict[str, str]
) -> tuple[str, dict[str, object]]:
    notebook = await client.post(
        "/v1/workspace/notebooks", headers=owner, json={"title": "Glacier notebook"}
    )
    path = f"/v1/workspace/notebooks/{notebook.json()['notebook_id']}"
    source = (
        await client.post(
            f"{path}/text-sources",
            headers=owner,
            json={"title": "Field notes", "format": "plain", "text": "Ice flows downhill."},
        )
    ).json()
    chat_id = str(uuid4())
    assert (
        await client.post(
            f"{path}/chats", headers=owner, json={"chat_id": chat_id, "title": "Glaciers"}
        )
    ).status_code == 201
    chat = f"{path}/chats/{chat_id}"
    assert (
        await client.put(
            f"{chat}/draft", headers=owner, json={"text": "What moves?", "revision": 0}
        )
    ).json() == {"text": "What moves?", "revision": 1}
    return chat, {
        "submission_key": str(uuid4()),
        "question": "What moves?",
        "draft_revision": 1,
        "passage": {
            "source_id": source["source_id"],
            "version_id": source["version_id"],
            "block_id": source["blocks"][0]["block_id"],
        },
    }


@pytest.mark.asyncio
async def test_chat_submission_replays_without_clearing_a_newer_draft(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    owner = _DURABLE_OWNER
    other = {"authorization": "Bearer other-token"}
    path, body = await _grounded_chat(client, owner)
    first, duplicate = await asyncio.gather(
        *(client.post(f"{path}/turns", headers=owner, json=body) for _ in range(2))
    )
    assert first.status_code == duplicate.status_code == 202
    assert first.json() == duplicate.json()
    draft = {"text": "A later question", "revision": 2}
    assert (await client.put(f"{path}/draft", headers=owner, json=draft)).status_code == 200
    replay = await client.post(f"{path}/turns", headers=owner, json=body)
    assert replay.json() == first.json()
    assert (await client.get(path, headers=owner)).json()["draft"] == {**draft, "revision": 3}
    for payload, error in (
        ({**body, "question": "Different question"}, "WORKSPACE_SUBMISSION_CONFLICT"),
        (
            {**body, "question": "What happens after the glacier moves?"},
            "WORKSPACE_SUBMISSION_CONFLICT",
        ),
        ({**body, "submission_key": str(uuid4())}, "WORKSPACE_DRAFT_CONFLICT"),
        (
            {
                **body,
                "submission_key": str(uuid4()),
                "question": draft["text"],
                "draft_revision": 3,
            },
            "WORKSPACE_RUN_ACTIVE",
        ),
    ):
        denied = await client.post(f"{path}/turns", headers=owner, json=payload)
        assert denied.status_code == 409 and denied.json()["error"]["code"] == error
    assert (await client.post(f"{path}/turns", headers=other, json=body)).status_code == 404
    assert (await client.get(f"{path}/turns", headers=other)).status_code == 404
    assert (await client.get(f"{path}/turns", headers=owner)).json()["turns"] == [first.json()]
    another, _ = await _grounded_chat(client, owner)
    crossed = f"{another.rsplit('/', 1)[0]}/{path.rsplit('/', 1)[-1]}/turns"
    assert (await client.get(crossed, headers=owner)).status_code == 404
    assert (await client.post(crossed, headers=owner, json=body)).status_code == 404


@pytest.mark.asyncio
async def test_notebook_ownership_change_cannot_reveal_an_existing_run_on_replay(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, owners = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    accepted = await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)
    historical = accepted.json()["run"]
    assert accepted.status_code == 202
    run_path = f"{path}/runs/{historical['run_id']}"
    other = {"authorization": "Bearer other-token"}
    assert (await client.get("/v1/workspace/session", headers=other)).status_code == 200
    engine = create_database_engine(Settings())
    try:
        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                update(WorkspaceNotebookRow)
                .where(WorkspaceNotebookRow.id == UUID(path.split("/")[4]))
                .values(owner_id=owners["other-token"])
            )
    finally:
        await engine.dispose()
    assert (await client.get(f"{path}/turns", headers=other)).json()["turns"] == []
    assert (await client.get(f"{path}/turns", headers=_DURABLE_OWNER)).status_code == 404
    assert (await client.get(run_path, headers=other)).status_code == 404
    assert (await client.get(run_path, headers=_DURABLE_OWNER)).status_code == 404
    assert (await client.post(f"{path}/turns", headers=other, json=body)).status_code == 404
    restored_notebook = create_database_engine(Settings())
    try:
        async with async_sessionmaker(restored_notebook).begin() as session:
            await session.execute(
                update(WorkspaceNotebookRow)
                .where(WorkspaceNotebookRow.id == UUID(path.split("/")[4]))
                .values(owner_id=owners["owner-token"])
            )
    finally:
        await restored_notebook.dispose()
    restored = await client.get(run_path, headers=_DURABLE_OWNER)
    withdrawn = restored.json()["run"]
    assert (withdrawn["status"], withdrawn["failure"]) == ("failed", "access_changed")
    assert withdrawn["revision"] == historical["revision"] + 1
    assert withdrawn["execution"]["possible_dispatch_at"] is None
    assert withdrawn["answer"] is None and withdrawn["evidence"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "interruption",
    [
        "none",
        "uncited",
        "removed",
        "before_dispatch",
        "lease_lost",
        "crash",
        "source_lost",
        "after_response",
        "access_lost",
        "stop",
    ],
)
async def test_chat_worker_saves_one_validated_answer_while_the_provider_is_outside_the_transaction(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    interruption: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    caplog.set_level(logging.INFO)
    owner = _DURABLE_OWNER
    path, body = await _grounded_chat(client, owner)
    queued = (await client.post(f"{path}/turns", headers=owner, json=body)).json()
    entered, release = asyncio.Event(), asyncio.Event()
    settings = auth_settings(
        database_url=Settings().database_url, workspace_creator_emails=["owner@example.com"]
    )
    answer = '{"blocks":[{"text":"Ice moves downhill.","citations":[{"reference":"E1","quote":"Ice flows downhill."}]}]}'
    if interruption == "uncited":
        answer = '{"blocks":[]}'
    first_probe = True
    dispatches = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal dispatches
        dispatches += 1
        assert request.url.path == "/api/generate"
        assert b"Ice flows downhill." in request.content
        if interruption not in {"after_response", "access_lost"}:
            entered.set()
            await release.wait()
        return httpx.Response(
            200, json={"model": settings.generation_model, "done": True, "response": answer}
        )

    async def installed(_origin: str) -> dict[str, str]:
        nonlocal first_probe
        should_hold = (interruption == "before_dispatch" and first_probe) or (
            interruption in {"after_response", "access_lost"} and not first_probe
        )
        if should_hold:
            entered.set()
            await release.wait()
        if first_probe:
            first_probe = False
        return {settings.generation_model: "test-model-digest"}

    engine = create_database_engine(settings)
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            worker = WorkspaceChatWorker(settings, async_sessionmaker(engine), provider, installed)
            replacement = WorkspaceChatWorker(
                settings, async_sessionmaker(engine), provider, installed
            )
            execution = asyncio.create_task(worker.run_once())
            try:
                await asyncio.wait_for(entered.wait(), timeout=5)
                running = await client.get(f"{path}/turns", headers=owner)
                active_run = running.json()["turns"][0]["run"]
                assert active_run["status"] == (
                    "preparing" if interruption == "before_dispatch" else "running"
                )
                assert (active_run["execution"]["possible_dispatch_at"] is None) == (
                    interruption == "before_dispatch"
                )
                assert not await replacement.run_once()
                newer_draft = await client.put(
                    f"{path}/draft", headers=owner, json={"text": "Next question", "revision": 2}
                )
                assert newer_draft.status_code == 200
                if interruption == "crash":
                    execution.cancel()
                    with suppress(asyncio.CancelledError):
                        await execution
                if interruption in {"lease_lost", "crash", "before_dispatch"}:
                    async with async_sessionmaker(engine).begin() as session:
                        await session.execute(
                            update(WorkspaceChatRunRow)
                            .where(WorkspaceChatRunRow.id == UUID(queued["run"]["run_id"]))
                            .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
                        )
                    if interruption in {"lease_lost", "crash"}:
                        assert not await replacement.run_once()
                if interruption in {"source_lost", "after_response", "access_lost"}:
                    source_id = UUID(queued["passage"]["source_id"])
                    if interruption == "access_lost":
                        destination = await client.post(
                            "/v1/workspace/notebooks",
                            headers=owner,
                            json={"title": "New notebook scope"},
                        )
                        assert destination.status_code == 201
                        revoke = (
                            update(WorkspaceTextSourceRow)
                            .where(WorkspaceTextSourceRow.id == source_id)
                            .values(notebook_id=UUID(destination.json()["notebook_id"]))
                        )
                    else:
                        revoke = delete(WorkspaceTextSourceRow).where(
                            WorkspaceTextSourceRow.id == source_id
                        )
                    async with async_sessionmaker(engine).begin() as session:
                        await session.execute(revoke)
                    withheld = (
                        await client.get(f"{path}/runs/{active_run['run_id']}", headers=owner)
                    ).json()["run"]
                    failure = (
                        "access_changed"
                        if interruption == "access_lost"
                        else "evidence_unavailable"
                    )
                    assert (withheld["status"], withheld["failure"]) == ("failed", failure)
                    assert withheld["revision"] == active_run["revision"] + 1
                    assert withheld["answer"] is None and withheld["evidence"] is None
                if interruption == "stop":
                    stopped = await client.post(
                        f"{path}/runs/{active_run['run_id']}/stop", headers=owner
                    )
                    assert stopped.json()["run"]["status"] == "stopped"
                    assert stopped.json()["run"]["execution"]["possible_dispatch_at"] is not None
            finally:
                release.set()
                with suppress(asyncio.CancelledError):
                    await execution
            if interruption == "before_dispatch":
                assert await replacement.run_once()
    finally:
        await engine.dispose()

    saved = (await client.get(f"{path}/turns", headers=owner)).json()["turns"][0]
    assert saved["turn_id"] == queued["turn_id"]
    assert saved["run"]["run_id"] == queued["run"]["run_id"]
    assert dispatches == 1
    if interruption in {
        "lease_lost",
        "crash",
        "source_lost",
        "after_response",
        "access_lost",
        "stop",
    }:
        result = saved["run"]
        expected = {
            "lease_lost": ("uncertain", "dispatch_unknown"),
            "crash": ("uncertain", "dispatch_unknown"),
            "source_lost": ("failed", "evidence_unavailable"),
            "after_response": ("failed", "evidence_unavailable"),
            "access_lost": ("failed", "access_changed"),
            "stop": ("stopped", None),
        }[interruption]
        assert (result["status"], result["failure"]) == expected
        assert result["answer"] is None and result["evidence"] is None
        return
    assert saved["run"]["status"] == "completed"
    completed_first = await client.post(f"{path}/runs/{saved['run']['run_id']}/stop", headers=owner)
    assert completed_first.json() == saved
    if interruption == "uncited":
        assert saved["run"]["answer"]["blocks"] == []
    else:
        assert saved["run"]["answer"]["blocks"][0]["citations"] == [
            {"reference": "E1", "quote": "Ice flows downhill."}
        ]
    evidence = saved["run"]["evidence"]
    assert (evidence["start_char"], evidence["end_char"], evidence["excerpt"]) == (
        0,
        19,
        "Ice flows downhill.",
    )
    assert evidence["source"]["version_id"] == saved["passage"]["version_id"]
    assert evidence["block_id"] == saved["passage"]["block_id"]
    assert (await client.get(path, headers=owner)).json()["draft"] == {
        "text": "Next question",
        "revision": 3,
    }
    notebook_path = path.split("/chats/")[0]
    pin = saved["passage"]
    source_path = f"{notebook_path}/text-sources/{pin['source_id']}/versions/{pin['version_id']}"
    if interruption == "none":
        replacement = await client.post(
            f"{notebook_path}/text-sources",
            headers=owner,
            json={"title": "Field notes", "format": "plain", "text": "The glacier retreated."},
        )
        assert replacement.status_code == 200
        replacement_source = replacement.json()
        assert replacement_source["version_id"] != pin["version_id"]
        for guessed_pin in (
            {**pin, "version_id": replacement_source["version_id"]},
            {**pin, "block_id": str(uuid4())},
        ):
            denied = await client.post(
                f"{path}/turns",
                headers=owner,
                json={
                    **body,
                    "submission_key": str(uuid4()),
                    "draft_revision": 3,
                    "question": "Next question",
                    "passage": guessed_pin,
                },
            )
            assert (denied.status_code, denied.json()["error"]["code"]) == (
                409,
                "WORKSPACE_EVIDENCE_SELECTION_STALE",
            )
        assert (
            await client.get(f"{path}/runs/{saved['run']['run_id']}", headers=owner)
        ).json() == saved
        wrong_notebook, _ = await _grounded_chat(client, owner)
        wrong_source_scope = source_path.replace(notebook_path, wrong_notebook.split("/chats/")[0])
        for scope, identity in (
            (source_path, {"authorization": "Bearer other-token"}),
            (wrong_source_scope, owner),
        ):
            denied = await client.get(scope, headers=identity)
            assert denied.status_code == 404
            assert "Ice flows downhill." not in denied.text
    if interruption == "removed":
        queued_before_removal = await client.post(
            f"{path}/turns",
            headers=owner,
            json={
                **body,
                "submission_key": str(uuid4()),
                "draft_revision": 3,
                "question": "Next question",
            },
        )
        assert queued_before_removal.status_code == 202
        assert (
            await client.put(
                f"{path}/draft", headers=owner, json={"text": "Next question", "revision": 4}
            )
        ).status_code == 200
        stopped_run_id = queued_before_removal.json()["run"]["run_id"]
        assert (
            await client.post(f"{path}/runs/{stopped_run_id}/stop", headers=owner)
        ).status_code == 200
        removed_source = create_database_engine(settings)
        try:
            async with async_sessionmaker(removed_source).begin() as session:
                await session.execute(
                    text(
                        "UPDATE workspace_text_sources SET removed_at = clock_timestamp() WHERE id = :id"
                    ),
                    {"id": UUID(pin["source_id"])},
                )
        finally:
            await removed_source.dispose()
        assert (await client.get(f"{notebook_path}/text-sources", headers=owner)).json()[
            "sources"
        ] == []
        assert (
            await client.post(f"{notebook_path}/search", headers=owner, json={"query": "downhill"})
        ).json()["hits"] == []
        semantic_status = (
            await client.get(f"{notebook_path}/semantic-index", headers=owner)
        ).json()
        assert (semantic_status["total"], semantic_status["indexed"]) == (0, 0)
        assert (await client.get(source_path, headers=owner)).json()[
            "text"
        ] == "Ice flows downhill."
        assert (await client.post(f"{path}/turns", headers=owner, json=body)).json() == saved
        retry_removed = await client.post(
            f"{path}/runs/{stopped_run_id}/retry",
            headers=owner,
            json={"submission_key": str(uuid4())},
        )
        assert (retry_removed.status_code, retry_removed.json()["error"]["code"]) == (
            409,
            "WORKSPACE_EVIDENCE_SELECTION_STALE",
        )
        denied = await client.post(
            f"{path}/turns",
            headers=owner,
            json={
                **body,
                "submission_key": str(uuid4()),
                "draft_revision": 5,
                "question": "Next question",
            },
        )
        assert (denied.status_code, denied.json()["error"]["code"]) == (
            409,
            "WORKSPACE_EVIDENCE_SELECTION_STALE",
        )
        repasted = await client.post(
            f"{notebook_path}/text-sources",
            headers=owner,
            json={"title": "Field notes", "format": "plain", "text": "Ice flows downhill."},
        )
        assert repasted.status_code == 200
        new_copy = repasted.json()
        assert new_copy["source_id"] != pin["source_id"]
        assert new_copy["version_id"] != pin["version_id"]
        assert (await client.get(f"{notebook_path}/text-sources", headers=owner)).json()["sources"][
            0
        ]["source_id"] == new_copy["source_id"]
        repasted_hits = (
            await client.post(f"{notebook_path}/search", headers=owner, json={"query": "downhill"})
        ).json()["hits"]
        assert [hit["source"]["source_id"] for hit in repasted_hits] == [new_copy["source_id"]]
        assert (await client.post(f"{path}/turns", headers=owner, json=body)).json() == saved
        return
    erased_test_source = create_database_engine(settings)
    try:
        async with async_sessionmaker(erased_test_source).begin() as session:
            await session.execute(
                delete(WorkspaceTextSourceRow).where(
                    WorkspaceTextSourceRow.id == UUID(saved["passage"]["source_id"])
                )
            )
    finally:
        await erased_test_source.dispose()
    run_path = f"{path}/runs/{saved['run']['run_id']}"
    direct = await client.get(run_path, headers=owner)
    assert direct.status_code == 200
    assert direct.headers["cache-control"] == "no-store"
    withdrawn = direct.json()["run"]
    assert (withdrawn["status"], withdrawn["failure"]) == ("failed", "evidence_unavailable")
    assert withdrawn["answer"] is None and withdrawn["evidence"] is None
    assert withdrawn["revision"] == saved["run"]["revision"] + 1
    assert withdrawn["execution"] == saved["run"]["execution"]
    history = await client.get(f"{path}/turns", headers=owner)
    assert history.json()["turns"] == [direct.json()]
    replay = await client.post(f"{path}/turns", headers=owner, json=body)
    assert (replay.status_code, replay.json()) == (202, direct.json())
    for scope, identity in (
        (source_path, owner),
        (source_path, {"authorization": "Bearer other-token"}),
        (source_path, {"authorization": "Bearer former-owner-token"}),
        (source_path.replace(pin["source_id"], str(uuid4())), owner),
    ):
        unavailable = await client.get(scope, headers=identity)
        assert unavailable.status_code in (403, 404)
        assert unavailable.headers["cache-control"] == "no-store"
        assert "Ice flows downhill." not in unavailable.text
    assert "Ice flows downhill." not in direct.text + history.text + replay.text
    for sensitive in ("What moves?", "Ice flows downhill.", "Ice moves downhill."):
        assert sensitive not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scenario", "status", "failure"),
    [
        ("unavailable", "failed", "model_unavailable"),
        ("revoked", "failed", "access_changed"),
        ("missing_auth", "failed", "access_changed"),
        ("missing", "failed", "evidence_unavailable"),
        ("forged", "failed", "answer_unverified"),
        ("forged_locator", "failed", "answer_unverified"),
        ("lost", "uncertain", "dispatch_unknown"),
        ("revision_changed", "failed", "model_unavailable"),
        ("probe_timeout", "failed", "model_unavailable"),
        ("model_changed", "failed", "model_unavailable"),
        ("revision_pin", "failed", "model_unavailable"),
        ("version_edited", "failed", "evidence_unavailable"),
        ("auth_expired_mid_run", "failed", "access_changed"),
    ],
)
async def test_chat_worker_surfaces_fail_closed_outcomes_without_replaying(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    scenario: str,
    status: str,
    failure: str,
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    owner = _DURABLE_OWNER
    path, body = await _grounded_chat(client, owner)
    accepted = await client.post(f"{path}/turns", headers=owner, json=body)
    assert accepted.status_code == 202
    run_id = UUID(accepted.json()["run"]["run_id"])
    pin = accepted.json()["passage"]
    settings = auth_settings(
        database_url=Settings().database_url,
        supabase_url=None if scenario == "missing_auth" else AUTH_URL,
        generation_model="different:4b"
        if scenario == "model_changed"
        else Settings().generation_model,
        generation_model_revision="required-digest" if scenario == "revision_pin" else None,
        workspace_creator_emails=["other@example.com"]
        if scenario == "revoked"
        else ["owner@example.com"],
    )
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine)
    dispatches = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal dispatches
        dispatches += 1
        if scenario == "lost":
            raise httpx.ReadTimeout(
                "Private transport diagnostics should never surface.", request=request
            )
        if scenario == "auth_expired_mid_run":
            async with sessions.begin() as session:
                await session.execute(
                    update(WorkspaceChatRunRow)
                    .where(WorkspaceChatRunRow.id == run_id)
                    .values(authorization_expires_at=datetime.now(UTC) - timedelta(seconds=1))
                )
        reference = "E2" if scenario == "forged_locator" else "E1"
        quote = (
            "Ice flows downhill."
            if scenario in {"revision_changed", "forged_locator", "auth_expired_mid_run"}
            else "forged quote"
        )
        return httpx.Response(
            200,
            json={
                "model": settings.generation_model,
                "done": True,
                "response": f'{{"blocks":[{{"text":"Ice moves down.","citations":[{{"reference":"{reference}","quote":"{quote}"}}]}}]}}',
            },
        )

    async def installed(_origin: str) -> dict[str, str]:
        if scenario == "probe_timeout":
            raise TimeoutError
        if scenario == "unavailable":
            return {}
        digest = "different" if scenario == "revision_changed" and dispatches else "fixture-digest"
        return {settings.generation_model: digest}

    try:
        if scenario == "missing":
            async with sessions.begin() as session:
                await session.execute(
                    delete(WorkspaceTextSourceRow).where(
                        WorkspaceTextSourceRow.id == UUID(pin["source_id"])
                    )
                )
        if scenario == "version_edited":
            async with sessions.begin() as session:
                await session.execute(
                    update(WorkspaceTextSourceRow)
                    .where(WorkspaceTextSourceRow.id == UUID(pin["source_id"]))
                    .values(text="Ice melts downhill.")
                )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            worker = WorkspaceChatWorker(settings, sessions, provider, installed)
            assert await worker.run_once() is (scenario != "missing")
            assert not await worker.run_once()
    finally:
        await engine.dispose()

    reopened = await client.get(f"{path}/turns", headers=owner)
    outcome = reopened.json()["turns"][0]["run"]
    assert (outcome["status"], outcome["failure"]) == (status, failure)
    assert outcome["answer"] is None and outcome["evidence"] is None
    if scenario == "missing":
        assert outcome["execution"] == {"claims": 0, "possible_dispatch_at": None, "attempts": []}
        assert outcome["revision"] == accepted.json()["run"]["revision"] + 1
    assert "Private transport diagnostics" not in reopened.text
    assert dispatches == int(
        scenario in {"lost", "forged", "forged_locator", "revision_changed", "auth_expired_mid_run"}
    )
    replay = await client.post(f"{path}/turns", headers=owner, json=body)
    assert replay.json()["run"] == outcome


@pytest.mark.asyncio
async def test_completed_run_readback_bounds_excerpts_and_fails_closed_on_tampered_evidence(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    owner = _DURABLE_OWNER
    notebook = await client.post(
        "/v1/workspace/notebooks", headers=owner, json={"title": "Bounded evidence"}
    )
    notebook_path = f"/v1/workspace/notebooks/{notebook.json()['notebook_id']}"
    prefix = "Ice flows downhill. "
    unseen_tail = "unseen trailing content"
    long_text = prefix + ("a" * (1_200 - len(prefix))) + f" {unseen_tail}"
    pasted = (
        await client.post(
            f"{notebook_path}/text-sources",
            headers=owner,
            json={"title": "Long notes", "format": "plain", "text": long_text},
        )
    ).json()
    chat_id = str(uuid4())
    assert (
        await client.post(
            f"{notebook_path}/chats", headers=owner, json={"chat_id": chat_id, "title": "Q"}
        )
    ).status_code == 201
    chat_path = f"{notebook_path}/chats/{chat_id}"
    assert (
        await client.put(
            f"{chat_path}/draft", headers=owner, json={"text": "What moves?", "revision": 0}
        )
    ).status_code == 200
    created_turn = await client.post(
        f"{chat_path}/turns",
        headers=owner,
        json={
            "submission_key": str(uuid4()),
            "question": "What moves?",
            "draft_revision": 1,
            "passage": {
                "source_id": pasted["source_id"],
                "version_id": pasted["version_id"],
                "block_id": pasted["blocks"][0]["block_id"],
            },
        },
    )
    assert created_turn.status_code == 202, created_turn.text
    turn = created_turn.json()
    settings = auth_settings(
        database_url=Settings().database_url, workspace_creator_emails=["owner@example.com"]
    )
    engine = create_database_engine(settings)

    def respond(request: httpx.Request) -> httpx.Response:
        assert unseen_tail.encode() not in request.content
        return httpx.Response(
            200,
            json={
                "model": settings.generation_model,
                "done": True,
                "response": '{"blocks":[{"text":"Ice moves down.","citations":[{"reference":"E1","quote":"Ice flows downhill."}]}]}',
            },
        )

    async def installed(_origin: str) -> dict[str, str]:
        return {settings.generation_model: "fixture-digest"}

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            worker = WorkspaceChatWorker(settings, async_sessionmaker(engine), provider, installed)
            assert await worker.run_once()

        run_path = f"{chat_path}/runs/{turn['run']['run_id']}"
        completed = (await client.get(run_path, headers=owner)).json()["run"]
        assert (
            completed["status"],
            completed["evidence"]["start_char"],
            completed["evidence"]["end_char"],
        ) == ("completed", 0, 1_200)
        assert unseen_tail not in completed["evidence"]["excerpt"]

        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                update(WorkspaceTextSourceRow)
                .where(WorkspaceTextSourceRow.id == UUID(pasted["source_id"]))
                .values(text="Tampered private text.")
            )
        tampered = (await client.get(run_path, headers=owner)).json()["run"]
        assert (tampered["status"], tampered["failure"]) == ("failed", "evidence_unavailable")
        assert tampered["answer"] is None and tampered["evidence"] is None

        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                update(WorkspaceChatTurnRow)
                .where(WorkspaceChatTurnRow.id == UUID(turn["turn_id"]))
                .values(
                    pin={
                        "source_id": pasted["source_id"],
                        "version_id": pasted["version_id"],
                        "block_id": str(uuid4()),
                    }
                )
            )
        missing_pin = (await client.get(run_path, headers=owner)).json()["run"]
        assert (missing_pin["status"], missing_pin["failure"]) == ("failed", "evidence_unavailable")
        assert missing_pin["answer"] is None and missing_pin["evidence"] is None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_worker_renews_live_dispatch_and_observes_stop_on_its_heartbeat(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    accepted = (await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)).json()
    run_id = accepted["run"]["run_id"]
    run_path = f"{path}/runs/{run_id}"
    settings = auth_settings(database_url=Settings().database_url)
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine)
    entered, canceled = asyncio.Event(), asyncio.Event()
    requests = 0

    async def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        entered.set()
        try:
            await asyncio.Future[None]()
        finally:
            canceled.set()
        pytest.fail("Stopped worker unexpectedly resumed")

    async def installed(_origin: str) -> dict[str, str]:
        return {settings.generation_model: "fixture"}

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            first = WorkspaceChatWorker(
                settings, sessions, provider, installed, heartbeat_seconds=0.03
            )
            second = WorkspaceChatWorker(settings, sessions, provider, installed)
            execution = asyncio.create_task(first.run_once())
            try:
                await asyncio.wait_for(entered.wait(), timeout=5)
                # Shorten the initial lease to exercise actual renewal before a competing claim.
                async with sessions.begin() as session:
                    await session.execute(
                        update(WorkspaceChatRunRow)
                        .where(WorkspaceChatRunRow.id == UUID(run_id))
                        .values(lease_until=datetime.now(UTC) + timedelta(milliseconds=350))
                    )
                await asyncio.sleep(0.45)
                assert not await second.run_once()
                outcome = (await client.post(f"{run_path}/stop", headers=_DURABLE_OWNER)).json()[
                    "run"
                ]
                assert (
                    outcome["status"] == "stopped" and outcome["execution"]["possible_dispatch_at"]
                )
                await asyncio.wait_for(canceled.wait(), timeout=5)
                assert await asyncio.wait_for(execution, timeout=5)
            finally:
                if not execution.done():
                    execution.cancel()
                    await asyncio.gather(execution, return_exceptions=True)
            assert not await second.run_once()
    finally:
        await engine.dispose()
    assert requests == 1


@pytest.mark.asyncio
async def test_pre_dispatch_crashes_can_reclaim_a_run_only_a_bounded_number_of_times(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    accepted = (await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)).json()
    run_id = accepted["run"]["run_id"]
    run_path = f"{path}/runs/{run_id}"
    settings = auth_settings(database_url=Settings().database_url)
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine)
    entered = asyncio.Queue[None]()
    hold = asyncio.Event()

    def no_dispatch(_request: httpx.Request) -> httpx.Response:
        pytest.fail("A crashed preparation must not send the question")

    async def preparing(_origin: str) -> dict[str, str]:
        entered.put_nowait(None)
        await hold.wait()
        return {settings.generation_model: "fixture"}

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(no_dispatch)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            workers = [
                WorkspaceChatWorker(settings, sessions, provider, preparing) for _ in range(2)
            ]
            for claim_number in range(1, 4):
                worker = workers[claim_number % 2]
                execution = asyncio.create_task(worker.run_once())
                try:
                    await asyncio.wait_for(entered.get(), timeout=5)
                    current = (await client.get(run_path, headers=_DURABLE_OWNER)).json()["run"]
                    assert (current["status"], current["execution"]["claims"]) == (
                        "preparing",
                        claim_number,
                    )
                finally:
                    execution.cancel()
                    with suppress(asyncio.CancelledError):
                        await execution
                async with sessions.begin() as session:
                    await session.execute(
                        update(WorkspaceChatRunRow)
                        .where(WorkspaceChatRunRow.id == UUID(run_id))
                        .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
                    )
            assert not await workers[0].run_once()
    finally:
        await engine.dispose()
    reopened = (await client.get(run_path, headers=_DURABLE_OWNER)).json()["run"]
    assert (reopened["status"], reopened["failure"]) == ("failed", "recovery_exhausted")
    assert reopened["execution"] == {"claims": 3, "possible_dispatch_at": None, "attempts": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["prepare_lease", "publish_lease", "prepare_grant"])
async def test_evidence_lock_wait_cannot_outlive_the_dispatch_or_publication_fence(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]], scenario: str
) -> None:
    from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
    from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

    client, _ = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    turn = (await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)).json()
    run_id = UUID(turn["run"]["run_id"])
    source_id = UUID(turn["passage"]["source_id"])
    run_path = f"{path}/runs/{run_id}"
    settings = auth_settings(database_url=Settings().database_url)
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine)
    ready, advance = asyncio.Event(), asyncio.Event()
    publishing = scenario == "publish_lease"
    dispatches = 0

    async def probe(_origin: str) -> dict[str, str]:
        if not publishing:
            ready.set()
            await advance.wait()
        return {settings.generation_model: "fixture"}

    async def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal dispatches
        dispatches += 1
        ready.set()
        await advance.wait()
        return httpx.Response(
            200,
            json={
                "model": settings.generation_model,
                "done": True,
                "response": '{"blocks":[{"text":"Ice moves down.","citations":[{"reference":"E1","quote":"Ice flows downhill."}]}]}',
            },
        )

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            provider = OllamaGenerationProvider(
                base_url=settings.ollama_base_url, model=settings.generation_model, client=transport
            )
            first = WorkspaceChatWorker(settings, sessions, provider, probe, heartbeat_seconds=15)
            replacement = WorkspaceChatWorker(settings, sessions, provider, probe)
            execution = asyncio.create_task(first.run_once())
            try:
                await asyncio.wait_for(ready.wait(), timeout=5)
                async with sessions.begin() as blocker:
                    await blocker.execute(
                        select(WorkspaceTextSourceRow.id)
                        .where(WorkspaceTextSourceRow.id == source_id)
                        .with_for_update()
                    )
                    blocker_pid = (
                        await blocker.execute(text("SELECT pg_backend_pid()"))
                    ).scalar_one()
                    async with engine.connect() as observer:
                        field = (
                            WorkspaceChatRunRow.authorization_expires_at
                            if scenario == "prepare_grant"
                            else WorkspaceChatRunRow.lease_until
                        )
                        async with sessions.begin() as session:
                            deadline = (
                                await session.execute(
                                    update(WorkspaceChatRunRow)
                                    .where(WorkspaceChatRunRow.id == run_id)
                                    .values({field: func.clock_timestamp() + timedelta(seconds=5)})
                                    .returning(field)
                                )
                            ).scalar_one()
                        advance.set()
                        for _ in range(250):
                            waiting = await observer.execute(
                                text(
                                    "SELECT EXISTS (SELECT 1 FROM pg_locks "
                                    "WHERE NOT granted AND :blocker = ANY(pg_blocking_pids(pid)))"
                                ),
                                {"blocker": blocker_pid},
                            )
                            if waiting.scalar_one():
                                break
                            if execution.done():
                                await execution
                                pytest.fail("The worker finished before the source lock released")
                            await asyncio.sleep(0.01)
                        else:
                            pytest.fail("The worker did not wait on the pinned source row")
                        assert deadline is not None
                        await observer.execute(
                            select(func.pg_sleep_until(deadline + timedelta(milliseconds=25)))
                        )
                assert await asyncio.wait_for(execution, timeout=5)
            finally:
                execution.cancel()
                await asyncio.gather(execution, return_exceptions=True)

            outcome = (await client.get(run_path, headers=_DURABLE_OWNER)).json()["run"]
            assert outcome["answer"] is None
            assert dispatches == int(publishing)
            if publishing:
                assert not await replacement.run_once()
                outcome = (await client.get(run_path, headers=_DURABLE_OWNER)).json()["run"]
                assert (outcome["status"], outcome["failure"]) == ("uncertain", "dispatch_unknown")
            elif scenario == "prepare_grant":
                assert (outcome["status"], outcome["failure"]) == ("failed", "access_changed")
            else:
                assert outcome["status"] == "preparing"
                assert outcome["execution"]["possible_dispatch_at"] is None
                assert await replacement.run_once()
                assert dispatches == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_workspace_worker_resumes_polling_after_a_database_connection_fails(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    from galaxy_frog.entrypoints.workspace_chat_worker import run_workspace_chat_worker

    client, _ = workspace_http
    path, body = await _grounded_chat(client, _DURABLE_OWNER)
    assert (
        await client.post(f"{path}/turns", headers=_DURABLE_OWNER, json=body)
    ).status_code == 202
    settings = auth_settings(
        database_url=Settings().database_url,
        ingestion_poll_seconds=0.01,
        ollama_base_url="http://127.0.0.1:1",
    )
    engine = create_database_engine(settings)
    stop = asyncio.Event()
    unavailable = True

    def fail_once(*_args: object) -> None:
        nonlocal unavailable
        if unavailable:
            unavailable = False
            raise ConnectionRefusedError("Synthetic database outage")

    event.listen(engine.sync_engine, "do_connect", fail_once)
    task = asyncio.create_task(
        run_workspace_chat_worker(settings, async_sessionmaker(engine), stop)
    )
    await run_workspace_chat_worker(
        auth_settings(workspace_auth_enabled=False), async_sessionmaker(engine), stop
    )
    try:
        async with asyncio.timeout(15):
            while True:
                response = await client.get(f"{path}/turns", headers=_DURABLE_OWNER)
                run = response.json()["turns"][0]["run"]
                if run["status"] == "failed":
                    assert run["failure"] == "model_unavailable"
                    break
                await asyncio.sleep(0.05)
    finally:
        stop.set()
        await task
        await engine.dispose()


@pytest.mark.asyncio
async def test_verified_http_users_cannot_access_or_overwrite_another_owners_notebook(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, owners = workspace_http
    own = {"authorization": "Bearer owner-token"}
    other = {"authorization": "Bearer other-token"}
    result = await client.post(
        "/v1/workspace/notebooks", headers=own, json={"title": "Owner's evidence"}
    )
    assert result.status_code == 201
    notebook = result.json()
    assert notebook["owner_id"] == str(owners["owner-token"])
    path = f"/v1/workspace/notebooks/{notebook['notebook_id']}"
    assert (await client.get("/v1/workspace/session", headers=other)).status_code == 200
    assert (await client.get("/v1/workspace/notebooks", headers=other)).json() == {"notebooks": []}
    for identifier in (notebook["notebook_id"], str(uuid4())):
        private_path = f"/v1/workspace/notebooks/{identifier}"
        assert (await client.get(private_path, headers=other)).status_code == 404
        response = await client.patch(private_path, headers=other, json={"title": "Takeover"})
        assert response.status_code == 404
    assert (await client.get(path, headers=own)).json()["title"] == "Owner's evidence"
    response = await client.patch(path, headers=own, json={"title": "Renamed evidence"})
    assert response.status_code == 200 and response.json()["title"] == "Renamed evidence"
    assert response.headers["cache-control"] == "no-store"
    assert (await client.get(path)).status_code == 401
    assert (await client.get(f"/v1/videos/{uuid4()}", headers=own)).status_code == 403


@pytest.mark.asyncio
async def test_workspace_account_binding_rejects_a_switched_session_before_writing(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, owners = workspace_http
    path = "/v1/workspace/notebooks"
    old_tab = {
        "authorization": "Bearer other-token",
        "x-workspace-account": str(owners["owner-token"]),
    }
    assert (await client.get(path, headers=old_tab)).status_code == 409
    rejected = await client.post(path, headers=old_tab, json={"title": "Stale optimistic notebook"})
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "WORKSPACE_SESSION_CHANGED"
    assert rejected.headers["cache-control"] == "no-store"
    new_tab = {**old_tab, "x-workspace-account": str(owners["other-token"])}
    assert (await client.get(path, headers=new_tab)).json() == {"notebooks": []}
    created = await client.post(path, headers=new_tab, json={"title": "Current notebook"})
    assert created.status_code == 201
    assert created.json()["owner_id"] == str(owners["other-token"])


@pytest.mark.asyncio
async def test_pasted_text_is_idempotent_versioned_and_owner_scoped(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    own = {"authorization": "Bearer owner-token"}
    other = {"authorization": "Bearer other-token"}
    notebook = await client.post(
        "/v1/workspace/notebooks", headers=own, json={"title": "Field notes"}
    )
    assert notebook.status_code == 201
    notebook_id = notebook.json()["notebook_id"]
    path = f"/v1/workspace/notebooks/{notebook_id}/text-sources"
    draft = {
        "title": "Glacier notes",
        "format": "markdown",
        "text": "# Ice\r\n\r\nA glacier flows.",
    }
    first, repeat = await asyncio.gather(
        client.post(path, headers=own, json=draft), client.post(path, headers=own, json=draft)
    )
    assert first.status_code == repeat.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    version = first.json()
    assert repeat.json() == version
    assert version["text"] == "# Ice\n\nA glacier flows."
    assert [block["text"] for block in version["blocks"]] == ["# Ice", "A glacier flows."]
    version_path = f"{path}/{version['source_id']}/versions/{version['version_id']}"
    assert (await client.get(version_path, headers=own)).json() == version

    different = await client.post(path, headers=own, json={**draft, "title": "Another note"})
    assert different.status_code == 200
    assert different.json()["source_id"] != version["source_id"]
    first_page = (await client.get(f"{path}?limit=1", headers=own)).json()
    assert len(first_page["sources"]) == 1
    assert "text" not in first_page["sources"][0]
    second_page = (
        await client.get(f"{path}?limit=1&after={first_page['next_after']}", headers=own)
    ).json()
    assert len(second_page["sources"]) == 1 and second_page["next_after"] is None
    assert first_page["sources"][0]["source_id"] != second_page["sources"][0]["source_id"]

    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.post(path, headers=other, json=draft)).status_code == 404
    assert (await client.get(version_path, headers=other)).status_code == 404
    assert (await client.get(version_path)).status_code == 401

    malformed = await client.post(path, headers=own, json={**draft, "text": " \n "})
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "WORKSPACE_TEXT_REJECTED"
    assert (await client.post(path, headers=own, json={"title": "Incomplete"})).status_code == 422
    unsupported = await client.post(path, headers=own, content="plain body")
    assert unsupported.status_code == 415
    oversized = await client.post(
        path, headers={**own, "content-type": "application/json"}, content=b" " * (512 * 1024 + 1)
    )
    assert oversized.status_code == 413


@pytest.mark.asyncio
async def test_pinned_pasted_passage_survives_a_new_copy_and_rejects_an_invalid_session(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
) -> None:
    client, _ = workspace_http
    owner = {"authorization": "Bearer owner-token"}
    notebook = await client.post(
        "/v1/workspace/notebooks", headers=owner, json={"title": "Version evidence"}
    )
    assert notebook.status_code == 201
    path = f"/v1/workspace/notebooks/{notebook.json()['notebook_id']}/text-sources"
    original = await client.post(
        path,
        headers=owner,
        json={"title": "Field notes", "format": "markdown", "text": "# Ice\r\n\r\nIce flows."},
    )
    assert original.status_code == 200
    source = original.json()
    passage = source["blocks"][1]
    assert (passage["start_char"], passage["end_char"], passage["text"]) == (7, 17, "Ice flows.")
    pin = f"{path}/{source['source_id']}/versions/{source['version_id']}"

    changed = await client.post(
        path,
        headers=owner,
        json={"title": "Field notes", "format": "markdown", "text": "# Ice\n\nIce melts."},
    )
    assert changed.status_code == 200
    new_source = changed.json()
    assert new_source["source_id"] != source["source_id"]
    assert new_source["version_id"] != source["version_id"]
    assert new_source["blocks"][1]["block_id"] != passage["block_id"]

    reopened = await client.get(pin, headers=owner)
    assert reopened.status_code == 200
    assert reopened.json()["blocks"][1] == passage
    assert reopened.json()["text"][7:17] == "Ice flows."
    assert reopened.headers["cache-control"] == "no-store"

    wrong_version = f"{path}/{source['source_id']}/versions/{new_source['version_id']}"
    assert (await client.get(wrong_version, headers=owner)).status_code == 404
    assert (
        await client.get(pin, headers={"authorization": "Bearer other-token"})
    ).status_code == 404
    denied = await client.get(pin, headers={"authorization": "Bearer invalidated-token"})
    assert denied.status_code == 401
    assert "Ice flows." not in denied.text
    outside_allowlist = await client.get(
        pin, headers={"authorization": "Bearer former-owner-token"}
    )
    assert outside_allowlist.status_code == 403
    assert outside_allowlist.json()["error"]["code"] == "WORKSPACE_INVITATION_REQUIRED"
    assert "Ice flows." not in outside_allowlist.text

    # Simulate loss of this test's exact pin. The workspace has no source-erasure route.
    engine = create_database_engine(Settings())
    try:
        async with async_sessionmaker(engine).begin() as session:
            await session.execute(
                delete(WorkspaceTextSourceRow).where(
                    WorkspaceTextSourceRow.id == UUID(source["source_id"]),
                    WorkspaceTextSourceRow.version_id == UUID(source["version_id"]),
                    WorkspaceTextSourceRow.notebook_id == UUID(notebook.json()["notebook_id"]),
                )
            )
    finally:
        await engine.dispose()
    missing = await client.get(pin, headers=owner)
    assert missing.status_code == 404
    assert "Ice flows." not in missing.text
    new_path = f"{path}/{new_source['source_id']}/versions/{new_source['version_id']}"
    assert (await client.get(new_path, headers=owner)).json()["blocks"][1]["text"] == "Ice melts."


@pytest.mark.asyncio
async def test_private_upload_reopens_versioned_pdf_sections_and_images(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = workspace_http
    own = {"authorization": "Bearer owner-token", "content-type": "application/octet-stream"}
    other = {"authorization": "Bearer other-token"}
    notebook = await client.post(
        "/v1/workspace/notebooks",
        headers={"authorization": own["authorization"]},
        json={"title": "Document test"},
    )
    assert notebook.status_code == 201
    notebook_id = notebook.json()["notebook_id"]
    path = f"/v1/workspace/notebooks/{notebook_id}/documents"
    data = sample_pdf()
    first, repeat = await asyncio.gather(
        client.post(path, params={"filename": "Field notes.pdf"}, headers=own, content=data),
        client.post(path, params={"filename": "Field notes.pdf"}, headers=own, content=data),
    )
    assert first.status_code == repeat.status_code == 200, (first.text, repeat.text)
    source = first.json()
    assert source == repeat.json()
    assert source["section_count"] == 2 and source["pages_without_text"] == 1
    files = list((tmp_path / "document-store" / notebook_id).iterdir())
    assert len(files) == 1 and files[0].read_bytes() == data
    assert (await client.get(path, headers=own)).json()["sources"] == [source]

    root = f"{path}/{source['source_id']}/versions/{source['version_id']}"
    section = (await client.get(f"{root}/sections/1", headers=own)).json()
    assert section["page_number"] == 1 and section["blocks"]
    assert "Water flows downhill." in section["blocks"][0]["text"]
    assert (await client.get(f"{root}/sections/1", headers=own)).json() == section
    blank = (await client.get(f"{root}/sections/2", headers=own)).json()
    assert blank["page_number"] == 2 and blank["text"] == "" and blank["blocks"] == []

    image_path = f"{root}/pages/1/image"
    preview = await client.get(image_path, headers=own)
    assert preview.status_code == 200, preview.text[:200]
    assert preview.headers["content-type"] == "image/png"
    assert preview.headers["cache-control"] == "no-store"
    assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert (await client.get(image_path, headers=other)).status_code == 404
    assert (await client.get(path, headers=other)).status_code == 404
    assert (
        await client.post(path, params={"filename": "copy.pdf"}, headers=other, content=data)
    ).status_code == 404
    assert (await client.get(f"{root}/sections/1", headers=other)).status_code == 404
    assert (await client.get(image_path)).status_code == 401
    assert (await client.get(f"{root}/pages/3/image", headers=own)).status_code == 404

    rejected = await client.post(
        path, params={"filename": "wrong.pdf"}, headers=own, content=b"just text"
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "WORKSPACE_DOCUMENT_REJECTED"
    oversized = await client.post(
        path, params={"filename": "large.pdf"}, headers=own, content=b"x" * (8 * 1024 * 1024 + 1)
    )
    assert oversized.status_code == 413
    assert (
        await client.post(path, params={"filename": "notes.bin"}, headers=own, content=b"unknown")
    ).status_code == 422
    assert (
        await client.post(
            path,
            params={"filename": "notes.txt"},
            headers={"authorization": own["authorization"]},
            json={"text": "wrong wire format"},
        )
    ).status_code == 415

    markdown = await client.post(
        path, params={"filename": "Notes.md"}, headers=own, content=b"# Stream notes\n\nCold water."
    )
    assert markdown.status_code == 200
    text = markdown.json()
    assert text["format"] == "markdown" and text["pages_without_text"] is None
    version = f"{path}/{text['source_id']}/versions/{text['version_id']}"
    saved = (await client.get(f"{version}/sections/1", headers=own)).json()
    assert saved["page_number"] is None
    assert [block["text"] for block in saved["blocks"]] == ["# Stream notes", "Cold water."]
    assert (await client.get(f"{version}/pages/1/image", headers=own)).status_code == 404
    first_page = (await client.get(f"{path}?limit=1", headers=own)).json()
    second_page = (
        await client.get(f"{path}?limit=1&after={first_page['next_after']}", headers=own)
    ).json()
    assert len(first_page["sources"]) == len(second_page["sources"]) == 1
    assert second_page["next_after"] is None
    assert first_page["sources"][0]["source_id"] != second_page["sources"][0]["source_id"]

    with monkeypatch.context() as patch:
        patch.setattr(
            workspace, "document_original", AsyncMock(side_effect=DocumentStorageUnavailable)
        )
        rejected_preview = await client.get(image_path, headers=own)
        assert rejected_preview.status_code == 503
        assert rejected_preview.json()["error"]["code"] == "WORKSPACE_DOCUMENT_STORAGE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_document_import_errors_are_typed_and_do_not_create_sources(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = workspace_http
    identity = {"authorization": "Bearer owner-token"}
    notebook = await client.post(
        "/v1/workspace/notebooks", headers=identity, json={"title": "Errors"}
    )
    path = f"/v1/workspace/notebooks/{notebook.json()['notebook_id']}/documents"
    headers = identity | {"content-type": "application/octet-stream"}

    for failure, status, code in (
        (DocumentProcessingTimeout, 504, "WORKSPACE_DOCUMENT_TIMEOUT"),
        (DocumentProcessingUnavailable, 503, "WORKSPACE_DOCUMENT_PROCESSOR_UNAVAILABLE"),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(WorkspaceDocumentProcessor, "extract", AsyncMock(side_effect=failure))
            response = await client.post(
                path, params={"filename": "notes.txt"}, headers=headers, content=b"text"
            )
            assert response.status_code == status and response.json()["error"]["code"] == code

    parsed = ParsedDocument(sections=(StoredDocumentSection(text="text", spans=((0, 4),)),))
    with monkeypatch.context() as patch:
        patch.setattr(WorkspaceDocumentProcessor, "extract", AsyncMock(return_value=parsed))
        patch.setattr(WorkspaceDocumentRepository, "save", AsyncMock(side_effect=NotebookNotFound))
        disappeared = await client.post(
            path, params={"filename": "notes.txt"}, headers=headers, content=b"text"
        )
        assert disappeared.status_code == 404
    assert (await client.get(path, headers=identity)).json() == {"sources": [], "next_after": None}


_OWNER = {"authorization": "Bearer owner-token"}
_OTHER = {"authorization": "Bearer other-token"}
_CONSENT = {"allow_external_page_image": True}
_OCR_PNG = b"\x89PNG\r\n\x1a\nscanned-page"


@pytest_asyncio.fixture
async def pdf_ocr_url(workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]]) -> str:
    client, _ = workspace_http
    result = await client.post(
        "/v1/workspace/notebooks", headers=_OWNER, json={"title": "OCR test"}
    )
    assert result.status_code == 201
    root = f"/v1/workspace/notebooks/{result.json()['notebook_id']}/documents"
    uploaded = await client.post(
        root,
        params={"filename": "scan.pdf"},
        headers=_OWNER | {"content-type": "application/octet-stream"},
        content=sample_pdf(),
    )
    assert uploaded.status_code == 200
    source = uploaded.json()
    return f"{root}/{source['source_id']}/versions/{source['version_id']}/pages/2/ocr"


@pytest.mark.asyncio
async def test_ocr_requests_require_consent_blank_pdf_page_and_owner(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    pdf_ocr_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = workspace_http
    assert (await client.get(pdf_ocr_url, headers=_OWNER)).json()["status"] == "unavailable"
    off = await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)
    assert off.status_code == 200 and off.json()["status"] == "unavailable"
    provider = AsyncMock(spec=WorkspacePageOCRProvider)
    monkeypatch.setattr(workspace, "_page_ocr_provider", Mock(return_value=provider))
    read = await client.get(pdf_ocr_url, headers=_OWNER)
    assert read.json()["status"] == "ready"
    assert read.headers["cache-control"] == "no-store"
    for invalid in (
        {},
        {"allow_external_page_image": False},
        {"allow_external_page_image": 1},
        {"allow_external_page_image": "true"},
    ):
        assert (await client.post(pdf_ocr_url, headers=_OWNER, json=invalid)).status_code == 422
    assert (await client.get(pdf_ocr_url, headers=_OTHER)).status_code == 404
    assert (await client.post(pdf_ocr_url, headers=_OTHER, json=_CONSENT)).status_code == 404
    assert (await client.post(pdf_ocr_url, json=_CONSENT)).status_code == 401
    first_page = pdf_ocr_url.replace("/pages/2/", "/pages/1/")
    assert (await client.get(first_page, headers=_OWNER)).json()["status"] == "not_needed"
    assert (await client.post(first_page, headers=_OWNER, json=_CONSENT)).json()[
        "status"
    ] == "not_needed"

    root = pdf_ocr_url.split("/documents/", 1)[0] + "/documents"
    uploaded = await client.post(
        root,
        params={"filename": "notes.txt"},
        headers=_OWNER | {"content-type": "application/octet-stream"},
        content=b"notes",
    )
    source = uploaded.json()
    non_pdf = f"{root}/{source['source_id']}/versions/{source['version_id']}/pages/1/ocr"
    assert (await client.get(non_pdf, headers=_OWNER)).status_code == 404

    with monkeypatch.context() as patch:
        patch.setattr(
            WorkspaceDocumentRepository, "pdf_digest", AsyncMock(side_effect=DocumentNotFound)
        )
        assert (await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)).status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(
            WorkspaceDocumentProcessor, "preview", AsyncMock(side_effect=DocumentProcessingTimeout)
        )
        assert (await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)).status_code == 504
    provider.extract.assert_not_called()
    assert (await client.get(pdf_ocr_url, headers=_OWNER)).json()["status"] == "ready"


@pytest.mark.asyncio
async def test_concurrent_ocr_approvals_send_one_page_and_reopen_saved_evidence(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    pdf_ocr_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = workspace_http
    both_rendering = asyncio.Event()
    job_recorded = asyncio.Event()
    finish = asyncio.Event()
    participants = 0

    async def render(_: Path, page_number: int) -> bytes:
        nonlocal participants
        assert page_number == 2
        participants += 1
        if participants == 2:
            both_rendering.set()
        await both_rendering.wait()
        return _OCR_PNG

    async def recognize(
        png: bytes, *, record_job: Callable[[str], Awaitable[None]]
    ) -> PageOCRResult:
        assert png == _OCR_PNG
        await record_job("versioned-job")
        job_recorded.set()
        await finish.wait()
        return PageOCRResult("Glacier evidence.\r\n\r\nSecond line.")

    provider = AsyncMock(spec=WorkspacePageOCRProvider)
    provider.extract.side_effect = recognize
    monkeypatch.setattr(workspace, "_page_ocr_provider", Mock(return_value=provider))
    monkeypatch.setattr(WorkspaceDocumentProcessor, "preview", AsyncMock(side_effect=render))
    requests = [
        asyncio.create_task(client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT))
        for _ in range(2)
    ]
    try:
        await asyncio.wait_for(job_recorded.wait(), timeout=5)
        completed, _ = await asyncio.wait(requests, timeout=5, return_when=asyncio.FIRST_COMPLETED)
        assert len(completed) == 1
        assert completed.pop().result().json()["status"] == "running"
        with monkeypatch.context() as patch:
            patch.setattr(workspace_page_ocr, "OCR_LEDGER_TIMEOUT_SECONDS", 0)
            assert (await client.get(pdf_ocr_url, headers=_OWNER)).json()["status"] == "unknown"
    finally:
        finish.set()
        await asyncio.gather(*requests)

    receipt = (await client.get(pdf_ocr_url, headers=_OWNER)).json()
    assert receipt["status"] == "succeeded"
    assert receipt["page_number"] == 2 and receipt["provider"] == "llamaparse"
    assert receipt["approved_at"] and receipt["completed_at"]
    assert receipt["text"] == "Glacier evidence.\n\nSecond line."
    assert [block["text"] for block in receipt["blocks"]] == ["Glacier evidence.", "Second line."]
    assert (await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)).json() == receipt
    assert "provider_job_id" not in receipt
    assert (await client.get(pdf_ocr_url, headers=_OTHER)).status_code == 404
    original = pdf_ocr_url.replace("/pages/2/ocr", "/sections/2")
    assert (await client.get(original, headers=_OWNER)).json()["text"] == ""
    provider.extract.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "status"),
    [
        ("", "no_text"),
        ("bad\0text", "failed"),
        (PageOCRFailed, "failed"),
        (PageOCROutcomeUnknown, "unknown"),
    ],
)
async def test_ocr_terminal_results_are_reopened_without_resending(
    workspace_http: tuple[httpx.AsyncClient, dict[str, UUID]],
    pdf_ocr_url: str,
    monkeypatch: pytest.MonkeyPatch,
    result: str | type[Exception],
    status: str,
) -> None:
    client, _ = workspace_http
    provider = AsyncMock(spec=WorkspacePageOCRProvider)
    if isinstance(result, str):
        provider.extract.return_value = PageOCRResult(result)
    else:
        provider.extract.side_effect = result
    monkeypatch.setattr(workspace, "_page_ocr_provider", Mock(return_value=provider))
    monkeypatch.setattr(WorkspaceDocumentProcessor, "preview", AsyncMock(return_value=_OCR_PNG))
    first = await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)
    assert first.status_code == 200 and first.json()["status"] == status
    assert first.json()["blocks"] == []
    assert (await client.post(pdf_ocr_url, headers=_OWNER, json=_CONSENT)).json() == first.json()
    provider.extract.assert_awaited_once()
