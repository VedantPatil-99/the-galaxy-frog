from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import galaxy_frog.api.routes.workspace_chats as workspace_chats_route
from galaxy_frog.api.app import create_app
from galaxy_frog.api.workspace_auth import get_workspace_identity_verifier
from galaxy_frog.config import Settings
from galaxy_frog.db.engine import create_database_engine
from galaxy_frog.db.provider_quota import reserve_quota
from galaxy_frog.db.workspace import (
    WorkspaceAccountRow,
    WorkspaceNotebookRow,
    WorkspaceRepository,
)
from galaxy_frog.db.workspace_chats import WorkspaceChatRow
from galaxy_frog.db.workspace_runs import (
    WorkspaceChatRunRow,
    WorkspaceChatTurnRow,
    WorkspaceRunRepository,
)
from galaxy_frog.db.workspace_text import WorkspaceTextSourceRow
from galaxy_frog.domain.generation.workspace_answer import (
    WorkspaceAnswerDraft,
    WorkspaceAnswerPassage,
    WorkspaceAnswerProvider,
    WorkspaceDraftBlock,
    WorkspaceDraftCitation,
    WorkspaceGeneratedDraft,
    WorkspaceModelMetrics,
)
from galaxy_frog.domain.providers import QuotaLimits
from galaxy_frog.domain.workspace import VerifiedWorkspaceIdentity
from galaxy_frog.domain.workspace_gemini import WorkspaceGeminiReview, WorkspaceGeminiTerms
from galaxy_frog.domain.workspace_run import (
    WorkspaceLocalRunSettings,
    WorkspacePassagePin,
    WorkspaceTurnSubmit,
)
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceRunExecutionConfig,
    WorkspaceRunTarget,
)
from galaxy_frog.entrypoints.workspace_chat_worker import WorkspaceChatWorker

RUN_DB_INTEGRATION = os.environ.get("RUN_DATABASE_INTEGRATION") == "1"
pytestmark = pytest.mark.skipif(
    not RUN_DB_INTEGRATION,
    reason="Set RUN_DATABASE_INTEGRATION=1 to run PostgreSQL run-options tests.",
)


def _db_settings(*, local_revision: str | None = "sha256:rev1") -> Settings:
    database_url = os.environ["DATABASE_URL"]
    return Settings(
        database_url=SecretStr(database_url),
        workspace_auth_enabled=True,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key=SecretStr("sb_publishable_test"),
        workspace_creator_emails=("alice@example.com", "bob@example.com"),
        ollama_base_url="http://127.0.0.1:11434",
        generation_model="qwen3:8b",
        generation_model_revision=local_revision,
        gemini_generation_model="gemini-2.5-flash",
    )


class _FakeVerifier:
    def __init__(self, identities: dict[str, VerifiedWorkspaceIdentity]) -> None:
        self._identities = identities

    async def verify(self, access_token: str) -> VerifiedWorkspaceIdentity:
        return self._identities[access_token]


class _FakeAnswerProvider(WorkspaceAnswerProvider):
    def __init__(self) -> None:
        self.calls = 0

    async def generate_workspace_answer(
        self, question: str, passages: tuple[WorkspaceAnswerPassage, ...]
    ) -> WorkspaceGeneratedDraft:
        self.calls += 1
        quote = passages[0].text.split(".")[0].strip() + "."
        return WorkspaceGeneratedDraft(
            model="qwen3:8b",
            draft=WorkspaceAnswerDraft(
                blocks=(
                    WorkspaceDraftBlock(
                        text=f"Grounded reply: {quote}",
                        citations=(
                            WorkspaceDraftCitation(reference=passages[0].reference, quote=quote),
                        ),
                    ),
                )
            ),
            metrics=WorkspaceModelMetrics(prompt_eval_count=12, eval_count=8),
        )


async def _cleanup_accounts(
    sessions: async_sessionmaker[AsyncSession], account_ids: tuple[UUID, ...]
) -> None:
    async with sessions() as session:
        notebook_ids = (
            await session.scalars(
                select(WorkspaceNotebookRow.id).where(
                    WorkspaceNotebookRow.owner_id.in_(account_ids)
                )
            )
        ).all()
        if notebook_ids:
            chat_ids = (
                await session.scalars(
                    select(WorkspaceChatRow.id).where(
                        WorkspaceChatRow.notebook_id.in_(notebook_ids)
                    )
                )
            ).all()
            if chat_ids:
                await session.execute(
                    delete(WorkspaceChatRunRow).where(WorkspaceChatRunRow.chat_id.in_(chat_ids))
                )
                await session.execute(
                    delete(WorkspaceChatTurnRow).where(WorkspaceChatTurnRow.chat_id.in_(chat_ids))
                )
                await session.execute(
                    delete(WorkspaceChatRow).where(WorkspaceChatRow.id.in_(chat_ids))
                )
            await session.execute(
                delete(WorkspaceTextSourceRow).where(
                    WorkspaceTextSourceRow.notebook_id.in_(notebook_ids)
                )
            )
            await session.execute(
                delete(WorkspaceNotebookRow).where(WorkspaceNotebookRow.id.in_(notebook_ids))
            )
        await session.execute(
            delete(WorkspaceAccountRow).where(WorkspaceAccountRow.id.in_(account_ids))
        )
        await session.commit()


@pytest.mark.asyncio
async def test_account_defaults_inheritance_preferences_conflicts_and_strict_worker_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _db_settings(local_revision="sha256:rev1")
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    owner_a = uuid4()
    owner_b = uuid4()
    expiry = datetime.now(UTC) + timedelta(hours=1)
    verifier = _FakeVerifier(
        {
            "token-a": VerifiedWorkspaceIdentity(
                account_id=owner_a, email="alice@example.com", token_expires_at=expiry
            ),
            "token-b": VerifiedWorkspaceIdentity(
                account_id=owner_b, email="bob@example.com", token_expires_at=expiry
            ),
        }
    )
    app = create_app(settings)
    app.dependency_overrides[get_workspace_identity_verifier] = lambda: verifier

    probe_mock = AsyncMock(return_value={"qwen3:8b": "sha256:rev1", "bge-m3": "sha256:embed"})
    monkeypatch.setattr(workspace_chats_route, "inspect_ollama_models", probe_mock)

    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as client,
        ):
            headers_a = {"Authorization": "Bearer token-a"}
            headers_b = {"Authorization": "Bearer token-b"}

            assert (await client.get("/v1/workspace/session", headers=headers_a)).status_code == 200
            assert (await client.get("/v1/workspace/session", headers=headers_b)).status_code == 200

            nb_a = (
                await client.post(
                    "/v1/workspace/notebooks", headers=headers_a, json={"title": "Alice Notes"}
                )
            ).json()["notebook_id"]
            nb_b = (
                await client.post(
                    "/v1/workspace/notebooks", headers=headers_b, json={"title": "Bob Notes"}
                )
            ).json()["notebook_id"]

            # Account A updates its account default; Account B keeps Automatic local_only.
            async with sessions() as session:
                repo = WorkspaceRepository(session)
                await repo.set_default_run_preferences(
                    owner_a,
                    WorkspaceRunExecutionConfig(
                        mode="manual",
                        automatic_policy="local_only",
                        manual_target=WorkspaceRunTarget(
                            provider="ollama", model="qwen3:8b", required_revision="sha256:rev1"
                        ),
                    ),
                )
                await session.commit()

            chat_a1_id = str(uuid4())
            chat_a2_id = str(uuid4())
            chat_b1_id = str(uuid4())

            chat_a1 = (
                await client.post(
                    f"/v1/workspace/notebooks/{nb_a}/chats",
                    headers=headers_a,
                    json={"chat_id": chat_a1_id, "title": "Chat A1"},
                )
            ).json()
            assert chat_a1["preferences"]["execution"]["mode"] == "manual"
            assert chat_a1["preferences"]["execution"]["manual_target"]["model"] == "qwen3:8b"
            assert chat_a1["preferences"]["revision"] == 0
            assert chat_a1["pending_settings"] == {"execution": None, "revision": 0}

            chat_a2 = (
                await client.post(
                    f"/v1/workspace/notebooks/{nb_a}/chats",
                    headers=headers_a,
                    json={"chat_id": chat_a2_id, "title": "Chat A2"},
                )
            ).json()
            chat_b1 = (
                await client.post(
                    f"/v1/workspace/notebooks/{nb_b}/chats",
                    headers=headers_b,
                    json={"chat_id": chat_b1_id, "title": "Chat B1"},
                )
            ).json()
            assert chat_b1["preferences"]["execution"] == {
                "mode": "automatic",
                "automatic_policy": "local_only",
                "manual_target": None,
                "source_scope": {"mode": "all_eligible", "sources": [], "passages": []},
            }

            # Cross-account isolation on all new run-options endpoints.
            assert (
                await client.get(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/run-options",
                    headers=headers_b,
                )
            ).status_code == 404
            assert (
                await client.put(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/pending-settings",
                    headers=headers_b,
                    json={"execution": None, "expected_revision": 0},
                )
            ).status_code == 404
            assert (
                await client.put(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/preferences",
                    headers=headers_b,
                    json={
                        "execution": {
                            "mode": "automatic",
                            "automatic_policy": "local_only",
                            "manual_target": None,
                        },
                        "expected_revision": 0,
                    },
                )
            ).status_code == 404

            # Inspect run options for Chat A1.
            opts = await client.get(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/run-options", headers=headers_a
            )
            assert opts.status_code == 200
            assert opts.headers["cache-control"] == "no-store"
            opts_body = opts.json()
            assert opts_body["effective_status"] == "ready"
            assert opts_body["capabilities"]["supports_response_options"] is False
            assert opts_body["has_pending_override"] is False

            # Remembered chat preferences on Chat A1 -> Automatic local_only (Chat A2 stays Manual).
            pref_res = await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/preferences",
                headers=headers_a,
                json={
                    "execution": {
                        "mode": "automatic",
                        "automatic_policy": "local_only",
                        "manual_target": None,
                    },
                    "expected_revision": 0,
                },
            )
            assert pref_res.status_code == 200
            assert pref_res.json()["preferences"]["revision"] == 1
            assert pref_res.json()["preferences"]["execution"]["mode"] == "automatic"
            assert (
                await client.get(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a2_id}", headers=headers_a
                )
            ).json()["preferences"]["execution"]["mode"] == "manual"
            assert chat_a2["chat_id"] == chat_a2_id

            # Concurrent stale expected_revision conflict on preferences.
            stale_pref = await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/preferences",
                headers=headers_a,
                json={
                    "execution": {
                        "mode": "automatic",
                        "automatic_policy": "local_only",
                        "manual_target": None,
                    },
                    "expected_revision": 0,
                },
            )
            assert stale_pref.status_code == 409
            assert stale_pref.json()["error"]["code"] == "WORKSPACE_PREFERENCE_CONFLICT"

            # Apply a one-off pending override without changing remembered preferences.
            pending_res = await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/pending-settings",
                headers=headers_a,
                json={
                    "execution": {
                        "mode": "manual",
                        "automatic_policy": "local_only",
                        "manual_target": {
                            "provider": "ollama",
                            "model": "qwen3:8b",
                            "required_revision": "sha256:rev1",
                        },
                    },
                    "expected_revision": 0,
                },
            )
            assert pending_res.status_code == 200
            assert pending_res.json()["revision"] == 1

            # Concurrent stale expected_revision conflict on pending settings.
            stale_pending = await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/pending-settings",
                headers=headers_a,
                json={"execution": None, "expected_revision": 0},
            )
            assert stale_pending.status_code == 409
            assert stale_pending.json()["error"]["code"] == "WORKSPACE_RUN_SETTINGS_CONFLICT"

            # Add pasted source text + save draft for Chat A1.
            src_res = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/text-sources",
                headers=headers_a,
                json={
                    "title": "Field Note",
                    "format": "plain",
                    "text": "Alpine snowpack melted earlier in spring.",
                },
            )
            assert src_res.status_code == 200
            src = src_res.json()
            pin = {
                "source_id": src["source_id"],
                "version_id": src["version_id"],
                "block_id": src["blocks"][0]["block_id"],
            }
            draft_res = (
                await client.put(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/draft",
                    headers=headers_a,
                    json={"text": "When did alpine snowpack melt?", "revision": 0},
                )
            ).json()

            # Submit with stale pending_settings_revision -> rejected without clearing draft.
            stale_submit = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                headers=headers_a,
                json={
                    "submission_key": str(uuid4()),
                    "question": "When did alpine snowpack melt?",
                    "draft_revision": draft_res["revision"],
                    "passage": pin,
                    "pending_settings_revision": 0,
                },
            )
            assert stale_submit.status_code == 409
            assert stale_submit.json()["error"]["code"] == "WORKSPACE_RUN_SETTINGS_CONFLICT"

            # Submit with current pending_settings_revision and manual execution.
            sub_key = str(uuid4())
            turn_payload = {
                "submission_key": sub_key,
                "question": "When did alpine snowpack melt?",
                "draft_revision": draft_res["revision"],
                "passage": pin,
                "execution": {
                    "mode": "manual",
                    "automatic_policy": "local_only",
                    "manual_target": {
                        "provider": "ollama",
                        "model": "qwen3:8b",
                        "required_revision": "sha256:rev1",
                    },
                },
                "pending_settings_revision": 1,
            }
            submitted = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                headers=headers_a,
                json=turn_payload,
            )
            assert submitted.status_code == 202
            turn1 = submitted.json()
            assert turn1["run"]["settings"]["execution_mode"] == "manual"
            assert turn1["run"]["settings"]["model"] == "qwen3:8b"

            # Pending settings cleared after submission, remembered preference untouched!
            chat_after = (
                await client.get(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}", headers=headers_a
                )
            ).json()
            assert chat_after["pending_settings"] == {"execution": None, "revision": 2}
            assert chat_after["preferences"]["execution"]["mode"] == "automatic"

            # Idempotent replay succeeds even though pending_settings_revision incremented!
            replay = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                headers=headers_a,
                json=turn_payload,
            )
            assert replay.status_code == 202
            assert replay.json()["turn_id"] == turn1["turn_id"]

            # Conflicting execution on same submission_key returns 409.
            conflict_replay = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                headers=headers_a,
                json={
                    **turn_payload,
                    "execution": {
                        "mode": "automatic",
                        "automatic_policy": "local_only",
                        "manual_target": None,
                    },
                },
            )
            assert conflict_replay.status_code == 409
            assert conflict_replay.json()["error"]["code"] == "WORKSPACE_SUBMISSION_CONFLICT"

            # Run worker once -> completes grounded answer cleanly.
            fake_provider = _FakeAnswerProvider()
            worker = WorkspaceChatWorker(
                settings,
                sessions,
                fake_provider,
                probe=AsyncMock(return_value={"qwen3:8b": "sha256:rev1"}),
            )
            assert await worker.run_once() is True
            done_turn1 = (
                await client.get(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/runs/{turn1['run']['run_id']}",
                    headers=headers_a,
                )
            ).json()
            assert done_turn1["run"]["status"] == "completed", (
                done_turn1["run"].get("failure"),
                done_turn1["run"],
            )
            assert fake_provider.calls == 1

            # Saving remembered preference later also clears an unsubmitted pending override!
            await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/pending-settings",
                headers=headers_a,
                json={
                    "execution": {
                        "mode": "manual",
                        "automatic_policy": "local_only",
                        "manual_target": {"provider": "ollama", "model": "qwen3:8b"},
                    },
                    "expected_revision": 2,
                },
            )
            pref_clear = await client.put(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/preferences",
                headers=headers_a,
                json={
                    "execution": {
                        "mode": "automatic",
                        "automatic_policy": "local_only",
                        "manual_target": None,
                    },
                    "expected_revision": 1,
                },
            )
            assert pref_clear.status_code == 200
            assert pref_clear.json()["pending_settings"] == {"execution": None, "revision": 4}

            # Simulate a remembered preference pointing to an old removed model -> NEVER silently substituted!
            async with sessions() as session:
                await session.execute(
                    update(WorkspaceChatRow)
                    .where(WorkspaceChatRow.id == UUID(chat_a1_id))
                    .values(
                        preferences={
                            "mode": "manual",
                            "automatic_policy": "local_only",
                            "manual_target": {
                                "provider": "ollama",
                                "model": "old-model:4b",
                                "required_revision": None,
                            },
                        }
                    )
                )
                await session.commit()

            stale_opts = (
                await client.get(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/run-options",
                    headers=headers_a,
                )
            ).json()
            assert stale_opts["effective_status"] == "unavailable"
            assert stale_opts["effective_reason_code"] == "remembered_model_unavailable"

            draft2 = (
                await client.put(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/draft",
                    headers=headers_a,
                    json={
                        "text": "Retry stale model check?",
                        "revision": draft_res["revision"] + 1,
                    },
                )
            ).json()
            blocked_stale = await client.post(
                f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                headers=headers_a,
                json={
                    "submission_key": str(uuid4()),
                    "question": "Retry stale model check?",
                    "draft_revision": draft2["revision"],
                    "passage": pin,
                },
            )
            assert blocked_stale.status_code == 409
            assert (
                blocked_stale.json()["error"]["code"] == "WORKSPACE_RUN_CONFIGURATION_INCOMPATIBLE"
            )

            # Submit with stale required_revision -> worker marks failed/model_unavailable without silent substitution, and retry preserves original run settings.
            app_no_rev = create_app(_db_settings(local_revision=None))
            app_no_rev.dependency_overrides[get_workspace_identity_verifier] = lambda: verifier
            async with (
                app_no_rev.router.lifespan_context(app_no_rev),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app_no_rev), base_url="http://testserver"
                ) as client_no_rev,
            ):
                turn2_res = await client_no_rev.post(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/turns",
                    headers=headers_a,
                    json={
                        "submission_key": str(uuid4()),
                        "question": "Retry stale model check?",
                        "draft_revision": draft2["revision"],
                        "passage": pin,
                        "execution": {
                            "mode": "manual",
                            "automatic_policy": "local_only",
                            "manual_target": {
                                "provider": "ollama",
                                "model": "qwen3:8b",
                                "required_revision": "sha256:mismatch",
                            },
                        },
                    },
                )
                assert turn2_res.status_code == 202
                turn2 = turn2_res.json()
                worker_no_rev = WorkspaceChatWorker(
                    _db_settings(local_revision=None),
                    sessions,
                    fake_provider,
                    probe=AsyncMock(return_value={"qwen3:8b": "sha256:rev1"}),
                )
                assert await worker_no_rev.run_once() is True
                failed_view = (
                    await client_no_rev.get(
                        f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/runs/{turn2['run']['run_id']}",
                        headers=headers_a,
                    )
                ).json()
                assert failed_view["run"]["status"] == "failed"
                assert failed_view["run"]["failure"] == "model_unavailable"

                retried = (
                    await client_no_rev.post(
                        f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a1_id}/runs/{turn2['run']['run_id']}/retry",
                        headers=headers_a,
                        json={"submission_key": str(uuid4())},
                    )
                ).json()
                assert retried["run"]["settings"]["required_revision"] == "sha256:mismatch"
                assert retried["run"]["settings"]["execution_mode"] == "manual"

            # Direct repository call with explicit settings (execution_policy=None) preserves passed settings.
            draft3 = (
                await client.put(
                    f"/v1/workspace/notebooks/{nb_a}/chats/{chat_a2_id}/draft",
                    headers=headers_a,
                    json={"text": "Direct settings check?", "revision": 0},
                )
            ).json()
            async with sessions() as session:
                repo_runs = WorkspaceRunRepository(
                    session,
                    UUID(nb_a),
                    VerifiedWorkspaceIdentity(
                        account_id=owner_a, email="alice@example.com", token_expires_at=expiry
                    ),
                )
                direct_turn = await repo_runs.submit(
                    UUID(chat_a2_id),
                    WorkspaceTurnSubmit(
                        submission_key=uuid4(),
                        question="Direct settings check?",
                        draft_revision=draft3["revision"],
                        passage=WorkspacePassagePin(
                            source_id=UUID(pin["source_id"]),
                            version_id=UUID(pin["version_id"]),
                            block_id=UUID(pin["block_id"]),
                        ),
                    ),
                    WorkspaceLocalRunSettings(model="qwen3:8b", required_revision="sha256:rev1"),
                )
                assert direct_turn.run.settings.model == "qwen3:8b"
                await session.commit()
    finally:
        await _cleanup_accounts(sessions, (owner_a, owner_b))
        await engine.dispose()


@pytest.mark.parametrize("mode", ["manual", "fallback", "uncertain", "stop", "quota"])
@pytest.mark.asyncio
async def test_reviewed_gemini_dispatch_and_exact_evidence(mode: str) -> None:
    now = datetime.now(UTC)
    project = f"test-{uuid4().hex[:20]}"
    model = "gemini-3.5-flash-lite"
    key = "controlled-transport"
    terms = WorkspaceGeminiTerms(
        project_id=project,
        model=model,
        verified_until=now + timedelta(hours=1),
        credentials_verified=True,
        credential_sha256=sha256(key.encode()).hexdigest(),
        private_content_permitted=True,
        tier="paid",
        terms_effective=now.date(),
        processing_and_retention="Synthetic terms for controlled transport verification.",
        pricing_effective=now.date(),
        input_usd_per_million=Decimal("0.50"),
        output_usd_per_million=Decimal("3"),
        output_token_limit=512,
        project_limits=QuotaLimits(
            requests_per_minute=2, requests_per_day=4, input_tokens_per_minute=30_000
        ),
        account_limits=QuotaLimits(
            requests_per_minute=2, requests_per_day=4, input_tokens_per_minute=30_000
        ),
    )
    settings = _db_settings().model_copy(
        update={
            "gemini_generation_model": model,
            "gemini_api_key": SecretStr(key),
            "gemini_project_id": project,
            "workspace_gemini_terms": terms,
            "workspace_gemini_automatic_fallback": True,
        }
    )
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner, other = uuid4(), uuid4()
    auth = {"Authorization": "Bearer a"}
    wrong_auth = {"Authorization": "Bearer b"}
    app = create_app(settings)
    verifier = _FakeVerifier(
        {
            "a": VerifiedWorkspaceIdentity(
                account_id=owner,
                email="alice@example.com",
                token_expires_at=now + timedelta(hours=1),
            ),
            "b": VerifiedWorkspaceIdentity(
                account_id=other, email="bob@example.com", token_expires_at=now + timedelta(hours=1)
            ),
        }
    )
    app.dependency_overrides[get_workspace_identity_verifier] = lambda: verifier
    local = _FakeAnswerProvider()
    entered, release = asyncio.Event(), asyncio.Event()
    requests: list[WorkspaceGeminiReview] = []

    async def gemini(review: WorkspaceGeminiReview) -> tuple[object, dict[str, int]]:
        requests.append(review)
        entered.set()
        if mode == "stop":
            await release.wait()
        return {
            "blocks": [
                {
                    "text": "A field observation.",
                    "citations": [
                        {"reference": "E1", "quote": "Glacier field records"},
                    ],
                }
            ]
        }, {"input_tokens": 27, "output_tokens": 16}

    async def uncertain_local(
        question: str, passages: tuple[WorkspaceAnswerPassage, ...]
    ) -> WorkspaceGeneratedDraft:
        raise TimeoutError

    if mode == "uncertain":
        local.generate_workspace_answer = uncertain_local
    probe = AsyncMock(return_value={"qwen3:8b": "sha256:rev1"} if mode == "uncertain" else {})
    worker = WorkspaceChatWorker(settings, sessions, local, probe, gemini=gemini)
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client,
        ):
            for headers in (auth, wrong_auth):
                assert (
                    await client.get("/v1/workspace/session", headers=headers)
                ).status_code == 200
            root = "/v1/workspace/notebooks"
            nb = (
                await client.post(root, headers=auth, json={"title": "Synthetic Evidence"})
            ).json()["notebook_id"]
            root += f"/{nb}"
            chat = str(uuid4())
            assert (
                await client.post(
                    root + "/chats", headers=auth, json={"chat_id": chat, "title": "Synthetic chat"}
                )
            ).status_code == 201
            chat_path = root + f"/chats/{chat}"
            known = (
                await client.post(
                    root + "/text-sources",
                    headers=auth,
                    json={
                        "title": "Authorized",
                        "text": "Glacier field records show retreat.",
                        "format": "plain",
                    },
                )
            ).json()
            await client.post(
                root + "/text-sources",
                headers=auth,
                json={
                    "title": "Outside scope",
                    "text": "Glacier field records include excluded material.",
                    "format": "plain",
                },
            )
            draft = (
                await client.put(
                    chat_path + "/draft",
                    headers=auth,
                    json={
                        "text": "Summarize glacier field records.",
                        "revision": 0,
                    },
                )
            ).json()
            execution = {
                "mode": "manual" if mode in {"manual", "stop", "quota"} else "automatic",
                "manual_target": {"provider": "gemini", "model": model}
                if mode in {"manual", "stop", "quota"}
                else None,
                "automatic_policy": "local_only"
                if mode in {"manual", "stop", "quota"}
                else "local_with_cloud_fallback",
                "source_scope": {
                    "mode": "selected_passages",
                    "passages": [
                        {
                            "kind": "text",
                            "source_id": known["source_id"],
                            "version_id": known["version_id"],
                            "evidence_id": known["blocks"][0]["block_id"],
                        }
                    ],
                },
            }
            config = await client.put(
                chat_path + "/pending-settings",
                headers=auth,
                json={
                    "execution": execution,
                    "expected_revision": 0,
                },
            )
            assert config.status_code == 200, config.text
            review_body = {
                "question": draft["text"],
                "draft_revision": draft["revision"],
                "pending_settings_revision": config.json()["revision"],
            }
            assert (
                await client.post(
                    chat_path + "/gemini-review", headers=wrong_auth, json=review_body
                )
            ).status_code == 404
            review = await client.post(chat_path + "/gemini-review", headers=auth, json=review_body)
            assert review.status_code == 200, review.text
            disclosed = review.json()
            assert not requests
            assert "Glacier field records show retreat." in disclosed["provider_input"]
            assert "excluded material" not in disclosed["provider_input"]
            intent = {**review_body, "submission_key": str(uuid4()), "execution": execution}
            assert (
                await client.post(chat_path + "/turns", headers=auth, json=intent)
            ).status_code == 409
            intent["prepared_input_id"] = disclosed["prepared"]["prepared_input_id"]
            left, right = await asyncio.gather(
                client.post(chat_path + "/turns", headers=auth, json=intent),
                client.post(chat_path + "/turns", headers=auth, json=intent),
            )
            assert left.status_code == right.status_code == 202, (left.text, right.text)
            assert left.json()["turn_id"] == right.json()["turn_id"]
            run_path = chat_path + "/runs/" + left.json()["run"]["run_id"]
            if mode == "quota":
                project_group = sha256(f"gemini:{project}".encode()).hexdigest()
                async with sessions.begin() as session:
                    for _ in range(terms.project_limits.requests_per_minute):
                        await reserve_quota(session, project_group, terms.project_limits, 1)
            if mode == "stop":
                running = asyncio.create_task(worker.run_once())
                try:
                    await asyncio.wait_for(entered.wait(), 5)
                    assert (await client.post(run_path + "/stop", headers=auth)).json()["run"][
                        "status"
                    ] == "stopped"
                finally:
                    release.set()
                    assert await running
            else:
                assert await worker.run_once()
            assert (await client.get(run_path, headers=wrong_auth)).status_code == 404
            replay = await client.post(chat_path + "/turns", headers=auth, json=intent)
            assert replay.json()["turn_id"] == left.json()["turn_id"]
            saved = (await client.get(run_path, headers=auth)).json()["run"]
            if mode == "quota":
                assert saved["status"] == "failed" and saved["failure"] == "cloud_quota_unavailable"
                assert saved["execution"]["possible_dispatch_at"] is None and not requests
            elif mode == "uncertain":
                assert saved["status"] == "uncertain"
                assert not requests
                assert [item["provider"] for item in saved["execution"]["attempts"]] == ["ollama"]
            else:
                assert len(requests) == 1
                assert requests[0].provider_input == disclosed["provider_input"]
                assert saved["status"] == ("stopped" if mode == "stop" else "completed")
                assert saved["execution"]["attempts"][-1]["provider"] == "gemini"
                if mode == "fallback":
                    assert saved["execution"]["attempts"][0]["status"] == "unavailable"
                if mode != "stop":
                    assert (
                        saved["evidence_items"][0]["evidence_id"] == known["blocks"][0]["block_id"]
                    )
                    async with sessions.begin() as session:
                        await session.execute(
                            delete(WorkspaceTextSourceRow).where(
                                WorkspaceTextSourceRow.id == UUID(known["source_id"])
                            )
                        )
                    withdrawn = (await client.get(run_path, headers=auth)).json()["run"]
                    assert withdrawn["failure"] == "evidence_unavailable"
                    assert withdrawn["answer"] is None and not withdrawn["evidence_items"]
    finally:
        await _cleanup_accounts(sessions, (owner, other))
        await engine.dispose()
