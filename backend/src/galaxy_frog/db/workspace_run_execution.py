"""Short, fenced transactions around the local worker's possible dispatch."""

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from galaxy_frog.application.provider_policy import ProviderFailure
from galaxy_frog.config import Settings
from galaxy_frog.db.provider_quota import reserve_quota
from galaxy_frog.db.workspace_chats import WorkspaceChatRow
from galaxy_frog.db.workspace_prepared_inputs import get_prepared_input
from galaxy_frog.db.workspace_runs import (
    WorkspaceChatRunRow,
    WorkspaceChatTurnRow,
    load_pinned_evidence,
    settle_workspace_run,
)
from galaxy_frog.domain.generation.workspace_answer import WorkspaceAnswerDraft
from galaxy_frog.domain.workspace_gemini import (
    WorkspaceGeminiGrant,
    WorkspaceGeminiReview,
    WorkspaceGeminiUnavailable,
    configuration_identity,
    workspace_gemini_review,
)
from galaxy_frog.domain.workspace_prepared_input import (
    WorkspacePreparedInputNotFound,
    WorkspacePreparedPassage,
)
from galaxy_frog.domain.workspace_run import (
    RunFailure,
    WorkspaceLocalRunSettings,
    WorkspacePassagePin,
    WorkspaceRunAttempt,
    WorkspaceRunEvidence,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextNotFound

LOCAL_LEASE = timedelta(seconds=30)
MAX_PREPARATION_CLAIMS = 3


@dataclass(frozen=True, slots=True)
class WorkspaceRunClaim:
    run_id: UUID
    lease: UUID
    question: str
    settings: WorkspaceLocalRunSettings
    owner_id: UUID
    notebook_id: UUID
    creator_email: str
    chat_id: UUID
    prepared_input_id: UUID | None
    pin: WorkspacePassagePin | None
    passage_digest: str


class WorkspaceRunExecution:
    def __init__(self, session: AsyncSession, allowed_creators: frozenset[str]) -> None:
        self.session = session
        self.allowed_creators = allowed_creators

    async def claim(self) -> WorkspaceRunClaim | None:
        run = WorkspaceChatRunRow
        turn = WorkspaceChatTurnRow
        row = (
            await self.session.execute(
                select(run, turn, WorkspaceChatRow.notebook_id)
                .join(turn, turn.id == run.turn_id)
                .join(WorkspaceChatRow, WorkspaceChatRow.id == run.chat_id)
                .where(
                    or_(
                        run.status == "queued",
                        and_(
                            run.status.in_(("preparing", "running")),
                            run.lease_until <= func.clock_timestamp(),
                        ),
                    )
                )
                .order_by(run.queued_at, run.id)
                .limit(1)
                .with_for_update(of=run, skip_locked=True)
            )
        ).one_or_none()
        if row is None:
            return None
        current, saved, notebook_id = row
        if current.dispatch_at is not None:
            self._resolve_attempt(current, "uncertain")
            settle_workspace_run(current, "uncertain", "dispatch_unknown")
            return None
        if current.claim_count >= MAX_PREPARATION_CLAIMS:
            settle_workspace_run(current, "failed", "recovery_exhausted")
            return None
        lease = uuid4()
        now = await self._clock()
        current.status = "preparing"
        current.lease = lease
        current.lease_until = now + LOCAL_LEASE
        current.claim_count += 1
        current.revision += 1
        return WorkspaceRunClaim(
            current.id,
            lease,
            saved.question,
            WorkspaceLocalRunSettings.model_validate(current.settings),
            current.owner_id,
            notebook_id,
            current.creator_email,
            current.chat_id,
            saved.prepared_input_id,
            WorkspacePassagePin.model_validate(saved.pin) if saved.pin else None,
            saved.passage_digest,
        )

    async def renew(self, claim: WorkspaceRunClaim) -> bool:
        run = WorkspaceChatRunRow
        renewed = await self.session.scalar(
            update(run)
            .where(
                run.id == claim.run_id,
                run.lease == claim.lease,
                run.status.in_(("preparing", "running")),
                run.lease_until > func.clock_timestamp(),
            )
            .values(lease_until=func.clock_timestamp() + LOCAL_LEASE)
            .returning(run.id)
        )
        return renewed is not None

    async def prepare(
        self,
        claim: WorkspaceRunClaim,
        model_revision: str | None,
    ) -> WorkspaceRunEvidence | tuple[WorkspacePreparedPassage, ...] | None:
        evidence, reason = (
            (None, "model_unavailable")
            if model_revision is None
            else await self._authorized_evidence(claim)
        )
        owned = await self._fenced(claim, dispatched=False)
        if owned is None:
            return None
        run, now = owned
        if run.authorization_expires_at <= now:
            reason = "access_changed"
        if reason is not None:
            settle_workspace_run(run, "failed", reason)
            return None
        assert evidence is not None
        if isinstance(evidence, WorkspaceRunEvidence):
            run.evidence = evidence.model_dump(mode="json")
        else:
            run.evidence_items = [item.model_dump(mode="json") for item in evidence]
        run.model_revision_at_dispatch = model_revision
        run.attempts = [
            *(run.attempts or []),
            WorkspaceRunAttempt(
                provider="ollama",
                model=claim.settings.model,
                status="possible_dispatch",
                at=now,
            ).model_dump(mode="json"),
        ]
        run.dispatch_at = now
        run.status = "running"
        run.revision += 1
        return evidence

    async def prepare_gemini(
        self,
        claim: WorkspaceRunClaim,
        settings: Settings,
        *,
        fallback: bool,
    ) -> WorkspaceGeminiReview | None:
        if not claim.prepared_input_id or not claim.settings.cloud_model:
            return None
        prepared = None
        if claim.creator_email in self.allowed_creators:
            with suppress(WorkspacePreparedInputNotFound):
                prepared = await get_prepared_input(
                    self.session,
                    owner_id=claim.owner_id,
                    notebook_id=claim.notebook_id,
                    chat_id=claim.chat_id,
                    prepared_input_id=claim.prepared_input_id,
                    lock=True,
                )
        owned = await self._fenced(claim, dispatched=False)
        if owned is None:
            return None
        run, now = owned
        if fallback:
            run.attempts = [
                WorkspaceRunAttempt(
                    provider="ollama",
                    model=claim.settings.model,
                    status="unavailable",
                    at=now,
                ).model_dump(mode="json")
            ]
        if (
            not prepared
            or prepared.availability_status != "current"
            or prepared.evidence_sha256 != claim.passage_digest
        ):
            settle_workspace_run(run, "failed", "evidence_unavailable")
            return None
        terms, key = settings.verified_workspace_gemini(), settings.gemini_api_key
        grant = (
            WorkspaceGeminiGrant.model_validate(run.cloud_approval) if run.cloud_approval else None
        )
        if (
            not terms
            or not key
            or not grant
            or terms.model != claim.settings.cloud_model
            or grant.expires_at <= now
            or run.authorization_expires_at <= now
            or grant.local_model != settings.generation_model
            or grant.local_revision != settings.generation_model_revision
            or grant.configuration_identity != configuration_identity(terms, key.get_secret_value())
            or (
                fallback
                and (
                    not settings.workspace_gemini_automatic_fallback
                    or prepared.execution.mode != "automatic"
                    or prepared.execution.automatic_policy != "local_with_cloud_fallback"
                )
            )
            or (
                not fallback
                and (
                    prepared.execution.mode != "manual"
                    or prepared.execution.manual_target is None
                    or prepared.execution.manual_target.provider != "gemini"
                    or prepared.execution.manual_target.model != terms.model
                )
            )
        ):
            settle_workspace_run(run, "failed", "cloud_review_required")
            return None
        try:
            review = workspace_gemini_review(prepared, terms, grant.expires_at)
        except WorkspaceGeminiUnavailable:
            settle_workspace_run(run, "failed", "cloud_review_required")
            return None
        if grant.request_identity != review.request_identity():
            settle_workspace_run(run, "failed", "cloud_review_required")
            return None
        project = sha256(f"gemini:{terms.project_id}".encode()).hexdigest()
        try:
            async with self.session.begin_nested():
                await reserve_quota(
                    self.session,
                    f"workspace:{claim.owner_id}",
                    terms.account_limits,
                    review.disclosure.input_token_estimate,
                )
                await reserve_quota(
                    self.session,
                    project,
                    terms.project_limits,
                    review.disclosure.input_token_estimate,
                )
                now = await self._clock()
                if (
                    grant.expires_at <= now
                    or run.authorization_expires_at <= now
                    or not run.lease_until
                    or run.lease_until <= now
                ):
                    raise WorkspaceGeminiUnavailable
        except ProviderFailure:
            settle_workspace_run(run, "failed", "cloud_quota_unavailable")
            return None
        except WorkspaceGeminiUnavailable:
            settle_workspace_run(run, "failed", "cloud_review_required")
            return None
        run.evidence_items = [passage.model_dump(mode="json") for passage in prepared.passages]
        run.attempts = [
            *(run.attempts or []),
            WorkspaceRunAttempt(
                provider="gemini",
                model=terms.model,
                status="possible_dispatch",
                at=now,
            ).model_dump(mode="json"),
        ]
        run.dispatch_at = now
        run.status = "running"
        run.revision += 1
        return review

    @staticmethod
    def _resolve_attempt(
        run: WorkspaceChatRunRow,
        status: Literal["completed", "failed", "uncertain"],
        usage: dict[str, int] | None = None,
    ) -> None:
        if run.attempts:
            last = WorkspaceRunAttempt.model_validate(run.attempts[-1])
            run.attempts = [
                *run.attempts[:-1],
                last.model_copy(
                    update={"status": status, "usage": usage},
                ).model_dump(mode="json"),
            ]

    async def finish(
        self,
        claim: WorkspaceRunClaim,
        answer: WorkspaceAnswerDraft | None,
        failure: RunFailure | None,
        usage: dict[str, int] | None = None,
    ) -> None:
        if answer is not None:
            _, failure = await self._authorized_evidence(claim)
        owned = await self._fenced(claim, dispatched=True)
        if owned is None:
            return
        run, now = owned
        if answer is not None:
            if run.authorization_expires_at <= now:
                failure = "access_changed"
            if failure is None:
                run.answer = answer.model_dump(mode="json")
        status = (
            "uncertain" if failure == "dispatch_unknown" else "failed" if failure else "completed"
        )
        self._resolve_attempt(run, status, usage)
        settle_workspace_run(run, status, failure)

    async def _fenced(
        self,
        claim: WorkspaceRunClaim,
        *,
        dispatched: bool,
    ) -> tuple[WorkspaceChatRunRow, datetime] | None:
        run = WorkspaceChatRunRow
        current = await self.session.scalar(
            select(run)
            .where(
                run.id == claim.run_id,
                run.status == ("running" if dispatched else "preparing"),
                run.lease == claim.lease,
                run.dispatch_at.is_not(None) if dispatched else run.dispatch_at.is_(None),
            )
            .with_for_update(of=run)
        )
        if current is None:
            return None
        # Withdrawal takes the dependency locks before touching the run. Check the
        # lease after both locks, since either could have been held while we waited.
        now = await self._clock()
        assert current.lease_until is not None
        if current.lease_until <= now:
            return None
        return current, now

    async def _clock(self) -> datetime:
        return (
            await self.session.execute(select(func.clock_timestamp(type_=DateTime(timezone=True))))
        ).scalar_one()

    async def _authorized_evidence(
        self,
        claim: WorkspaceRunClaim,
    ) -> tuple[
        WorkspaceRunEvidence | tuple[WorkspacePreparedPassage, ...] | None, RunFailure | None
    ]:
        if claim.creator_email not in self.allowed_creators:
            return None, "access_changed"
        if claim.prepared_input_id:
            try:
                prepared = await get_prepared_input(
                    self.session,
                    owner_id=claim.owner_id,
                    notebook_id=claim.notebook_id,
                    chat_id=claim.chat_id,
                    prepared_input_id=claim.prepared_input_id,
                    lock=True,
                )
            except WorkspacePreparedInputNotFound:
                return None, "evidence_unavailable"
            if (
                prepared.availability_status != "current"
                or prepared.evidence_sha256 != claim.passage_digest
            ):
                return None, "evidence_unavailable"
            return prepared.passages, None
        assert claim.pin is not None
        try:
            evidence, digest = await load_pinned_evidence(
                self.session, claim.owner_id, claim.notebook_id, claim.pin, lock=True
            )
        except WorkspaceTextNotFound:
            return None, "evidence_unavailable"
        if digest != claim.passage_digest:
            return None, "evidence_unavailable"
        return evidence, None
