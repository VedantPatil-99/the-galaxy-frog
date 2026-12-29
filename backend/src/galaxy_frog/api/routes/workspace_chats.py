"""Owner-checked chat library and draft endpoints."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from galaxy_frog.api.errors import ApiError
from galaxy_frog.api.routes.workspace import Creator, Repository, notebook_not_found
from galaxy_frog.api.schemas import ErrorResponse
from galaxy_frog.api.workspace_auth import prevent_workspace_caching, workspace_settings
from galaxy_frog.application.provider_registry import (
    OllamaProbeError,
    inspect_ollama_models,
    local_ollama_origin,
)
from galaxy_frog.application.workspace_run_options import (
    evaluate_workspace_run_options,
    validate_execution_for_save,
)
from galaxy_frog.config import Settings
from galaxy_frog.db.workspace_chats import WorkspaceChatRepository
from galaxy_frog.db.workspace_prepared_inputs import (
    load_notebook_source_candidates,
    validate_source_scope_for_save,
)
from galaxy_frog.db.workspace_runs import (
    WorkspaceActiveRun,
    WorkspaceRunAuthorizationExpired,
    WorkspaceRunNotFound,
    WorkspaceRunNotRetryable,
    WorkspaceRunRepository,
    WorkspaceSubmissionConflict,
    WorkspaceTemporalQuestion,
)
from galaxy_frog.domain.workspace import NotebookNotFound
from galaxy_frog.domain.workspace_chat import (
    WorkspaceChat,
    WorkspaceChatCreate,
    WorkspaceChatName,
    WorkspaceChatNotFound,
    WorkspaceChatSummary,
    WorkspaceDraftConflict,
    WorkspacePromptDraft,
)
from galaxy_frog.domain.workspace_gemini import (
    WorkspaceGeminiReview,
    WorkspaceGeminiReviewRequest,
    WorkspaceGeminiUnavailable,
)
from galaxy_frog.domain.workspace_prepared_input import (
    WorkspaceInsufficientEvidenceError,
    WorkspaceSourceScopeError,
    WorkspaceTemporalAnchorInvalidError,
    WorkspaceTemporalScopeError,
)
from galaxy_frog.domain.workspace_run import (
    WorkspaceLocalRunSettings,
    WorkspaceRunRetry,
    WorkspaceTurnsPage,
    WorkspaceTurnSubmit,
    WorkspaceTurnView,
)
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceChatPreferencesUpdate,
    WorkspacePendingRunSettings,
    WorkspacePendingRunSettingsUpdate,
    WorkspacePreferenceConflict,
    WorkspaceRunConfigurationError,
    WorkspaceRunOptionsResponse,
    WorkspaceRunSettingsConflict,
    WorkspaceRuntimeExecutionPolicy,
    WorkspaceSourceScopeConfig,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextNotFound

router = APIRouter(
    prefix="/v1/workspace/notebooks/{notebook_id}/chats",
    tags=["workspace"],
    dependencies=[Depends(prevent_workspace_caching)],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 503)},
)


class WorkspaceChatList(BaseModel):
    chats: tuple[WorkspaceChatSummary, ...]
    next_after: UUID | None


async def _authorized_chats(
    notebook_id: UUID, identity: Creator, repository: Repository
) -> AsyncGenerator[WorkspaceChatRepository]:
    try:
        await repository.get_notebook(identity.account_id, notebook_id)
    except NotebookNotFound:
        raise notebook_not_found() from None
    try:
        yield WorkspaceChatRepository(repository.session, notebook_id)
    except WorkspaceChatNotFound:
        raise ApiError(
            status_code=404,
            code="WORKSPACE_CHAT_NOT_FOUND",
            message="The requested chat is unavailable.",
            retryable=False,
        ) from None
    except WorkspaceRunNotFound:
        raise ApiError(
            status_code=404,
            code="WORKSPACE_RUN_NOT_FOUND",
            message="The requested run is unavailable.",
            retryable=False,
        ) from None
    except WorkspacePreferenceConflict:
        raise _turn_conflict(
            "WORKSPACE_PREFERENCE_CONFLICT",
            "Remembered chat preferences changed in another tab or device. Review the saved preferences before replacing them.",
        ) from None
    except WorkspaceRunSettingsConflict:
        raise _turn_conflict(
            "WORKSPACE_RUN_SETTINGS_CONFLICT",
            "Pending run settings changed in another tab or device. Review the active settings before continuing.",
        ) from None
    except WorkspaceRunConfigurationError as exc:
        raise _turn_conflict(exc.code, exc.message) from None


Chats = Annotated[WorkspaceChatRepository, Depends(_authorized_chats)]


@router.get("")
async def list_chats(
    chats: Chats, after: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> WorkspaceChatList:
    items, next_after = await chats.list(after, limit)
    return WorkspaceChatList(chats=items, next_after=next_after)


@router.post("", status_code=201)
async def create_chat(body: WorkspaceChatCreate, chats: Chats) -> WorkspaceChat:
    chat = await chats.create(body)
    await chats.session.commit()
    return chat


@router.get("/{chat_id}")
async def get_chat(chat_id: UUID, chats: Chats) -> WorkspaceChat:
    return await chats.get(chat_id)


@router.patch("/{chat_id}")
async def rename_chat(chat_id: UUID, body: WorkspaceChatName, chats: Chats) -> WorkspaceChatSummary:
    chat = await chats.rename(chat_id, body.title)
    await chats.session.commit()
    return chat


@router.put("/{chat_id}/draft", responses={409: {"model": ErrorResponse}})
async def save_draft(
    chat_id: UUID, draft: WorkspacePromptDraft, chats: Chats
) -> WorkspacePromptDraft:
    try:
        saved = await chats.save_draft(chat_id, draft)
    except WorkspaceDraftConflict:
        raise ApiError(
            status_code=409,
            code="WORKSPACE_DRAFT_CONFLICT",
            message="This draft changed in another tab or device. Review the saved version before replacing it.",
            retryable=False,
        ) from None
    await chats.session.commit()
    return saved


def _runtime_execution_policy(settings: Settings) -> WorkspaceRuntimeExecutionPolicy:
    return WorkspaceRuntimeExecutionPolicy(
        configured_local_model=settings.generation_model,
        configured_local_revision=settings.generation_model_revision,
        configured_cloud_model=settings.gemini_generation_model,
        supports_manual_cloud=settings.verified_workspace_gemini() is not None,
        supports_cloud_fallback=settings.verified_workspace_gemini() is not None
        and settings.workspace_gemini_automatic_fallback,
    )


async def _probe_local_ollama(
    settings: Settings,
) -> tuple[bool, dict[str, str] | None, str | None]:
    if not local_ollama_origin(settings.ollama_base_url):
        return False, None, None
    try:
        async with asyncio.timeout(5):
            installed = await inspect_ollama_models(settings.ollama_base_url)
    except (TimeoutError, OSError, OllamaProbeError) as exc:
        return True, None, str(exc) or "Local Ollama service is unreachable."
    return True, installed, None


@router.get("/{chat_id}/run-options")
async def get_run_options(
    chat_id: UUID, chats: Chats, request: Request, identity: Creator
) -> WorkspaceRunOptionsResponse:
    chat = await chats.get(chat_id)
    settings = workspace_settings(request)
    is_local, installed, probe_error = await _probe_local_ollama(settings)
    return evaluate_workspace_run_options(
        chat_id=chat_id,
        preferences=chat.preferences,
        pending_settings=chat.pending_settings,
        configured_local_model=settings.generation_model,
        configured_local_revision=settings.generation_model_revision,
        configured_cloud_model=settings.gemini_generation_model,
        ollama_is_local=is_local,
        installed_ollama_models=installed,
        ollama_probe_error=probe_error,
        supports_manual_cloud=settings.verified_workspace_gemini() is not None,
        supports_cloud_fallback=settings.verified_workspace_gemini() is not None
        and settings.workspace_gemini_automatic_fallback,
        cloud_credentials_configured=bool(settings.gemini_api_key),
        source_candidates=await load_notebook_source_candidates(
            chats.session, identity.account_id, chats.notebook_id, durable_only=True
        ),
    )


async def _validate_durable_scope(
    chats: Chats, identity: Creator, scope: WorkspaceSourceScopeConfig
) -> None:
    if scope.mode == "all_eligible":
        return
    if any(item.kind == "video" for item in (*scope.sources, *scope.passages)):
        raise _turn_conflict(
            "WORKSPACE_VIDEO_REPLAY_UNAVAILABLE", "Durable video replay is unavailable."
        )
    try:
        await validate_source_scope_for_save(
            chats.session, identity.account_id, chats.notebook_id, scope
        )
    except WorkspaceSourceScopeError as exc:
        raise ApiError(
            status_code=exc.status_code, code=exc.code, message=exc.message, retryable=False
        ) from None


@router.put("/{chat_id}/pending-settings", responses={409: {"model": ErrorResponse}})
async def save_pending_settings(
    chat_id: UUID,
    body: WorkspacePendingRunSettingsUpdate,
    chats: Chats,
    request: Request,
    identity: Creator,
) -> WorkspacePendingRunSettings:
    settings = workspace_settings(request)
    if body.execution is not None:
        policy = _runtime_execution_policy(settings)
        validate_execution_for_save(
            body.execution,
            configured_local_model=policy.configured_local_model,
            configured_local_revision=policy.configured_local_revision,
            configured_cloud_model=policy.configured_cloud_model,
            supports_manual_cloud=policy.supports_manual_cloud,
            supports_cloud_fallback=policy.supports_cloud_fallback,
        )
        await _validate_durable_scope(chats, identity, body.execution.source_scope)
    saved = await chats.save_pending_settings(chat_id, body)
    await chats.session.commit()
    return saved


@router.put("/{chat_id}/preferences", responses={409: {"model": ErrorResponse}})
async def save_preferences(
    chat_id: UUID,
    body: WorkspaceChatPreferencesUpdate,
    chats: Chats,
    request: Request,
    identity: Creator,
) -> WorkspaceChat:
    settings = workspace_settings(request)
    policy = _runtime_execution_policy(settings)
    validate_execution_for_save(
        body.execution,
        configured_local_model=policy.configured_local_model,
        configured_local_revision=policy.configured_local_revision,
        configured_cloud_model=policy.configured_cloud_model,
        supports_manual_cloud=policy.supports_manual_cloud,
        supports_cloud_fallback=policy.supports_cloud_fallback,
    )
    await _validate_durable_scope(chats, identity, body.execution.source_scope)
    if body.pending_passages is not None:
        await _validate_durable_scope(chats, identity, body.pending_passages.scope)
    saved = await chats.save_preferences(chat_id, body)
    await chats.session.commit()
    return saved


async def _authorized_runs(
    chats: Chats, identity: Creator
) -> AsyncGenerator[WorkspaceRunRepository]:
    try:
        yield WorkspaceRunRepository(chats.session, chats.notebook_id, identity)
    except WorkspaceSubmissionConflict:
        raise _turn_conflict(
            "WORKSPACE_SUBMISSION_CONFLICT",
            "This submission key already belongs to a different question, passage, or draft.",
        ) from None
    except WorkspaceDraftConflict:
        raise _turn_conflict(
            "WORKSPACE_DRAFT_CONFLICT", "The saved draft changed. Review it before sending."
        ) from None
    except WorkspaceTemporalQuestion:
        raise ApiError(
            status_code=422,
            code="WORKSPACE_TEMPORAL_SCOPE_REQUIRED",
            message="Choose a time-specific video workflow for this question.",
            retryable=False,
        ) from None
    except WorkspaceRunAuthorizationExpired:
        raise ApiError(
            status_code=401,
            code="WORKSPACE_AUTH_REQUIRED",
            message="Sign in again before starting a saved answer.",
            retryable=False,
        ) from None
    except WorkspaceActiveRun:
        raise _turn_conflict(
            "WORKSPACE_RUN_ACTIVE", "An answer is already in progress in this chat."
        ) from None
    except WorkspaceRunNotRetryable:
        raise _turn_conflict(
            "WORKSPACE_RUN_NOT_RETRYABLE",
            "Only a stopped, failed, or uncertain run can be retried.",
        ) from None
    except WorkspaceGeminiUnavailable:
        raise _turn_conflict(
            "WORKSPACE_GEMINI_REVIEW_REQUIRED",
            "Gemini requires a current review, verified project configuration, and available quota.",
        ) from None
    except WorkspaceSourceScopeError as exc:
        raise ApiError(
            status_code=exc.status_code, code=exc.code, message=exc.message, retryable=False
        ) from None
    except WorkspaceInsufficientEvidenceError as exc:
        raise ApiError(
            status_code=422,
            code="WORKSPACE_INSUFFICIENT_EVIDENCE",
            message=exc.message,
            retryable=False,
        ) from None
    except (WorkspaceTemporalScopeError, WorkspaceTemporalAnchorInvalidError) as exc:
        raise ApiError(
            status_code=422,
            code="WORKSPACE_TEMPORAL_SCOPE_REQUIRED",
            message=str(exc),
            retryable=False,
        ) from None
    except WorkspaceTextNotFound:
        raise _turn_conflict(
            "WORKSPACE_EVIDENCE_SELECTION_STALE",
            "This pasted-text passage is unavailable. Select an available passage.",
        ) from None


Runs = Annotated[WorkspaceRunRepository, Depends(_authorized_runs)]


@router.post("/{chat_id}/gemini-review", responses={409: {"model": ErrorResponse}})
async def review_workspace_gemini(
    chat_id: UUID, body: WorkspaceGeminiReviewRequest, runs: Runs, request: Request
) -> WorkspaceGeminiReview:
    review = await runs.prepare_cloud_review(chat_id, body, workspace_settings(request))
    await runs.session.commit()
    return review


@router.post("/{chat_id}/turns", status_code=202, responses={409: {"model": ErrorResponse}})
async def submit_workspace_turn(
    chat_id: UUID, body: WorkspaceTurnSubmit, runs: Runs, request: Request
) -> WorkspaceTurnView:
    settings = workspace_settings(request)
    turn = await runs.submit(
        chat_id,
        body,
        WorkspaceLocalRunSettings(
            model=settings.generation_model,
            required_revision=settings.generation_model_revision,
        ),
        execution_policy=_runtime_execution_policy(settings),
        cloud_settings=settings,
    )
    await runs.session.commit()
    return turn


def _turn_conflict(code: str, message: str) -> ApiError:
    return ApiError(status_code=409, code=code, message=message, retryable=False)


@router.get("/{chat_id}/turns")
async def list_workspace_turns(
    chat_id: UUID,
    runs: Runs,
    before: Annotated[int | None, Query(gt=0, le=9_007_199_254_740_991)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> WorkspaceTurnsPage:
    return await runs.list(chat_id, before, limit)


@router.get("/{chat_id}/runs/{run_id}")
async def get_workspace_run(chat_id: UUID, run_id: UUID, runs: Runs) -> WorkspaceTurnView:
    return await runs.get_run(chat_id, run_id)


@router.post("/{chat_id}/runs/{run_id}/stop")
async def stop_workspace_run(chat_id: UUID, run_id: UUID, runs: Runs) -> WorkspaceTurnView:
    turn = await runs.stop_run(chat_id, run_id)
    await runs.session.commit()
    return turn


@router.post(
    "/{chat_id}/runs/{run_id}/retry", status_code=202, responses={409: {"model": ErrorResponse}}
)
async def retry_workspace_run(
    chat_id: UUID, run_id: UUID, body: WorkspaceRunRetry, runs: Runs
) -> WorkspaceTurnView:
    turn = await runs.retry_run(chat_id, run_id, body.submission_key)
    await runs.session.commit()
    return turn
