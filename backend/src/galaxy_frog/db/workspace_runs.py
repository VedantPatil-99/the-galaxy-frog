"""Owner-scoped submission and readback of one active run per chat."""

from contextlib import suppress
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from galaxy_frog.application.provider_policy import ProviderFailure
from galaxy_frog.application.workspace_run_options import validate_execution_for_save
from galaxy_frog.config import Settings
from galaxy_frog.db.models import Base
from galaxy_frog.db.provider_quota import pacific_day, quota_rows, quota_usage, reserve_quota
from galaxy_frog.db.workspace import WorkspaceNotebookRow
from galaxy_frog.db.workspace_chats import WorkspaceChatRow
from galaxy_frog.db.workspace_prepared_inputs import (
    WorkspacePreparedInputRow,
    get_prepared_input,
    prepare_workspace_input,
)
from galaxy_frog.db.workspace_text import WorkspaceTextRepository
from galaxy_frog.domain.generation.workspace_answer import (
    WORKSPACE_ANSWER_MAX_PASSAGE_CHARS,
    WorkspaceAnswerDraft,
)
from galaxy_frog.domain.retrieval.pipeline import QueryKind
from galaxy_frog.domain.retrieval.query import analyze_query
from galaxy_frog.domain.workspace import VerifiedWorkspaceIdentity
from galaxy_frog.domain.workspace_chat import WorkspaceChatNotFound, WorkspaceDraftConflict
from galaxy_frog.domain.workspace_gemini import (
    WorkspaceGeminiGrant,
    WorkspaceGeminiReview,
    WorkspaceGeminiReviewRequest,
    WorkspaceGeminiUnavailable,
    configuration_identity,
    workspace_gemini_review,
)
from galaxy_frog.domain.workspace_prepared_input import (
    WorkspacePreparedInputNotFound,
    WorkspacePreparedInputView,
)
from galaxy_frog.domain.workspace_run import (
    ACTIVE_RUN_STATUSES,
    RETRYABLE_RUN_STATUSES,
    RunFailure,
    RunStatus,
    TerminalRunStatus,
    WorkspaceLocalRunSettings,
    WorkspacePassagePin,
    WorkspaceRunAttempt,
    WorkspaceRunEvidence,
    WorkspaceRunExecutionView,
    WorkspaceRunView,
    WorkspaceTurnsPage,
    WorkspaceTurnSubmit,
    WorkspaceTurnView,
)
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceRunExecutionConfig,
    WorkspaceRunSettingsConflict,
    WorkspaceRuntimeExecutionPolicy,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextNotFound, WorkspaceTextSource

AUTHORIZATION_LIFETIME = timedelta(minutes=10)


class WorkspaceSubmissionConflict(Exception):
    """An accepted key cannot be used for different intent."""


class WorkspaceActiveRun(Exception):
    """The chat already has an active run."""


class WorkspaceTemporalQuestion(Exception):
    """This first slice cannot resolve an event or time reference."""


class WorkspaceRunAuthorizationExpired(Exception):
    """The verified session cannot grant a bounded local run."""


class WorkspaceRunNotFound(Exception):
    """Unavailable runs have the same response across workspace scopes."""


class WorkspaceRunNotRetryable(Exception):
    """An active or completed run cannot become a retry."""


class WorkspaceChatTurnRow(Base):
    __tablename__ = "workspace_chat_turns"
    __table_args__ = (
        UniqueConstraint("chat_id", "submission_key", name="uq_workspace_turn_submission"),
        UniqueConstraint("chat_id", "sequence", name="uq_workspace_turn_sequence"),
        UniqueConstraint("chat_id", "id", name="uq_workspace_turn_chat_id"),
        Index(
            "ix_workspace_turn_pasted_text_dependency",
            text("(pin ->> 'source_id')"),
            text("(pin ->> 'version_id')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_chats.id", ondelete="CASCADE"))
    sequence: Mapped[int] = mapped_column(BigInteger)
    submission_key: Mapped[UUID]
    fingerprint: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(String(1000))
    pin: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    prepared_input_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workspace_prepared_inputs.id", ondelete="RESTRICT")
    )
    passage_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkspaceChatRunRow(Base):
    __tablename__ = "workspace_chat_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["chat_id", "turn_id"],
            ["workspace_chat_turns.chat_id", "workspace_chat_turns.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("chat_id", "id", name="uq_workspace_run_chat_id"),
        ForeignKeyConstraint(
            ["chat_id", "retry_of_run_id"],
            ["workspace_chat_runs.chat_id", "workspace_chat_runs.id"],
            name="fk_workspace_run_retry_in_chat",
        ),
        CheckConstraint(
            "status IN ('queued', 'preparing', 'running', 'completed', 'stopped', 'failed', 'uncertain')",
            name="ck_workspace_run_status",
        ),
        Index(
            "ux_workspace_chat_active_run",
            "chat_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'preparing', 'running')"),
        ),
        Index("ix_workspace_runs_queue", "status", "queued_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    turn_id: Mapped[UUID] = mapped_column(unique=True)
    chat_id: Mapped[UUID]
    retry_of_run_id: Mapped[UUID | None]
    owner_id: Mapped[UUID]
    creator_email: Mapped[str] = mapped_column(String(320))
    authorization_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    settings: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[RunStatus] = mapped_column(String(16))
    revision: Mapped[int]
    claim_count: Mapped[int] = mapped_column(server_default=text("0"))
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cloud_approval_id: Mapped[UUID | None]
    cloud_approval: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    attempts: Mapped[list[dict[str, object]] | None] = mapped_column(JSONB(none_as_null=True))
    evidence_items: Mapped[list[dict[str, object]] | None] = mapped_column(JSONB(none_as_null=True))
    model_revision_at_dispatch: Mapped[str | None] = mapped_column(String(128))
    failure: Mapped[RunFailure | None] = mapped_column(String(24))
    evidence: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    answer: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))


def settle_workspace_run(
    run: WorkspaceChatRunRow, status: TerminalRunStatus, failure: RunFailure | None = None
) -> None:
    run.status = status
    run.failure = failure
    if status != "completed":
        run.evidence_items = None
        run.evidence = None
        run.answer = None
    run.lease = None
    run.lease_until = None
    run.revision += 1


async def load_pinned_evidence(
    session: AsyncSession,
    owner_id: UUID,
    notebook_id: UUID,
    pin: WorkspacePassagePin,
    *,
    lock: bool = False,
    for_retrieval: bool = False,
) -> tuple[WorkspaceRunEvidence, str]:
    version = await WorkspaceTextRepository(session).get_version(
        owner_id, notebook_id, pin.source_id, pin.version_id, lock=lock, for_retrieval=for_retrieval
    )
    block = next((block for block in version.blocks if block.block_id == pin.block_id), None)
    if block is None:
        raise WorkspaceTextNotFound
    excerpt = block.text[:WORKSPACE_ANSWER_MAX_PASSAGE_CHARS]
    evidence = WorkspaceRunEvidence(
        source=WorkspaceTextSource.model_validate(version.model_dump()),
        block_id=block.block_id,
        start_char=block.start_char,
        end_char=block.start_char + len(excerpt),
        excerpt=excerpt,
    )
    return evidence, sha256(block.model_dump_json().encode("utf-8")).hexdigest()


class WorkspaceRunRepository:
    def __init__(
        self, session: AsyncSession, notebook_id: UUID, identity: VerifiedWorkspaceIdentity
    ) -> None:
        self.session = session
        self.notebook_id = notebook_id
        self.identity = identity

    async def get_run(self, chat_id: UUID, run_id: UUID) -> WorkspaceTurnView:
        turn, run = await self._run(chat_id, run_id)
        return await self._view(turn, run)

    async def stop_run(self, chat_id: UUID, run_id: UUID) -> WorkspaceTurnView:
        turn, run = await self._run(chat_id, run_id, lock=True)
        if run.status in ACTIVE_RUN_STATUSES:
            settle_workspace_run(run, "stopped")
        return await self._view(turn, run)

    async def retry_run(
        self, chat_id: UUID, run_id: UUID, submission_key: UUID
    ) -> WorkspaceTurnView:
        turn, run = await self._run(chat_id, run_id)
        if run.status not in RETRYABLE_RUN_STATUSES or run.cloud_approval_id is not None:
            raise WorkspaceRunNotRetryable
        return await self.submit(
            chat_id,
            WorkspaceTurnSubmit(
                submission_key=submission_key,
                question=turn.question,
                draft_revision=0,
                passage=WorkspacePassagePin.model_validate(turn.pin) if turn.pin else None,
                prepared_input_id=turn.prepared_input_id,
            ),
            WorkspaceLocalRunSettings.model_validate(run.settings),
            retry_source=(run.id, turn.passage_digest),
        )

    async def _run(
        self,
        chat_id: UUID,
        run_id: UUID,
        *,
        lock: bool = False,
    ) -> tuple[WorkspaceChatTurnRow, WorkspaceChatRunRow]:
        run, turn, chat, notebook = (
            WorkspaceChatRunRow,
            WorkspaceChatTurnRow,
            WorkspaceChatRow,
            WorkspaceNotebookRow,
        )
        query = (
            select(turn, run)
            .join(run, run.turn_id == turn.id)
            .join(chat, chat.id == run.chat_id)
            .join(notebook, notebook.id == chat.notebook_id)
            .where(
                run.id == run_id,
                chat.id == chat_id,
                notebook.id == self.notebook_id,
                run.owner_id == self.identity.account_id,
                notebook.owner_id == self.identity.account_id,
            )
        )
        pair = (
            await self.session.execute(query.with_for_update(of=run) if lock else query)
        ).one_or_none()
        if pair is None:
            raise WorkspaceRunNotFound
        saved_turn, saved_run = pair
        return saved_turn, saved_run

    async def submit(
        self,
        chat_id: UUID,
        body: WorkspaceTurnSubmit,
        settings: WorkspaceLocalRunSettings,
        *,
        retry_source: tuple[UUID, str] | None = None,
        execution_policy: WorkspaceRuntimeExecutionPolicy | None = None,
        cloud_settings: Settings | None = None,
    ) -> WorkspaceTurnView:
        chat = await self._chat(chat_id, lock=True)
        turn = WorkspaceChatTurnRow
        run = WorkspaceChatRunRow
        fingerprint = (
            body.fingerprint()
            if retry_source is None
            else sha256(f"retry:{retry_source[0]}".encode()).hexdigest()
        )
        previous = (
            await self.session.execute(
                select(turn, run)
                .join(run, run.turn_id == turn.id)
                .where(turn.chat_id == chat_id, turn.submission_key == body.submission_key)
            )
        ).one_or_none()
        if previous is not None:
            if previous[1].owner_id != self.identity.account_id:
                raise WorkspaceChatNotFound
            if previous[0].fingerprint != fingerprint:
                raise WorkspaceSubmissionConflict
            return await self._view(previous[0], previous[1])
        if analyze_query(body.question).kind == QueryKind.TEMPORAL:
            raise WorkspaceTemporalQuestion
        resolved_settings = settings
        effective_execution = WorkspaceRunExecutionConfig()
        if retry_source is None:
            if chat.draft_revision != body.draft_revision or chat.draft_text != body.question:
                raise WorkspaceDraftConflict
            if (
                body.pending_settings_revision is not None
                and chat.pending_settings_revision != body.pending_settings_revision
            ):
                raise WorkspaceRunSettingsConflict
            if execution_policy is not None:
                pending_execution = (
                    None
                    if chat.pending_settings is None
                    else WorkspaceRunExecutionConfig.model_validate(chat.pending_settings)
                )
                pref_execution = WorkspaceRunExecutionConfig.model_validate(chat.preferences)
                effective_execution = body.execution or pending_execution or pref_execution
                validate_execution_for_save(
                    effective_execution,
                    configured_local_model=execution_policy.configured_local_model,
                    configured_local_revision=execution_policy.configured_local_revision,
                    configured_cloud_model=execution_policy.configured_cloud_model,
                    supports_manual_cloud=execution_policy.supports_manual_cloud,
                    supports_cloud_fallback=execution_policy.supports_cloud_fallback,
                )
                if effective_execution.mode == "manual":
                    assert effective_execution.manual_target is not None
                    target = effective_execution.manual_target
                    resolved_settings = WorkspaceLocalRunSettings(
                        model=target.model,
                        provider=target.provider,
                        required_revision=(
                            (target.required_revision or execution_policy.configured_local_revision)
                            if target.provider == "ollama"
                            else None
                        ),
                        execution_mode="manual",
                        automatic_policy=effective_execution.automatic_policy,
                    )
                else:
                    resolved_settings = WorkspaceLocalRunSettings(
                        model=execution_policy.configured_local_model,
                        required_revision=execution_policy.configured_local_revision,
                        execution_mode="automatic",
                        automatic_policy=effective_execution.automatic_policy,
                    )
        if (
            await self.session.scalar(
                select(run.id).where(run.chat_id == chat_id, run.status.in_(ACTIVE_RUN_STATUSES))
            )
            is not None
        ):
            raise WorkspaceActiveRun
        prepared = None
        cloud_grant = None
        cloud_requested = self._cloud_requested(effective_execution)
        if cloud_requested and (body.prepared_input_id is None or cloud_settings is None):
            raise WorkspaceGeminiUnavailable
        if body.prepared_input_id is not None:
            prepared = await self._prepared(
                chat_id, body.prepared_input_id, lock=True, for_retrieval=True
            )
            if (
                prepared.availability_status != "current"
                or prepared.question != body.question
                or (retry_source is None and prepared.execution != effective_execution)
            ):
                raise WorkspaceTextNotFound
            digest = prepared.evidence_sha256
            if cloud_requested:
                assert cloud_settings is not None
                cloud_grant, cloud_model = await self._consume_cloud_review(
                    chat, body, prepared, cloud_settings
                )
                resolved_settings = resolved_settings.model_copy(
                    update={"cloud_model": cloud_model}
                )
            elif retry_source is None:
                raise WorkspaceGeminiUnavailable
        elif body.passage is None:
            prepared = await prepare_workspace_input(
                self.session,
                owner_id=self.identity.account_id,
                notebook_id=self.notebook_id,
                chat_id=chat_id,
                question=body.question,
                execution=effective_execution,
                selected_anchor_id=body.selected_anchor_id,
                lock=True,
            )
            digest = prepared.evidence_sha256
        else:
            if effective_execution.source_scope.mode != "all_eligible":
                raise WorkspaceTextNotFound
            _, digest = await load_pinned_evidence(
                self.session,
                self.identity.account_id,
                self.notebook_id,
                body.passage,
                lock=True,
                for_retrieval=True,
            )
        if retry_source is not None and digest != retry_source[1]:
            raise WorkspaceTextNotFound
        sequence = await self.session.scalar(
            select(func.max(turn.sequence)).where(turn.chat_id == chat_id)
        )
        now = datetime.now(UTC)
        expiry = self.identity.token_expires_at
        if expiry is None or expiry <= now:
            raise WorkspaceRunAuthorizationExpired
        accepted = WorkspaceChatTurnRow(
            id=uuid4(),
            chat_id=chat_id,
            sequence=(sequence or 0) + 1,
            submission_key=body.submission_key,
            fingerprint=fingerprint,
            question=body.question,
            pin=body.passage.model_dump(mode="json") if body.passage else None,
            prepared_input_id=prepared.prepared_input_id if prepared else None,
            passage_digest=digest,
            created_at=now,
        )
        queued = WorkspaceChatRunRow(
            id=uuid4(),
            turn_id=accepted.id,
            chat_id=chat_id,
            retry_of_run_id=retry_source[0] if retry_source else None,
            owner_id=self.identity.account_id,
            creator_email=self.identity.email.casefold(),
            authorization_expires_at=min(now + AUTHORIZATION_LIFETIME, expiry),
            settings=resolved_settings.model_dump(mode="json"),
            cloud_approval_id=prepared.prepared_input_id if cloud_grant and prepared else None,
            cloud_approval=cloud_grant.model_dump(mode="json") if cloud_grant else None,
            status="queued",
            revision=0,
            claim_count=0,
            queued_at=now,
        )
        self.session.add(accepted)
        await self.session.flush()
        self.session.add(queued)
        if retry_source is None:
            chat.draft_text = ""
            chat.draft_revision += 1
            if chat.pending_settings is not None:
                chat.pending_settings = None
                chat.pending_settings_revision += 1
        chat.updated_at = now
        await self.session.flush()
        return await self._view(accepted, queued)

    async def list(self, chat_id: UUID, before: int | None, limit: int) -> WorkspaceTurnsPage:
        await self._chat(chat_id)
        turn = WorkspaceChatTurnRow
        run = WorkspaceChatRunRow
        query = (
            select(turn, run)
            .join(run, run.turn_id == turn.id)
            .where(
                turn.chat_id == chat_id,
                run.owner_id == self.identity.account_id,
            )
        )
        if before is not None:
            query = query.where(turn.sequence < before)
        rows = (
            await self.session.execute(query.order_by(turn.sequence.desc()).limit(limit + 1))
        ).all()
        return WorkspaceTurnsPage(
            turns=tuple(
                [await self._view(item, current) for item, current in reversed(rows[:limit])]
            ),
            next_before=rows[limit - 1][0].sequence if len(rows) > limit else None,
        )

    async def _chat(self, chat_id: UUID, *, lock: bool = False) -> WorkspaceChatRow:
        query = (
            select(WorkspaceChatRow)
            .join(
                WorkspaceNotebookRow,
                WorkspaceNotebookRow.id == WorkspaceChatRow.notebook_id,
            )
            .where(
                WorkspaceChatRow.id == chat_id,
                WorkspaceChatRow.notebook_id == self.notebook_id,
                WorkspaceNotebookRow.owner_id == self.identity.account_id,
            )
        )
        chat = await self.session.scalar(
            query.with_for_update(of=WorkspaceChatRow) if lock else query
        )
        if chat is None:
            raise WorkspaceChatNotFound
        return chat

    @staticmethod
    def _cloud_requested(execution: WorkspaceRunExecutionConfig) -> bool:
        if execution.mode == "automatic":
            return execution.automatic_policy == "local_with_cloud_fallback"
        return execution.manual_target is not None and execution.manual_target.provider == "gemini"

    async def prepare_cloud_review(
        self,
        chat_id: UUID,
        body: WorkspaceGeminiReviewRequest,
        settings: Settings,
    ) -> WorkspaceGeminiReview:
        chat = await self._chat(chat_id, lock=True)
        terms = settings.verified_workspace_gemini()
        expiry = self.identity.token_expires_at
        now = datetime.now(UTC)
        if expiry is None or expiry <= now:
            raise WorkspaceRunAuthorizationExpired
        if chat.draft_text != body.question or chat.draft_revision != body.draft_revision:
            raise WorkspaceDraftConflict
        if chat.pending_settings_revision != body.pending_settings_revision:
            raise WorkspaceRunSettingsConflict
        execution = WorkspaceRunExecutionConfig.model_validate(
            chat.pending_settings or chat.preferences
        )
        if (
            terms is None
            or not self._cloud_requested(execution)
            or (execution.mode == "automatic" and not settings.workspace_gemini_automatic_fallback)
            or (
                execution.manual_target
                and (
                    execution.manual_target.model != terms.model
                    or execution.manual_target.required_revision is not None
                )
            )
        ):
            raise WorkspaceGeminiUnavailable
        prepared = await prepare_workspace_input(
            self.session,
            owner_id=self.identity.account_id,
            notebook_id=self.notebook_id,
            chat_id=chat_id,
            question=body.question,
            execution=execution,
            lock=True,
        )
        # A new review replaces any unaccepted review for this chat.
        await self.session.execute(
            delete(WorkspacePreparedInputRow).where(
                WorkspacePreparedInputRow.chat_id == chat_id,
                WorkspacePreparedInputRow.id != prepared.prepared_input_id,
                WorkspacePreparedInputRow.owner_id == self.identity.account_id,
                WorkspacePreparedInputRow.cloud_review.is_not(None),
            )
        )
        expires = min(now + timedelta(minutes=5), terms.verified_until, expiry)
        review = workspace_gemini_review(prepared, terms, expires)
        row = await self.session.get(WorkspacePreparedInputRow, prepared.prepared_input_id)
        assert row is not None and settings.gemini_api_key is not None
        row.cloud_review = WorkspaceGeminiGrant(
            expires_at=expires,
            draft_revision=body.draft_revision,
            pending_settings_revision=body.pending_settings_revision,
            preferences_revision=chat.preferences_revision,
            local_model=settings.generation_model,
            local_revision=settings.generation_model_revision,
            configuration_identity=configuration_identity(
                terms, settings.gemini_api_key.get_secret_value()
            ),
            request_identity=review.request_identity(),
        ).model_dump(mode="json")
        return review

    async def _consume_cloud_review(
        self,
        chat: WorkspaceChatRow,
        body: WorkspaceTurnSubmit,
        prepared: WorkspacePreparedInputView,
        settings: Settings,
    ) -> tuple[WorkspaceGeminiGrant, str]:
        terms = settings.verified_workspace_gemini()
        key = settings.gemini_api_key
        row = await self.session.get(
            WorkspacePreparedInputRow, prepared.prepared_input_id, with_for_update=True
        )
        if terms is None or key is None or row is None or not row.cloud_review:
            raise WorkspaceGeminiUnavailable
        grant = WorkspaceGeminiGrant.model_validate(row.cloud_review)
        review = workspace_gemini_review(prepared, terms, grant.expires_at)
        if (
            grant.expires_at <= datetime.now(UTC)
            or grant.draft_revision != body.draft_revision
            or grant.pending_settings_revision != chat.pending_settings_revision
            or grant.preferences_revision != chat.preferences_revision
            or grant.local_model != settings.generation_model
            or grant.local_revision != settings.generation_model_revision
            or WorkspaceRunExecutionConfig.model_validate(chat.pending_settings or chat.preferences)
            != prepared.execution
            or grant.configuration_identity != configuration_identity(terms, key.get_secret_value())
            or grant.request_identity != review.request_identity()
        ):
            raise WorkspaceGeminiUnavailable
        project = sha256(f"gemini:{terms.project_id}".encode()).hexdigest()
        now = datetime.now(UTC)
        start, reset = await pacific_day(self.session, now)
        quotas = quota_usage(await quota_rows(self.session, project, now, start), now, start, reset)
        if (
            quotas.requests_last_minute >= terms.project_limits.requests_per_minute
            or quotas.requests_today >= terms.project_limits.requests_per_day
            or quotas.reserved_input_tokens_last_minute + review.disclosure.input_token_estimate
            > terms.project_limits.input_tokens_per_minute
        ):
            raise WorkspaceGeminiUnavailable
        try:
            await reserve_quota(
                self.session,
                f"workspace-admit:{self.identity.account_id}",
                terms.account_limits,
                review.disclosure.input_token_estimate,
            )
        except ProviderFailure:
            raise WorkspaceGeminiUnavailable from None
        row.cloud_review = None
        return grant, terms.model

    async def _prepared(
        self, chat_id: UUID, input_id: UUID, *, lock: bool = False, for_retrieval: bool = False
    ) -> WorkspacePreparedInputView:
        try:
            return await get_prepared_input(
                self.session,
                owner_id=self.identity.account_id,
                notebook_id=self.notebook_id,
                chat_id=chat_id,
                prepared_input_id=input_id,
                lock=lock,
                for_retrieval=for_retrieval,
            )
        except WorkspacePreparedInputNotFound:
            raise WorkspaceTextNotFound from None

    async def _view(
        self, turn: WorkspaceChatTurnRow, run: WorkspaceChatRunRow
    ) -> WorkspaceTurnView:
        pin = WorkspacePassagePin.model_validate(turn.pin) if turn.pin else None
        status, failure = run.status, run.failure
        evidence = answer = None
        evidence_items = ()
        requested_execution = None
        prepared = None
        if turn.prepared_input_id and run.status not in ACTIVE_RUN_STATUSES:
            with suppress(WorkspaceTextNotFound):
                prepared = await self._prepared(turn.chat_id, turn.prepared_input_id)
            if prepared and prepared.availability_status == "current":
                requested_execution = prepared.execution
        if run.answer is not None and run.evidence_items is not None and turn.prepared_input_id:
            if (
                prepared
                and prepared.availability_status == "current"
                and prepared.evidence_sha256 == turn.passage_digest
                and [item.model_dump(mode="json") for item in prepared.passages]
                == run.evidence_items
            ):
                evidence_items = prepared.passages
                answer = WorkspaceAnswerDraft.model_validate(run.answer)
            else:
                status, failure = "failed", "evidence_unavailable"
        elif run.answer is not None and run.evidence is not None and pin:
            try:
                current, digest = await load_pinned_evidence(
                    self.session, self.identity.account_id, self.notebook_id, pin
                )
            except WorkspaceTextNotFound:
                digest = None
                current = None
            if digest == turn.passage_digest and current == WorkspaceRunEvidence.model_validate(
                run.evidence
            ):
                evidence = current
                answer = WorkspaceAnswerDraft.model_validate(run.answer)
            else:
                status, failure = "failed", "evidence_unavailable"
        return WorkspaceTurnView(
            turn_id=turn.id,
            sequence=turn.sequence,
            question=turn.question,
            passage=pin,
            prepared_input_id=turn.prepared_input_id,
            created_at=turn.created_at,
            run=WorkspaceRunView(
                run_id=run.id,
                status=status,
                revision=run.revision,
                settings=WorkspaceLocalRunSettings.model_validate(run.settings),
                model_revision_at_dispatch=run.model_revision_at_dispatch,
                retry_of_run_id=run.retry_of_run_id,
                execution=WorkspaceRunExecutionView(
                    claims=run.claim_count,
                    possible_dispatch_at=run.dispatch_at,
                    attempts=tuple(
                        WorkspaceRunAttempt.model_validate(item) for item in (run.attempts or [])
                    ),
                ),
                failure=failure,
                evidence=evidence,
                prepared_input_id=turn.prepared_input_id,
                evidence_items=evidence_items,
                requested_execution=requested_execution,
                answer=answer,
            ),
        )


async def purge_expired_cloud_reviews(session: AsyncSession, now: datetime) -> None:
    prepared = WorkspacePreparedInputRow
    query = delete(prepared).where(
        prepared.created_at < now - timedelta(minutes=5),
        ~select(WorkspaceChatTurnRow.id)
        .where(WorkspaceChatTurnRow.prepared_input_id == prepared.id)
        .exists(),
    )
    await session.execute(query)
