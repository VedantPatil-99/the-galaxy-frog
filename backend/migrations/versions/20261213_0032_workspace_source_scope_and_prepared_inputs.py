"""Add source scope, prepared inputs, and multi-source withdrawal triggers.

Revision ID: 20261213_0032
Revises: 20261213_0031
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261213_0032"
down_revision: str | Sequence[str] | None = "20261213_0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workspace_prepared_inputs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "chat_id",
            sa.UUID(),
            sa.ForeignKey("workspace_chats.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "notebook_id",
            sa.UUID(),
            sa.ForeignKey("workspace_notebooks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "owner_id",
            sa.UUID(),
            sa.ForeignKey("workspace_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("cloud_review", postgresql.JSONB(), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("question_sha256", sa.String(length=64), nullable=False),
        sa.Column("execution_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_passages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_sha256", sa.String(length=64), nullable=False),
        sa.Column("selected_anchor", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_workspace_prepared_inputs_chat_created",
        "workspace_prepared_inputs",
        ["chat_id", "created_at"],
    )
    op.create_index(
        "ix_workspace_prepared_inputs_notebook",
        "workspace_prepared_inputs",
        ["notebook_id"],
    )
    op.execute("ALTER TABLE workspace_prepared_inputs ENABLE ROW LEVEL SECURITY")

    op.alter_column(
        "workspace_chat_turns",
        "pin",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=True,
    )
    op.add_column(
        "workspace_chat_turns",
        sa.Column(
            "prepared_input_id",
            sa.UUID(),
            sa.ForeignKey("workspace_prepared_inputs.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_workspace_chat_turns_prepared_input",
        "workspace_chat_turns",
        ["prepared_input_id"],
    )
    op.create_check_constraint(
        "ck_workspace_turn_evidence_binding",
        "workspace_chat_turns",
        "pin IS NOT NULL OR prepared_input_id IS NOT NULL",
    )

    op.add_column("workspace_chat_runs", sa.Column("attempts", postgresql.JSONB(), nullable=True))
    op.add_column("workspace_chat_runs", sa.Column("cloud_approval_id", sa.UUID(), nullable=True))
    op.create_unique_constraint(
        "uq_workspace_run_cloud_approval", "workspace_chat_runs", ["cloud_approval_id"]
    )
    op.add_column(
        "workspace_chat_runs", sa.Column("cloud_approval", postgresql.JSONB(), nullable=True)
    )
    op.add_column(
        "workspace_chat_runs",
        sa.Column("evidence_items", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION workspace_withdraw_dependent_runs() RETURNS trigger
        LANGUAGE plpgsql SET search_path = '' AS $$
        DECLARE
            notebook uuid;
            source text;
            version text;
            source_kind text;
            prior_owner uuid;
            reason text := 'access_changed';
        BEGIN
            IF TG_TABLE_NAME = 'workspace_text_sources' THEN
                notebook := OLD.notebook_id;
                source_kind := 'text';
                source := OLD.id::text;
                version := OLD.version_id::text;
                IF TG_OP = 'DELETE' THEN
                    reason := 'evidence_unavailable';
                END IF;
            ELSIF TG_TABLE_NAME = 'workspace_documents' THEN
                notebook := OLD.notebook_id;
                source_kind := 'document';
                source := OLD.id::text;
                version := OLD.version_id::text;
                IF TG_OP = 'DELETE' OR (TG_OP = 'UPDATE' AND OLD.version_id IS DISTINCT FROM NEW.version_id) THEN
                    reason := 'evidence_unavailable';
                END IF;
            ELSIF TG_TABLE_NAME = 'workspace_legacy_sources' THEN
                notebook := OLD.notebook_id;
                source_kind := 'video';
                source := OLD.video_id::text;
                version := NULL;
                IF TG_OP = 'DELETE' THEN
                    reason := 'evidence_unavailable';
                END IF;
            ELSE
                notebook := OLD.id;
                prior_owner := OLD.owner_id;
            END IF;

            WITH affected AS MATERIALIZED (
                SELECT r.id
                FROM public.workspace_chat_runs r
                JOIN public.workspace_chat_turns t ON t.id = r.turn_id
                JOIN public.workspace_chats c ON c.id = r.chat_id
                LEFT JOIN public.workspace_prepared_inputs pi ON pi.id = t.prepared_input_id
                WHERE c.notebook_id = notebook
                  AND (prior_owner IS NULL OR r.owner_id = prior_owner)
                  AND (
                    source IS NULL
                    OR (source_kind = 'text' AND t.pin ->> 'source_id' = source AND t.pin ->> 'version_id' = version)
                    OR (
                        pi.id IS NOT NULL AND EXISTS (
                            SELECT 1
                            FROM jsonb_array_elements(pi.source_versions) sv
                            WHERE sv ->> 'kind' = source_kind
                              AND sv ->> 'source_id' = source
                              AND (version IS NULL OR sv ->> 'version_id' = version)
                        )
                    )
                  )
                  AND (
                    r.status IN ('queued', 'preparing', 'running', 'completed')
                    OR r.answer IS NOT NULL
                    OR r.evidence IS NOT NULL
                    OR r.evidence_items IS NOT NULL
                  )
                ORDER BY r.id
                FOR UPDATE OF r
            )
            UPDATE public.workspace_chat_runs r
            SET status = 'failed', failure = reason, revision = r.revision + 1,
                answer = NULL, evidence = NULL, evidence_items = NULL, lease = NULL, lease_until = NULL
            FROM affected WHERE r.id = affected.id;

            UPDATE public.workspace_prepared_inputs pi
            SET evidence_passages = '[]'::jsonb, source_versions = '[]'::jsonb,
                selected_anchor = NULL, execution_config = '{}'::jsonb, cloud_review = NULL
            WHERE pi.notebook_id = notebook
              AND (prior_owner IS NULL OR pi.owner_id = prior_owner)
              AND (
                source IS NULL OR EXISTS (
                    SELECT 1 FROM jsonb_array_elements(pi.source_versions) sv
                    WHERE sv ->> 'kind' = source_kind AND sv ->> 'source_id' = source
                      AND (version IS NULL OR sv ->> 'version_id' = version)
                )
              );
            RETURN NULL;
        END;
        $$
        """)
    op.execute("""
        CREATE TRIGGER workspace_document_deleted
        AFTER DELETE ON workspace_documents
        FOR EACH ROW EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        CREATE TRIGGER workspace_document_changed
        AFTER UPDATE OF notebook_id, version_id ON workspace_documents
        FOR EACH ROW WHEN (OLD.notebook_id IS DISTINCT FROM NEW.notebook_id OR OLD.version_id IS DISTINCT FROM NEW.version_id)
        EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        CREATE TRIGGER workspace_legacy_source_deleted
        AFTER DELETE ON workspace_legacy_sources
        FOR EACH ROW EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        CREATE TRIGGER workspace_legacy_source_moved
        AFTER UPDATE OF notebook_id ON workspace_legacy_sources
        FOR EACH ROW WHEN (OLD.notebook_id IS DISTINCT FROM NEW.notebook_id)
        EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)


def downgrade() -> None:
    op.execute("DROP TRIGGER workspace_legacy_source_moved ON workspace_legacy_sources")
    op.execute("DROP TRIGGER workspace_legacy_source_deleted ON workspace_legacy_sources")
    op.execute("DROP TRIGGER workspace_document_changed ON workspace_documents")
    op.execute("DROP TRIGGER workspace_document_deleted ON workspace_documents")
    op.execute("""
        CREATE OR REPLACE FUNCTION workspace_withdraw_dependent_runs() RETURNS trigger
        LANGUAGE plpgsql SET search_path = '' AS $$
        DECLARE
            notebook uuid;
            source text;
            version text;
            prior_owner uuid;
            reason text := 'access_changed';
        BEGIN
            IF TG_TABLE_NAME = 'workspace_text_sources' THEN
                notebook := OLD.notebook_id;
                source := OLD.id::text;
                version := OLD.version_id::text;
                IF TG_OP = 'DELETE' THEN
                    reason := 'evidence_unavailable';
                END IF;
            ELSE
                notebook := OLD.id;
                prior_owner := OLD.owner_id;
            END IF;

            WITH affected AS MATERIALIZED (
                SELECT r.id
                FROM public.workspace_chat_runs r
                JOIN public.workspace_chat_turns t ON t.id = r.turn_id
                JOIN public.workspace_chats c ON c.id = r.chat_id
                WHERE c.notebook_id = notebook
                  AND (prior_owner IS NULL OR r.owner_id = prior_owner)
                  AND (source IS NULL OR (t.pin ->> 'source_id' = source
                       AND t.pin ->> 'version_id' = version))
                  AND (r.status IN ('queued', 'preparing', 'running', 'completed')
                       OR r.answer IS NOT NULL OR r.evidence IS NOT NULL)
                ORDER BY r.id
                FOR UPDATE OF r
            )
            UPDATE public.workspace_chat_runs r
            SET status = 'failed', failure = reason, revision = r.revision + 1,
                answer = NULL, evidence = NULL, lease = NULL, lease_until = NULL
            FROM affected WHERE r.id = affected.id;
            RETURN NULL;
        END;
        $$
        """)

    op.drop_constraint("uq_workspace_run_cloud_approval", "workspace_chat_runs", type_="unique")
    op.drop_column("workspace_chat_runs", "cloud_approval_id")
    op.drop_column("workspace_chat_runs", "cloud_approval")
    op.drop_column("workspace_chat_runs", "attempts")
    op.drop_column("workspace_chat_runs", "evidence_items")
    op.execute("DELETE FROM workspace_chat_turns WHERE pin IS NULL")
    op.drop_constraint("ck_workspace_turn_evidence_binding", "workspace_chat_turns", type_="check")
    op.drop_index("ix_workspace_chat_turns_prepared_input", table_name="workspace_chat_turns")
    op.drop_column("workspace_chat_turns", "prepared_input_id")
    op.alter_column(
        "workspace_chat_turns",
        "pin",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=False,
    )

    op.drop_index("ix_workspace_prepared_inputs_notebook", table_name="workspace_prepared_inputs")
    op.drop_index(
        "ix_workspace_prepared_inputs_chat_created", table_name="workspace_prepared_inputs"
    )
    op.drop_table("workspace_prepared_inputs")
