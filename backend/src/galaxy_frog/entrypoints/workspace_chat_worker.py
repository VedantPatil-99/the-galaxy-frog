"""Execute one configured local Ollama target per durable chat run."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from galaxy_frog.adapters.generation.gemini import GeminiJSON
from galaxy_frog.adapters.generation.ollama import OllamaGenerationProvider
from galaxy_frog.application.provider_policy import ProviderCode, ProviderFailure
from galaxy_frog.application.provider_registry import local_ollama_origin, probe_ollama_models
from galaxy_frog.config import Settings
from galaxy_frog.db.workspace_run_execution import WorkspaceRunClaim, WorkspaceRunExecution
from galaxy_frog.db.workspace_runs import purge_expired_cloud_reviews
from galaxy_frog.domain.generation.models import GenerationProviderError
from galaxy_frog.domain.generation.workspace_answer import (
    WorkspaceAnswerDraft,
    WorkspaceAnswerDraftInvalid,
    WorkspaceAnswerPassage,
    WorkspaceAnswerProvider,
    validate_workspace_citations,
)
from galaxy_frog.domain.workspace_gemini import WorkspaceGeminiReview
from galaxy_frog.domain.workspace_run import RunFailure, WorkspaceRunEvidence

logger = logging.getLogger(__name__)


class WorkspaceChatWorker:
    def __init__(
        self,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession],
        provider: WorkspaceAnswerProvider,
        probe: Callable[[str], Awaitable[dict[str, str]]] = probe_ollama_models,
        *,
        heartbeat_seconds: float = 5.0,
        gemini: Callable[[WorkspaceGeminiReview], Awaitable[tuple[object, dict[str, int] | None]]]
        | None = None,
    ) -> None:
        self.settings = settings
        self.sessions = sessions
        self.provider = provider
        self.probe = probe
        self.gemini = gemini or self._gemini_request
        self.heartbeat_seconds = heartbeat_seconds
        self.allowed_creators = frozenset(
            email.casefold()
            for email in settings.workspace_creator_emails
            if settings.supabase_url and settings.supabase_publishable_key
        )

    async def run_once(self) -> bool:
        async with self.sessions.begin() as session:
            claim = await WorkspaceRunExecution(session, self.allowed_creators).claim()
        if claim is None:
            return False

        execution = asyncio.create_task(self._execute(claim))
        try:
            while True:
                done, _ = await asyncio.wait((execution,), timeout=self.heartbeat_seconds)
                if done:
                    await execution
                    return True
                async with self.sessions.begin() as session:
                    renewed = await WorkspaceRunExecution(session, self.allowed_creators).renew(
                        claim
                    )
                if not renewed:
                    return True
        finally:
            execution.cancel()
            await asyncio.gather(execution, return_exceptions=True)

    async def _execute(self, claim: WorkspaceRunClaim) -> None:
        if claim.settings.provider == "gemini":
            await self._execute_gemini(claim, fallback=False)
            return
        revision = await self._local_revision(claim)
        if revision is None and claim.settings.cloud_model:
            await self._execute_gemini(claim, fallback=True)
            return
        async with self.sessions.begin() as session:
            evidence = await WorkspaceRunExecution(session, self.allowed_creators).prepare(
                claim, revision
            )
        if evidence is None:
            return

        passages = (
            (WorkspaceAnswerPassage("E1", "text", evidence.excerpt),)
            if isinstance(evidence, WorkspaceRunEvidence)
            else tuple(
                WorkspaceAnswerPassage(item.reference, item.kind, item.excerpt) for item in evidence
            )
        )
        answer: WorkspaceAnswerDraft | None = None
        failure: RunFailure | None = None
        try:
            async with asyncio.timeout(90):
                generated = await self.provider.generate_workspace_answer(claim.question, passages)
            validate_workspace_citations(generated.draft, passages)
            if await self._local_revision(claim) == revision:
                answer = generated.draft
            else:
                failure = "model_unavailable"
        except GenerationProviderError, TimeoutError:
            failure = "dispatch_unknown"
        except WorkspaceAnswerDraftInvalid:
            failure = "answer_unverified"

        async with self.sessions.begin() as session:
            await WorkspaceRunExecution(session, self.allowed_creators).finish(
                claim, answer, failure
            )

    async def _gemini_request(
        self, review: WorkspaceGeminiReview
    ) -> tuple[object, dict[str, int] | None]:
        key = self.settings.gemini_api_key
        assert key is not None
        transport = GeminiJSON(
            key.get_secret_value(),
            review.disclosure.model,
            max_output_tokens=review.disclosure.output_token_limit,
        )
        answer = await transport.generate(review.provider_input, review.response_schema)
        return answer, transport.usage

    async def _execute_gemini(self, claim: WorkspaceRunClaim, *, fallback: bool) -> None:
        async with self.sessions.begin() as session:
            review = await WorkspaceRunExecution(session, self.allowed_creators).prepare_gemini(
                claim,
                self.settings,
                fallback=fallback,
            )
        if review is None:
            return
        answer = None
        failure: RunFailure | None = None
        usage = None
        try:
            async with asyncio.timeout(90):
                raw, usage = await self.gemini(review)
            draft = WorkspaceAnswerDraft.model_validate(raw)
            passages = tuple(
                WorkspaceAnswerPassage(item.reference, item.kind, item.excerpt)
                for item in review.prepared.passages
            )
            validate_workspace_citations(draft, passages)
            answer = draft
        except ValidationError, WorkspaceAnswerDraftInvalid:
            failure = "answer_unverified"
        except ProviderFailure as exc:
            failure = (
                "answer_unverified"
                if exc.code
                in {
                    ProviderCode.INVALID_OUTPUT,
                    ProviderCode.SAFETY_BLOCKED,
                    ProviderCode.INCOMPATIBLE,
                }
                else "provider_rejected"
                if exc.code
                in {
                    ProviderCode.AUTH_FAILED,
                    ProviderCode.QUOTA_EXHAUSTED,
                    ProviderCode.RATE_LIMITED,
                    ProviderCode.INVALID_INPUT,
                }
                else "dispatch_unknown"
            )
        except TimeoutError, OSError, GenerationProviderError:
            failure = "dispatch_unknown"
        async with self.sessions.begin() as session:
            await WorkspaceRunExecution(session, self.allowed_creators).finish(
                claim, answer, failure, usage
            )

    async def _local_revision(self, claim: WorkspaceRunClaim) -> str | None:
        model = claim.settings.model
        if model != self.settings.generation_model or not local_ollama_origin(
            self.settings.ollama_base_url
        ):
            return None
        try:
            async with asyncio.timeout(5):
                installed = await self.probe(self.settings.ollama_base_url)
        except TimeoutError:
            return None
        revision = installed.get(model) or installed.get(f"{model}:latest")
        required = {claim.settings.required_revision, self.settings.generation_model_revision} - {
            None
        }
        if not required.issubset({revision}):
            return None
        return revision


async def run_workspace_chat_worker(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    stop: asyncio.Event,
    *,
    gemini: Callable[[WorkspaceGeminiReview], Awaitable[tuple[object, dict[str, int] | None]]]
    | None = None,
) -> None:
    if not settings.workspace_auth_required:
        return
    worker = WorkspaceChatWorker(
        settings,
        sessions,
        OllamaGenerationProvider(
            base_url=settings.ollama_base_url, model=settings.generation_model
        ),
        gemini=gemini,
    )
    purge_after = datetime.min.replace(tzinfo=UTC)
    while not stop.is_set():
        try:
            now = datetime.now(UTC)
            if now >= purge_after:
                async with sessions.begin() as session:
                    await purge_expired_cloud_reviews(session, now)
                purge_after = now + timedelta(minutes=5)
            if await worker.run_once():
                continue
        except (SQLAlchemyError, OSError) as exc:
            logger.warning(
                "Workspace run polling needs PostgreSQL and the current workspace migrations (%s).",
                type(exc).__name__,
            )
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=settings.ingestion_poll_seconds)
