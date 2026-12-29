"""Source-scope inventory, temporal resolution, and immutable prepared evidence."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from galaxy_frog.db.models import (
    Base,
    RetrievalUnitCueRow,
    RetrievalUnitRow,
    TranscriptCueRow,
    VideoRow,
)
from galaxy_frog.db.workspace import WorkspaceNotebookRow
from galaxy_frog.db.workspace_documents import WorkspaceDocumentRow, workspace_document_summary
from galaxy_frog.db.workspace_page_ocr import WorkspacePageOCRRow
from galaxy_frog.db.workspace_sources import WorkspaceLegacySourceRow
from galaxy_frog.db.workspace_text import WorkspaceTextSourceRow, workspace_text_summary
from galaxy_frog.domain.generation.workspace_answer import (
    WORKSPACE_ANSWER_MAX_PASSAGE_CHARS,
    WORKSPACE_ANSWER_MAX_PASSAGES,
)
from galaxy_frog.domain.retrieval.errors import TemporalResolutionRequired
from galaxy_frog.domain.retrieval.pipeline import QueryKind
from galaxy_frog.domain.retrieval.query import analyze_query
from galaxy_frog.domain.retrieval.temporal import TimeWindow, parse_temporal, relative_window
from galaxy_frog.domain.workspace_documents import StoredDocumentSection, WorkspaceDocumentSource
from galaxy_frog.domain.workspace_prepared_input import (
    WorkspaceInsufficientEvidenceError,
    WorkspacePreparedAnchorChoice,
    WorkspacePreparedCueLineage,
    WorkspacePreparedInputNotFound,
    WorkspacePreparedInputView,
    WorkspacePreparedPassage,
    WorkspacePreparedSourceVersion,
    WorkspaceSourceScopeError,
    WorkspaceTemporalAnchorInvalidError,
    WorkspaceTemporalScopeError,
)
from galaxy_frog.domain.workspace_run_options import (
    WorkspaceEvidenceKind,
    WorkspaceRunExecutionConfig,
    WorkspaceRunSourceCandidate,
    WorkspaceSelectedPassage,
    WorkspaceSourceKind,
    WorkspaceSourceScopeConfig,
    WorkspaceSourceScopeTarget,
)
from galaxy_frog.domain.workspace_text import WorkspaceTextBlock, WorkspaceTextSource

_QUERY_STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "explain",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "say",
        "said",
        "show",
        "should",
        "summarize",
        "tell",
        "that",
        "the",
        "their",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)
_WORD_RE = re.compile(r"[0-9A-Za-z_]+", re.UNICODE)


class WorkspacePreparedInputRow(Base):
    __tablename__ = "workspace_prepared_inputs"
    __table_args__ = (
        Index("ix_workspace_prepared_inputs_chat_created", "chat_id", "created_at"),
        Index("ix_workspace_prepared_inputs_notebook", "notebook_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_chats.id", ondelete="CASCADE"))
    notebook_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspace_notebooks.id", ondelete="CASCADE")
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_accounts.id", ondelete="RESTRICT"))
    cloud_review: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    question: Mapped[str] = mapped_column(Text)
    question_sha256: Mapped[str] = mapped_column(String(64))
    execution_config: Mapped[dict[str, object]] = mapped_column(JSONB)
    source_versions: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    evidence_passages: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    evidence_sha256: Mapped[str] = mapped_column(String(64))
    selected_anchor: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def _sha256_json(value: object) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _passage_digest(
    *,
    kind: WorkspaceEvidenceKind,
    source_id: UUID,
    version_id: str,
    evidence_id: str,
    section_number: int | None,
    excerpt: str,
    start_char: int | None,
    end_char: int | None,
    start_ms: int | None,
    end_ms: int | None,
) -> str:
    return _sha256_json(
        [
            kind,
            str(source_id),
            version_id,
            evidence_id,
            section_number,
            excerpt,
            start_char,
            end_char,
            start_ms,
            end_ms,
        ]
    )


def _video_transcript_revision(units: Sequence[RetrievalUnitRow]) -> str:
    if not units:
        return "video:empty"
    joined = ",".join(
        f"{unit.id}:{unit.start_ms}:{unit.end_ms}"
        for unit in sorted(units, key=lambda item: (item.start_ms, item.end_ms, item.id))
    )
    digest = sha256(joined.encode("utf-8")).hexdigest()
    return f"video:{digest[:32]}"


def _text_blocks(source: WorkspaceTextSourceRow) -> tuple[WorkspaceTextBlock, ...]:
    namespace = source.version_id
    return tuple(
        WorkspaceTextBlock.from_span(namespace, source.text, span[0], span[1])
        for span in source.spans
    )


def _document_sections_blocks(
    doc: WorkspaceDocumentRow,
) -> list[tuple[int, int | None, WorkspaceTextBlock]]:
    result: list[tuple[int, int | None, WorkspaceTextBlock]] = []
    for section_number, raw in enumerate(doc.sections, start=1):
        section = StoredDocumentSection.model_validate(raw)
        text_value = section.text
        spans = section.spans
        namespace = uuid5(doc.version_id, f"section:{section_number}")
        page_number = section_number if doc.format == "pdf" else None
        for span in spans:
            block = WorkspaceTextBlock.from_span(namespace, text_value, span[0], span[1])
            result.append((section_number, page_number, block))
    return result


def _ocr_blocks(ocr: WorkspacePageOCRRow) -> tuple[WorkspaceTextBlock, ...]:
    if ocr.status != "succeeded" or not ocr.text or not ocr.spans:
        return ()
    namespace = uuid5(ocr.version_id, f"ocr:{ocr.page_number}")
    return tuple(
        WorkspaceTextBlock.from_span(namespace, ocr.text, span[0], span[1]) for span in ocr.spans
    )


async def _load_owned_sources(
    session: AsyncSession,
    owner_id: UUID,
    notebook_id: UUID,
    *,
    lock: bool = False,
    text_ids: set[UUID] | None = None,
    doc_ids: set[UUID] | None = None,
    video_ids_filter: set[UUID] | None = None,
    include_removed: bool = False,
) -> tuple[
    dict[UUID, WorkspaceTextSourceRow],
    dict[UUID, tuple[WorkspaceDocumentRow, list[WorkspacePageOCRRow]]],
    dict[
        UUID, tuple[VideoRow, list[RetrievalUnitRow], dict[str, list[WorkspacePreparedCueLineage]]]
    ],
]:
    notebook_query = select(WorkspaceNotebookRow.id).where(
        WorkspaceNotebookRow.id == notebook_id,
        WorkspaceNotebookRow.owner_id == owner_id,
    )
    if lock:
        notebook_query = notebook_query.with_for_update(read=True)
    if await session.scalar(notebook_query) is None:
        return {}, {}, {}

    text_rows: dict[UUID, WorkspaceTextSourceRow] = {}
    if text_ids is None or text_ids:
        text_stmt = select(WorkspaceTextSourceRow).where(
            WorkspaceTextSourceRow.notebook_id == notebook_id,
        )
        if not include_removed:
            text_stmt = text_stmt.where(WorkspaceTextSourceRow.removed_at.is_(None))
        if text_ids is not None:
            text_stmt = text_stmt.where(WorkspaceTextSourceRow.id.in_(text_ids))
        if lock:
            text_stmt = text_stmt.with_for_update(read=True)
        text_rows = {row.id: row for row in (await session.scalars(text_stmt)).all()}

    doc_rows: dict[UUID, tuple[WorkspaceDocumentRow, list[WorkspacePageOCRRow]]] = {}
    if doc_ids is None or doc_ids:
        doc_stmt = select(WorkspaceDocumentRow).where(
            WorkspaceDocumentRow.notebook_id == notebook_id
        )
        if doc_ids is not None:
            doc_stmt = doc_stmt.where(WorkspaceDocumentRow.id.in_(doc_ids))
        if lock:
            doc_stmt = doc_stmt.with_for_update(read=True)
        doc_list = (await session.scalars(doc_stmt)).all()
        ocr_by_version: dict[UUID, list[WorkspacePageOCRRow]] = {}
        if doc_list:
            ocr_stmt = (
                select(WorkspacePageOCRRow)
                .where(
                    WorkspacePageOCRRow.version_id.in_([doc.version_id for doc in doc_list]),
                    WorkspacePageOCRRow.status == "succeeded",
                )
                .order_by(WorkspacePageOCRRow.page_number)
            )
            if lock:
                ocr_stmt = ocr_stmt.with_for_update(read=True)
            for ocr in (await session.scalars(ocr_stmt)).all():
                ocr_by_version.setdefault(ocr.version_id, []).append(ocr)
        doc_rows = {doc.id: (doc, ocr_by_version.get(doc.version_id, [])) for doc in doc_list}

    video_map: dict[
        UUID,
        tuple[VideoRow, list[RetrievalUnitRow], dict[str, list[WorkspacePreparedCueLineage]]],
    ] = {}
    if video_ids_filter is None or video_ids_filter:
        video_stmt = (
            select(VideoRow)
            .join(WorkspaceLegacySourceRow, WorkspaceLegacySourceRow.video_id == VideoRow.id)
            .where(WorkspaceLegacySourceRow.notebook_id == notebook_id)
        )
        if video_ids_filter is not None:
            video_stmt = video_stmt.where(VideoRow.id.in_(video_ids_filter))
        if lock:
            video_stmt = video_stmt.with_for_update(read=True)
        videos = (await session.scalars(video_stmt)).all()
        if videos:
            video_ids = [video.id for video in videos]
            units = (
                await session.scalars(
                    select(RetrievalUnitRow)
                    .where(RetrievalUnitRow.video_id.in_(video_ids))
                    .order_by(
                        RetrievalUnitRow.start_ms,
                        RetrievalUnitRow.end_ms,
                        RetrievalUnitRow.id,
                    )
                )
            ).all()
            cue_rows = (
                await session.execute(
                    select(
                        RetrievalUnitCueRow.retrieval_unit_id,
                        TranscriptCueRow.video_id,
                        TranscriptCueRow.id,
                        TranscriptCueRow.origin,
                        TranscriptCueRow.track_id,
                        TranscriptCueRow.transcription_run_id,
                    )
                    .join(TranscriptCueRow, TranscriptCueRow.id == RetrievalUnitCueRow.cue_id)
                    .where(TranscriptCueRow.video_id.in_(video_ids))
                    .order_by(RetrievalUnitCueRow.cue_order)
                )
            ).all()
            cues_by_unit: dict[tuple[UUID, str], list[WorkspacePreparedCueLineage]] = {}
            for unit_id, video_id, cue_id, origin, track_id, tr_id in cue_rows:
                cues_by_unit.setdefault((video_id, unit_id), []).append(
                    WorkspacePreparedCueLineage(
                        cue_id=cue_id,
                        origin="asr" if origin == "asr" else "caption",
                        track_id=track_id,
                        transcription_run_id=tr_id,
                    )
                )
            units_by_video: dict[UUID, list[RetrievalUnitRow]] = {}
            unit_cues_by_video: dict[UUID, dict[str, list[WorkspacePreparedCueLineage]]] = {}
            for unit in units:
                lineages = cues_by_unit.get((unit.video_id, unit.id), [])
                if not lineages:
                    continue
                units_by_video.setdefault(unit.video_id, []).append(unit)
                unit_cues_by_video.setdefault(unit.video_id, {})[unit.id] = lineages
            for video in videos:
                video_map[video.id] = (
                    video,
                    units_by_video.get(video.id, []),
                    unit_cues_by_video.get(video.id, {}),
                )

    return text_rows, doc_rows, video_map


async def load_notebook_source_candidates(
    session: AsyncSession,
    owner_id: UUID,
    notebook_id: UUID,
    *,
    durable_only: bool = False,
) -> tuple[WorkspaceRunSourceCandidate, ...]:
    owned = await session.scalar(
        select(WorkspaceNotebookRow.id).where(
            WorkspaceNotebookRow.id == notebook_id,
            WorkspaceNotebookRow.owner_id == owner_id,
        )
    )
    if owned is None:
        return ()

    candidates: list[WorkspaceRunSourceCandidate] = []
    text_rows = (
        await session.execute(
            select(
                WorkspaceTextSourceRow.id,
                WorkspaceTextSourceRow.version_id,
                WorkspaceTextSourceRow.title,
                WorkspaceTextSourceRow.format,
                func.jsonb_array_length(WorkspaceTextSourceRow.spans).label("passage_count"),
            ).where(
                WorkspaceTextSourceRow.notebook_id == notebook_id,
                WorkspaceTextSourceRow.removed_at.is_(None),
            )
        )
    ).all()
    for source_id, version_id, title, fmt, count in text_rows:
        candidates.append(
            WorkspaceRunSourceCandidate(
                kind="text",
                source_id=source_id,
                title=title,
                version_id=str(version_id),
                eligible=count > 0,
                ineligible_reason=None if count > 0 else "Pasted text contains no passages.",
                passage_count=count,
                subtitle=f"{fmt.upper()} · {count} passage(s)",
            )
        )

    doc_rows = (
        await session.execute(
            text("""
                SELECT d.id, d.version_id, d.filename, d.format,
                    COALESCE((
                        SELECT sum(jsonb_array_length(sec -> 'spans'))::int
                        FROM jsonb_array_elements(d.sections) AS sec
                    ), 0) AS doc_count,
                    COALESCE((
                        SELECT sum(jsonb_array_length(p.spans))::int
                        FROM workspace_page_ocr p
                        WHERE p.version_id = d.version_id AND p.status = 'succeeded'
                    ), 0) AS ocr_count
                FROM workspace_documents d
                WHERE d.notebook_id = :notebook_id
            """),
            {"notebook_id": notebook_id},
        )
    ).all()
    for doc_id, version_id, filename, fmt, doc_count, ocr_count in doc_rows:
        total = int(doc_count) + int(ocr_count)
        candidates.append(
            WorkspaceRunSourceCandidate(
                kind="document",
                source_id=doc_id,
                title=filename,
                version_id=str(version_id),
                eligible=total > 0,
                ineligible_reason=(
                    None if total > 0 else "Document has no extracted text or completed OCR pages."
                ),
                passage_count=total,
                subtitle=f"{fmt.upper()} · {total} passage(s)",
            )
        )

    video_rows = (
        await session.execute(
            text("""
                SELECT v.id, v.title,
                    COUNT(valid_u.id)::int AS unit_count,
                    CASE WHEN COUNT(valid_u.id) = 0 THEN 'video:empty'
                         ELSE 'video:' || substring(
                            encode(sha256(convert_to(
                                COALESCE(string_agg(
                                    valid_u.id || ':' || valid_u.start_ms || ':' || valid_u.end_ms,
                                    ',' ORDER BY valid_u.start_ms, valid_u.end_ms, valid_u.id
                                ), ''),
                                'UTF8'
                            )), 'hex')
                            FROM 1 FOR 32
                         )
                    END AS version_id
                FROM workspace_legacy_sources s
                JOIN videos v ON v.id = s.video_id
                LEFT JOIN LATERAL (
                    SELECT u.id, u.start_ms, u.end_ms
                    FROM retrieval_units u
                    WHERE u.video_id = v.id
                      AND EXISTS (
                          SELECT 1
                          FROM retrieval_unit_cues l
                          JOIN transcript_cues c ON c.id = l.cue_id
                          WHERE l.retrieval_unit_id = u.id AND c.video_id = u.video_id
                      )
                ) valid_u ON true
                WHERE s.notebook_id = :notebook_id
                GROUP BY v.id, v.title
            """),
            {"notebook_id": notebook_id},
        )
    ).all()
    for video_id, title, unit_count, version_id in video_rows:
        candidates.append(
            WorkspaceRunSourceCandidate(
                kind="video",
                source_id=video_id,
                title=title,
                version_id=str(version_id),
                eligible=unit_count > 0 and not durable_only,
                ineligible_reason=(
                    "Durable video replay is unavailable."
                    if durable_only
                    else None
                    if unit_count > 0
                    else "Video has no indexed transcript passages yet."
                ),
                passage_count=int(unit_count),
                subtitle=f"Video · {int(unit_count)} passage(s)",
            )
        )

    candidates.sort(key=lambda item: (item.title.casefold(), item.kind, str(item.source_id)))
    return tuple(candidates)


def _scope_filter_ids(
    source_scope: WorkspaceSourceScopeConfig,
) -> tuple[set[UUID] | None, set[UUID] | None, set[UUID] | None]:
    if source_scope.mode == "all_eligible":
        return None, None, None
    t_ids: set[UUID] = set()
    d_ids: set[UUID] = set()
    v_ids: set[UUID] = set()
    if source_scope.mode == "specific_sources":
        for target in source_scope.sources:
            if target.kind == "text":
                t_ids.add(target.source_id)
            elif target.kind == "document":
                d_ids.add(target.source_id)
            else:
                v_ids.add(target.source_id)
        return t_ids, d_ids, v_ids
    for item in source_scope.passages:
        if item.kind == "text":
            t_ids.add(item.source_id)
        elif item.kind in {"document", "page_ocr"}:
            d_ids.add(item.source_id)
        else:
            v_ids.add(item.source_id)
    return t_ids, d_ids, v_ids


async def validate_source_scope_for_save(
    session: AsyncSession,
    owner_id: UUID,
    notebook_id: UUID,
    source_scope: WorkspaceSourceScopeConfig,
) -> None:
    if source_scope.mode == "all_eligible":
        return
    candidates = await load_notebook_source_candidates(session, owner_id, notebook_id)
    by_key = {(item.kind, item.source_id): item for item in candidates}
    if source_scope.mode == "specific_sources":
        for target in source_scope.sources:
            candidate = by_key.get((target.kind, target.source_id))
            if candidate is None or not candidate.eligible:
                raise WorkspaceSourceScopeError(
                    "WORKSPACE_SOURCE_SCOPE_UNAVAILABLE",
                    "One or more selected sources are removed, unauthorized, or have no indexed evidence.",
                    status_code=409,
                )
            if (
                target.expected_version_id is not None
                and target.expected_version_id != candidate.version_id
            ):
                raise WorkspaceSourceScopeError(
                    "WORKSPACE_EVIDENCE_SELECTION_STALE",
                    "A selected source changed version. Refresh options and re-select.",
                    status_code=409,
                )
        return
    t_ids, d_ids, v_ids = _scope_filter_ids(source_scope)
    text_rows, doc_rows, video_map = await _load_owned_sources(
        session, owner_id, notebook_id, text_ids=t_ids, doc_ids=d_ids, video_ids_filter=v_ids
    )
    for item in source_scope.passages:
        if _resolve_passage_candidate(item, text_rows, doc_rows, video_map) is None:
            raise WorkspaceSourceScopeError(
                "WORKSPACE_EVIDENCE_SELECTION_STALE",
                "One or more selected passages were removed, changed version, or are unavailable.",
                status_code=409,
            )


class _ScopedCandidate:
    def __init__(
        self,
        *,
        kind: WorkspaceEvidenceKind,
        source_kind: WorkspaceSourceKind,
        source_id: UUID,
        version_id: str,
        source_title: str,
        source_content_sha256: str,
        source: WorkspaceTextSource | WorkspaceDocumentSource | None = None,
        evidence_id: str,
        text: str,
        section_number: int | None = None,
        page_number: int | None = None,
        start_char: int | None = None,
        end_char: int | None = None,
        start_ms: int | None = None,
        end_ms: int | None = None,
        cues: tuple[WorkspacePreparedCueLineage, ...] = (),
    ) -> None:
        self.kind: WorkspaceEvidenceKind = kind
        self.source_kind: WorkspaceSourceKind = source_kind
        self.source_id = source_id
        self.version_id = version_id
        self.source_title = source_title
        self.source_content_sha256 = source_content_sha256
        self.source = source
        self.evidence_id = evidence_id
        self.text = text
        self.section_number = section_number
        self.page_number = page_number
        self.start_char = start_char
        self.end_char = end_char
        self.start_ms = start_ms
        self.end_ms = end_ms
        self.cues = cues

    def to_prepared(self, reference: str) -> WorkspacePreparedPassage:
        excerpt = self.text[:WORKSPACE_ANSWER_MAX_PASSAGE_CHARS]
        end_char = self.start_char + len(excerpt) if self.start_char is not None else self.end_char
        return WorkspacePreparedPassage(
            reference=reference,
            kind=self.kind,
            source_id=self.source_id,
            version_id=self.version_id,
            evidence_id=self.evidence_id,
            title=self.source_title,
            source=self.source,
            section_number=self.section_number,
            page_number=self.page_number,
            start_char=self.start_char,
            end_char=end_char,
            start_ms=self.start_ms,
            end_ms=self.end_ms,
            cues=self.cues,
            excerpt=excerpt,
            passage_sha256=_passage_digest(
                kind=self.kind,
                source_id=self.source_id,
                version_id=self.version_id,
                evidence_id=self.evidence_id,
                section_number=self.section_number,
                excerpt=excerpt,
                start_char=self.start_char,
                end_char=end_char,
                start_ms=self.start_ms,
                end_ms=self.end_ms,
            ),
        )


def _resolve_passage_candidate(
    item: WorkspaceSelectedPassage,
    text_rows: dict[UUID, WorkspaceTextSourceRow],
    doc_rows: dict[UUID, tuple[WorkspaceDocumentRow, list[WorkspacePageOCRRow]]],
    video_map: dict[
        UUID, tuple[VideoRow, list[RetrievalUnitRow], dict[str, list[WorkspacePreparedCueLineage]]]
    ],
) -> _ScopedCandidate | None:
    if item.kind == "text":
        row = text_rows.get(item.source_id)
        if row is None or str(row.version_id) != item.version_id:
            return None
        block = next((b for b in _text_blocks(row) if str(b.block_id) == item.evidence_id), None)
        if block is None:
            return None
        return _ScopedCandidate(
            kind="text",
            source_kind="text",
            source_id=row.id,
            version_id=str(row.version_id),
            source_title=row.title,
            source_content_sha256=row.content_sha256,
            source=workspace_text_summary(row),
            evidence_id=str(block.block_id),
            text=block.text,
            start_char=block.start_char,
            end_char=block.end_char,
        )
    if item.kind in {"document", "page_ocr"}:
        pair = doc_rows.get(item.source_id)
        if pair is None:
            return None
        doc, ocrs = pair
        if str(doc.version_id) != item.version_id:
            return None
        if item.kind == "document":
            match = next(
                (
                    (sec, page, b)
                    for sec, page, b in _document_sections_blocks(doc)
                    if sec == item.section_number and str(b.block_id) == item.evidence_id
                ),
                None,
            )
            if match is None:
                return None
            sec, page, block = match
            return _ScopedCandidate(
                kind="document",
                source_kind="document",
                source_id=doc.id,
                version_id=str(doc.version_id),
                source_title=doc.filename,
                source_content_sha256=doc.file_sha256,
                source=workspace_document_summary(doc),
                evidence_id=str(block.block_id),
                text=block.text,
                section_number=sec,
                page_number=page,
                start_char=block.start_char,
                end_char=block.end_char,
            )
        ocr_row = next((o for o in ocrs if o.page_number == item.section_number), None)
        if ocr_row is None:
            return None
        block = next(
            (b for b in _ocr_blocks(ocr_row) if str(b.block_id) == item.evidence_id),
            None,
        )
        if block is None:
            return None
        return _ScopedCandidate(
            kind="page_ocr",
            source_kind="document",
            source_id=doc.id,
            version_id=str(doc.version_id),
            source_title=doc.filename,
            source_content_sha256=doc.file_sha256,
            source=workspace_document_summary(doc),
            evidence_id=str(block.block_id),
            text=block.text,
            section_number=ocr_row.page_number,
            page_number=ocr_row.page_number,
            start_char=block.start_char,
            end_char=block.end_char,
        )
    video_entry = video_map.get(item.source_id)
    if video_entry is None:
        return None
    video, units, cues_by_unit = video_entry
    video_rev = _video_transcript_revision(units)
    if item.version_id not in {video_rev, "video"}:
        return None
    unit = next((u for u in units if u.id == item.evidence_id), None)
    if unit is None:
        return None
    cues = tuple(cues_by_unit.get(unit.id, ()))
    if not cues:
        return None
    return _ScopedCandidate(
        kind="video",
        source_kind="video",
        source_id=video.id,
        version_id=video_rev,
        source_title=video.title,
        source_content_sha256=video_rev.removeprefix("video:").ljust(64, "0")[:64],
        evidence_id=unit.id,
        text=unit.text,
        start_ms=unit.start_ms,
        end_ms=unit.end_ms,
        cues=cues,
    )


def _candidates_for_sources(
    allowed_targets: Sequence[WorkspaceSourceScopeTarget],
    text_rows: dict[UUID, WorkspaceTextSourceRow],
    doc_rows: dict[UUID, tuple[WorkspaceDocumentRow, list[WorkspacePageOCRRow]]],
    video_map: dict[
        UUID, tuple[VideoRow, list[RetrievalUnitRow], dict[str, list[WorkspacePreparedCueLineage]]]
    ],
) -> tuple[list[_ScopedCandidate], list[WorkspacePreparedSourceVersion]]:
    candidates: list[_ScopedCandidate] = []
    versions: list[WorkspacePreparedSourceVersion] = []
    for target in allowed_targets:
        if target.kind == "text":
            row = text_rows[target.source_id]
            versions.append(
                WorkspacePreparedSourceVersion(
                    kind="text",
                    source_id=row.id,
                    version_id=str(row.version_id),
                    title=row.title,
                    content_sha256=row.content_sha256,
                )
            )
            for block in _text_blocks(row):
                candidates.append(
                    _ScopedCandidate(
                        kind="text",
                        source_kind="text",
                        source_id=row.id,
                        version_id=str(row.version_id),
                        source_title=row.title,
                        source_content_sha256=row.content_sha256,
                        source=workspace_text_summary(row),
                        evidence_id=str(block.block_id),
                        text=block.text,
                        start_char=block.start_char,
                        end_char=block.end_char,
                    )
                )
        elif target.kind == "document":
            doc, ocrs = doc_rows[target.source_id]
            versions.append(
                WorkspacePreparedSourceVersion(
                    kind="document",
                    source_id=doc.id,
                    version_id=str(doc.version_id),
                    title=doc.filename,
                    content_sha256=doc.file_sha256,
                )
            )
            for sec, page, block in _document_sections_blocks(doc):
                candidates.append(
                    _ScopedCandidate(
                        kind="document",
                        source_kind="document",
                        source_id=doc.id,
                        version_id=str(doc.version_id),
                        source_title=doc.filename,
                        source_content_sha256=doc.file_sha256,
                        source=workspace_document_summary(doc),
                        evidence_id=str(block.block_id),
                        text=block.text,
                        section_number=sec,
                        page_number=page,
                        start_char=block.start_char,
                        end_char=block.end_char,
                    )
                )
            for ocr in ocrs:
                for block in _ocr_blocks(ocr):
                    candidates.append(
                        _ScopedCandidate(
                            kind="page_ocr",
                            source_kind="document",
                            source_id=doc.id,
                            version_id=str(doc.version_id),
                            source_title=doc.filename,
                            source_content_sha256=doc.file_sha256,
                            source=workspace_document_summary(doc),
                            evidence_id=str(block.block_id),
                            text=block.text,
                            section_number=ocr.page_number,
                            page_number=ocr.page_number,
                            start_char=block.start_char,
                            end_char=block.end_char,
                        )
                    )
        else:
            video, units, cues_by_unit = video_map[target.source_id]
            video_rev = _video_transcript_revision(units)
            versions.append(
                WorkspacePreparedSourceVersion(
                    kind="video",
                    source_id=video.id,
                    version_id=video_rev,
                    title=video.title,
                    content_sha256=video_rev.removeprefix("video:").ljust(64, "0")[:64],
                )
            )
            for unit in units:
                cues = tuple(cues_by_unit.get(unit.id, ()))
                if not cues:
                    continue
                candidates.append(
                    _ScopedCandidate(
                        kind="video",
                        source_kind="video",
                        source_id=video.id,
                        version_id=video_rev,
                        source_title=video.title,
                        source_content_sha256=video_rev.removeprefix("video:").ljust(64, "0")[:64],
                        evidence_id=unit.id,
                        text=unit.text,
                        start_ms=unit.start_ms,
                        end_ms=unit.end_ms,
                        cues=cues,
                    )
                )
    return candidates, versions


def _meaningful_tokens(text_value: str) -> list[str]:
    seen: dict[str, None] = {}
    for match in _WORD_RE.finditer(text_value.casefold()):
        token = match.group(0)
        if token in _QUERY_STOP_WORDS or len(token) < 2:
            continue
        seen[token] = None
    return list(seen)


def _video_temporal_anchors(
    video_ids: Sequence[UUID],
    video_map: dict[
        UUID, tuple[VideoRow, list[RetrievalUnitRow], dict[str, list[WorkspacePreparedCueLineage]]]
    ],
    event: str,
) -> tuple[WorkspacePreparedAnchorChoice, ...]:
    literal_re = re.compile(r"(?<!\w)" + re.escape(event) + r"(?!\w)", re.I)
    literal_hits: list[tuple[int, WorkspacePreparedAnchorChoice]] = []
    event_tokens = set(_meaningful_tokens(event))
    semantic_hits: list[tuple[int, WorkspacePreparedAnchorChoice]] = []

    for video_id in sorted(video_ids, key=str):
        entry = video_map.get(video_id)
        if entry is None:
            continue
        video, units, _ = entry
        for unit in units:
            if literal_re.search(unit.text):
                identity = "\x1f".join(
                    (str(video.id), event.casefold(), str(unit.start_ms), str(unit.end_ms), unit.id)
                )
                literal_hits.append(
                    (
                        unit.start_ms,
                        WorkspacePreparedAnchorChoice(
                            anchor_id=sha256(identity.encode("utf-8")).hexdigest(),
                            source_id=video.id,
                            source_title=video.title,
                            start_ms=unit.start_ms,
                            end_ms=unit.end_ms,
                            text=unit.text[:400],
                            match_kind="literal",
                        ),
                    )
                )
            elif event_tokens:
                unit_tokens = set(_meaningful_tokens(unit.text))
                overlap = len(event_tokens & unit_tokens)
                # Also match morphological prefixes (>= 4 chars) to surface genuine semantic suggestions.
                prefix_overlap = sum(
                    1
                    for et in event_tokens
                    if len(et) >= 4
                    and any(
                        ut.startswith(et[:4]) or et.startswith(ut[:4])
                        for ut in unit_tokens
                        if len(ut) >= 4
                    )
                )
                score = overlap * 2 + prefix_overlap
                if score > 0:
                    identity = "\x1f".join(
                        (
                            str(video.id),
                            event.casefold(),
                            str(unit.start_ms),
                            str(unit.end_ms),
                            unit.id,
                        )
                    )
                    semantic_hits.append(
                        (
                            -score,
                            WorkspacePreparedAnchorChoice(
                                anchor_id=sha256(identity.encode("utf-8")).hexdigest(),
                                source_id=video.id,
                                source_title=video.title,
                                start_ms=unit.start_ms,
                                end_ms=unit.end_ms,
                                text=unit.text[:400],
                                match_kind="semantic",
                            ),
                        )
                    )

    if literal_hits:
        literal_hits.sort(key=lambda pair: (pair[0], str(pair[1].source_id), pair[1].anchor_id))
        return tuple(choice for _, choice in literal_hits[:5])

    semantic_hits.sort(
        key=lambda pair: (pair[0], pair[1].start_ms, str(pair[1].source_id), pair[1].anchor_id)
    )
    return tuple(choice for _, choice in semantic_hits[:5])


def _score_candidate(
    candidate: _ScopedCandidate, tokens: list[str], normalized_query: str
) -> tuple[int, int]:
    lowered = candidate.text.casefold()
    candidate_tokens = set(_WORD_RE.findall(lowered))
    exact_token_hits = sum(1 for token in tokens if token in candidate_tokens)
    phrase_bonus = (
        10 if len(normalized_query) >= 4 and normalized_query.casefold() in lowered else 0
    )
    return exact_token_hits, phrase_bonus


async def prepare_workspace_input(
    session: AsyncSession,
    *,
    owner_id: UUID,
    notebook_id: UUID,
    chat_id: UUID,
    question: str,
    execution: WorkspaceRunExecutionConfig,
    selected_anchor_id: str | None = None,
    lock: bool = False,
) -> WorkspacePreparedInputView:
    scope = execution.source_scope
    if analyze_query(question).kind == QueryKind.TEMPORAL or selected_anchor_id is not None:
        raise WorkspaceTemporalScopeError("Use a time-specific video workflow for this question.")
    if any(item.kind == "video" for item in (*scope.sources, *scope.passages)):
        raise WorkspaceSourceScopeError(
            "WORKSPACE_VIDEO_REPLAY_UNAVAILABLE", "Durable video replay is unavailable."
        )
    t_ids, d_ids, _ = _scope_filter_ids(scope)
    text_rows, doc_rows, video_map = await _load_owned_sources(
        session,
        owner_id,
        notebook_id,
        lock=lock,
        text_ids=t_ids,
        doc_ids=d_ids,
        video_ids_filter=set(),
    )
    chosen_candidates: list[_ScopedCandidate] = []
    source_versions: list[WorkspacePreparedSourceVersion] = []

    if scope.mode == "selected_passages":
        seen_versions: dict[tuple[WorkspaceSourceKind, UUID], WorkspacePreparedSourceVersion] = {}
        for item in scope.passages:
            resolved = _resolve_passage_candidate(item, text_rows, doc_rows, video_map)
            if resolved is None:
                raise WorkspaceSourceScopeError(
                    "WORKSPACE_EVIDENCE_SELECTION_STALE",
                    "One or more selected passages are unavailable, removed, or changed version.",
                    status_code=409,
                )
            chosen_candidates.append(resolved)
            key = (resolved.source_kind, resolved.source_id)
            if key not in seen_versions:
                seen_versions[key] = WorkspacePreparedSourceVersion(
                    kind=resolved.source_kind,
                    source_id=resolved.source_id,
                    version_id=resolved.version_id,
                    title=resolved.source_title,
                    content_sha256=resolved.source_content_sha256,
                )
        scoped_video_ids = [item.source_id for item in scope.passages if item.kind == "video"]
        source_versions = list(seen_versions.values())
    else:
        eligible_targets: list[WorkspaceSourceScopeTarget] = []
        if scope.mode == "all_eligible":
            for source in text_rows.values():
                if len(source.spans) > 0:
                    eligible_targets.append(
                        WorkspaceSourceScopeTarget(kind="text", source_id=source.id)
                    )
            for doc, ocrs in doc_rows.values():
                has_text = any(
                    StoredDocumentSection.model_validate(sec).spans for sec in doc.sections
                )
                has_ocr = any(bool(ocr.spans) for ocr in ocrs)
                if has_text or has_ocr:
                    eligible_targets.append(
                        WorkspaceSourceScopeTarget(kind="document", source_id=doc.id)
                    )
            for video, units, _ in video_map.values():
                if units:
                    eligible_targets.append(
                        WorkspaceSourceScopeTarget(kind="video", source_id=video.id)
                    )
            if not eligible_targets:
                raise WorkspaceSourceScopeError(
                    "WORKSPACE_SOURCE_SCOPE_EMPTY",
                    "Add or process at least one eligible source before preparing an answer.",
                    status_code=422,
                )
        else:
            candidates = await load_notebook_source_candidates(session, owner_id, notebook_id)
            by_key = {(item.kind, item.source_id): item for item in candidates}
            for target in scope.sources:
                candidate = by_key.get((target.kind, target.source_id))
                if candidate is None or not candidate.eligible:
                    raise WorkspaceSourceScopeError(
                        "WORKSPACE_SOURCE_SCOPE_UNAVAILABLE",
                        "One or more selected sources are removed, unauthorized, or have no indexed evidence.",
                        status_code=409,
                    )
                if (
                    target.expected_version_id is not None
                    and target.expected_version_id != candidate.version_id
                ):
                    raise WorkspaceSourceScopeError(
                        "WORKSPACE_EVIDENCE_SELECTION_STALE",
                        "A selected source changed version since it was picked. Update Source scope.",
                        status_code=409,
                    )
                eligible_targets.append(target)

        chosen_candidates, all_scope_versions = _candidates_for_sources(
            eligible_targets, text_rows, doc_rows, video_map
        )
        scoped_video_ids = [
            target.source_id for target in eligible_targets if target.kind == "video"
        ]
        source_versions = all_scope_versions

    # Temporal scope resolution: never widen an unresolved event to unrestricted search
    # and never auto-select a semantic suggestion (even when only 1 suggestion exists).
    analysis = analyze_query(question)
    resolved_window: TimeWindow | None = None
    selected_anchor: WorkspacePreparedAnchorChoice | None = None
    temporal_text_query = analysis.normalized

    if analysis.kind == QueryKind.TEMPORAL:
        try:
            intent = parse_temporal(analysis)
        except TemporalResolutionRequired as exc:
            raise WorkspaceTemporalScopeError(str(exc), status="anchor_unresolved") from None

        if scope.mode == "selected_passages" and intent.event is not None:
            raise WorkspaceTemporalScopeError(
                "Choose a video source scope or rewrite without an unresolved event constraint.",
                status="anchor_unresolved",
            )
        if not scoped_video_ids:
            raise WorkspaceTemporalScopeError(
                "Temporal questions require at least one eligible video transcript in Source scope.",
                status="anchor_unresolved",
            )

        if intent.event is not None:
            anchors = _video_temporal_anchors(scoped_video_ids, video_map, intent.event)
            if selected_anchor_id is not None:
                matched_anchor = next(
                    (item for item in anchors if item.anchor_id == selected_anchor_id), None
                )
                if matched_anchor is None:
                    raise WorkspaceTemporalAnchorInvalidError(
                        "Select a current moment suggestion from the authorized video scope."
                    )
                selected_anchor = matched_anchor
            elif len(anchors) == 1 and anchors[0].match_kind == "literal":
                selected_anchor = anchors[0]
            else:
                raise WorkspaceTemporalScopeError(
                    (
                        "Select one moment suggestion to resolve this temporal question."
                        if anchors
                        else "No moment in the selected video scope matched that temporal event."
                    ),
                    anchors=anchors,
                    status="anchor_selection_required" if anchors else "anchor_unresolved",
                )
            resolved_window = relative_window(
                intent.relation, selected_anchor.start_ms, selected_anchor.end_ms
            )
            chosen_candidates = [
                item
                for item in chosen_candidates
                if item.kind == "video" and item.source_id == selected_anchor.source_id
            ]
        else:
            resolved_window = intent.window
            chosen_candidates = [item for item in chosen_candidates if item.kind == "video"]

        assert resolved_window is not None
        chosen_candidates = [
            item
            for item in chosen_candidates
            if item.start_ms is not None
            and item.end_ms is not None
            and resolved_window.overlaps(item.start_ms, item.end_ms)
        ]
        temporal_text_query = intent.text_query

    elif selected_anchor_id is not None:
        raise WorkspaceTemporalAnchorInvalidError(
            "A temporal anchor cannot be attached to a non-temporal question."
        )

    final_candidates: list[_ScopedCandidate]
    if scope.mode == "selected_passages":
        if not chosen_candidates:
            raise WorkspaceInsufficientEvidenceError(
                "None of the selected passages fell inside the requested temporal window."
            )
        final_candidates = chosen_candidates[:WORKSPACE_ANSWER_MAX_PASSAGES]
    elif resolved_window is not None and not temporal_text_query:
        if not chosen_candidates:
            raise WorkspaceInsufficientEvidenceError(
                "No video transcript passages fell inside the requested temporal window."
            )
        final_candidates = sorted(
            chosen_candidates,
            key=lambda item: (item.start_ms or 0, str(item.source_id), item.evidence_id),
        )[:WORKSPACE_ANSWER_MAX_PASSAGES]
    else:
        query_for_match = temporal_text_query or analysis.normalized
        tokens = _meaningful_tokens(query_for_match)
        if not tokens:
            tokens = [
                m.group(0) for m in _WORD_RE.finditer(query_for_match.casefold()) if m.group(0)
            ]
        scored: list[tuple[int, int, str, int, str, _ScopedCandidate]] = []
        for item in chosen_candidates:
            token_hits, phrase_bonus = _score_candidate(item, tokens, query_for_match)
            if token_hits <= 0 and phrase_bonus <= 0:
                continue
            scored.append(
                (
                    -(token_hits + phrase_bonus),
                    -token_hits,
                    str(item.source_id),
                    item.section_number or item.start_ms or 0,
                    item.evidence_id,
                    item,
                )
            )
        if not scored:
            raise WorkspaceInsufficientEvidenceError(
                "No grounded evidence in the selected source scope matched this question."
            )
        scored.sort(key=lambda row: row[:5])
        final_candidates = [row[5] for row in scored[:WORKSPACE_ANSWER_MAX_PASSAGES]]

    frozen_passages = tuple(
        item.to_prepared(f"E{index}") for index, item in enumerate(final_candidates, start=1)
    )
    if scope.mode == "all_eligible":
        used_keys = {
            (item.source_id, "document" if item.kind == "page_ocr" else item.kind)
            for item in frozen_passages
        }
        source_versions = [sv for sv in source_versions if (sv.source_id, sv.kind) in used_keys]
    else:
        seen_sv: dict[tuple[WorkspaceSourceKind, UUID], WorkspacePreparedSourceVersion] = {}
        for sv in source_versions:
            seen_sv[(sv.kind, sv.source_id)] = sv
        source_versions = list(seen_sv.values())

    question_sha = sha256(question.encode("utf-8")).hexdigest()
    evidence_sha = _sha256_json(
        {
            "question_sha256": question_sha,
            "execution": execution.model_dump(mode="json"),
            "source_versions": [sv.model_dump(mode="json") for sv in source_versions],
            "passages": [p.model_dump(mode="json") for p in frozen_passages],
            "selected_anchor": selected_anchor.model_dump(mode="json") if selected_anchor else None,
        }
    )
    now = datetime.now(UTC)
    row = WorkspacePreparedInputRow(
        id=uuid4(),
        chat_id=chat_id,
        notebook_id=notebook_id,
        owner_id=owner_id,
        question=question,
        question_sha256=question_sha,
        execution_config=execution.model_dump(mode="json"),
        source_versions=[sv.model_dump(mode="json") for sv in source_versions],
        evidence_passages=[p.model_dump(mode="json") for p in frozen_passages],
        evidence_sha256=evidence_sha,
        selected_anchor=selected_anchor.model_dump(mode="json") if selected_anchor else None,
        created_at=now,
    )
    session.add(row)
    await session.flush()
    return _row_to_view(row, availability_status="current", stale_reason=None)


def _row_to_view(
    row: WorkspacePreparedInputRow,
    *,
    availability_status: Literal["current", "stale"],
    stale_reason: str | None,
) -> WorkspacePreparedInputView:
    return WorkspacePreparedInputView(
        prepared_input_id=row.id,
        notebook_id=row.notebook_id,
        chat_id=row.chat_id,
        question=row.question,
        question_sha256=row.question_sha256,
        execution=WorkspaceRunExecutionConfig.model_validate(row.execution_config),
        source_versions=tuple(
            WorkspacePreparedSourceVersion.model_validate(sv) for sv in row.source_versions
        ),
        passages=tuple(
            WorkspacePreparedPassage.model_validate(item) for item in row.evidence_passages
        ),
        evidence_sha256=row.evidence_sha256,
        selected_anchor=(
            None
            if row.selected_anchor is None
            else WorkspacePreparedAnchorChoice.model_validate(row.selected_anchor)
        ),
        availability_status=availability_status,
        stale_reason=stale_reason,
        created_at=row.created_at,
    )


async def check_prepared_input_live(
    session: AsyncSession,
    *,
    owner_id: UUID,
    notebook_id: UUID,
    source_versions: Sequence[WorkspacePreparedSourceVersion],
    passages: Sequence[WorkspacePreparedPassage],
    lock: bool = False,
    for_retrieval: bool = False,
) -> str | None:
    t_ids = {sv.source_id for sv in source_versions if sv.kind == "text"} | {
        p.source_id for p in passages if p.kind == "text"
    }
    d_ids = {sv.source_id for sv in source_versions if sv.kind == "document"} | {
        p.source_id for p in passages if p.kind in {"document", "page_ocr"}
    }
    v_ids = {sv.source_id for sv in source_versions if sv.kind == "video"} | {
        p.source_id for p in passages if p.kind == "video"
    }
    text_rows, doc_rows, video_map = await _load_owned_sources(
        session,
        owner_id,
        notebook_id,
        lock=lock,
        text_ids=t_ids,
        doc_ids=d_ids,
        video_ids_filter=v_ids,
        include_removed=not for_retrieval,
    )
    for sv in source_versions:
        if sv.kind == "text":
            row = text_rows.get(sv.source_id)
            if (
                row is None
                or str(row.version_id) != sv.version_id
                or row.content_sha256 != sv.content_sha256
            ):
                return "Selected pasted text source was removed or updated."
        elif sv.kind == "document":
            pair = doc_rows.get(sv.source_id)
            if (
                pair is None
                or str(pair[0].version_id) != sv.version_id
                or pair[0].file_sha256 != sv.content_sha256
            ):
                return "Selected document was removed or replaced."
        else:
            video_entry = video_map.get(sv.source_id)
            if video_entry is None or _video_transcript_revision(video_entry[1]) != sv.version_id:
                return "Selected video source was unassigned or its transcript changed."

    for passage in passages:
        selected = WorkspaceSelectedPassage(
            kind=passage.kind,
            source_id=passage.source_id,
            evidence_id=passage.evidence_id,
            version_id=passage.version_id,
            section_number=passage.section_number,
        )
        resolved = _resolve_passage_candidate(selected, text_rows, doc_rows, video_map)
        if resolved is None or resolved.to_prepared(passage.reference) != passage:
            return "Prepared evidence passage changed or is no longer available."
    return None


async def get_prepared_input(
    session: AsyncSession,
    *,
    owner_id: UUID,
    notebook_id: UUID,
    chat_id: UUID,
    prepared_input_id: UUID,
    lock: bool = False,
    for_retrieval: bool = False,
) -> WorkspacePreparedInputView:
    row = await session.scalar(
        select(WorkspacePreparedInputRow)
        .join(
            WorkspaceNotebookRow, WorkspaceNotebookRow.id == WorkspacePreparedInputRow.notebook_id
        )
        .where(
            WorkspacePreparedInputRow.id == prepared_input_id,
            WorkspacePreparedInputRow.chat_id == chat_id,
            WorkspacePreparedInputRow.notebook_id == notebook_id,
            WorkspacePreparedInputRow.owner_id == owner_id,
            WorkspaceNotebookRow.owner_id == owner_id,
        )
    )
    if row is None or not row.evidence_passages:
        raise WorkspacePreparedInputNotFound
    source_versions = tuple(
        WorkspacePreparedSourceVersion.model_validate(sv) for sv in row.source_versions
    )
    passages = tuple(WorkspacePreparedPassage.model_validate(p) for p in row.evidence_passages)
    stale_reason = await check_prepared_input_live(
        session,
        owner_id=owner_id,
        notebook_id=notebook_id,
        source_versions=source_versions,
        passages=passages,
        lock=lock,
        for_retrieval=for_retrieval,
    )
    return _row_to_view(
        row,
        availability_status="current" if stale_reason is None else "stale",
        stale_reason=stale_reason,
    )
