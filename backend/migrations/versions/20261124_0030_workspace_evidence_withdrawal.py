"""Withdraw dependent pasted-text runs when their evidence or access is lost."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261124_0030"
down_revision: str | None = "20261124_0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("workspace_text_sources", sa.Column("removed_at", sa.DateTime(timezone=True)))
    op.drop_constraint("uq_workspace_text_paste", "workspace_text_sources", type_="unique")
    op.create_index(
        "uq_workspace_text_paste",
        "workspace_text_sources",
        ["notebook_id", "title", "format", "content_sha256"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.execute("""
        CREATE INDEX ix_workspace_turn_pasted_text_dependency ON workspace_chat_turns
            ((pin ->> 'source_id'), (pin ->> 'version_id'))
        """)
    op.execute("""
        CREATE FUNCTION workspace_withdraw_dependent_runs() RETURNS trigger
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
    op.execute("""
        CREATE TRIGGER workspace_pasted_text_deleted
        AFTER DELETE ON workspace_text_sources
        FOR EACH ROW EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        CREATE TRIGGER workspace_pasted_text_moved
        AFTER UPDATE OF notebook_id ON workspace_text_sources
        FOR EACH ROW WHEN (OLD.notebook_id IS DISTINCT FROM NEW.notebook_id)
        EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        CREATE TRIGGER workspace_notebook_owner_changed
        AFTER UPDATE OF owner_id ON workspace_notebooks
        FOR EACH ROW WHEN (OLD.owner_id IS DISTINCT FROM NEW.owner_id)
        EXECUTE FUNCTION workspace_withdraw_dependent_runs()
        """)
    op.execute("""
        UPDATE workspace_chat_runs r
        SET status = 'failed',
            failure = CASE WHEN n.owner_id <> r.owner_id THEN 'access_changed'
                           ELSE 'evidence_unavailable' END,
            revision = r.revision + 1,
            answer = NULL, evidence = NULL, lease = NULL, lease_until = NULL
        FROM workspace_chat_turns t
        JOIN workspace_chats c ON c.id = t.chat_id
        JOIN workspace_notebooks n ON n.id = c.notebook_id
        WHERE r.turn_id = t.id
          AND (r.status IN ('queued', 'preparing', 'running', 'completed')
               OR r.answer IS NOT NULL OR r.evidence IS NOT NULL)
          AND (n.owner_id <> r.owner_id OR NOT EXISTS (
              SELECT 1 FROM workspace_text_sources s
              WHERE s.notebook_id = c.notebook_id
                AND s.id::text = t.pin ->> 'source_id'
                AND s.version_id::text = t.pin ->> 'version_id'
          ))
        """)


def downgrade() -> None:
    op.execute("DROP TRIGGER workspace_notebook_owner_changed ON workspace_notebooks")
    op.execute("DROP TRIGGER workspace_pasted_text_moved ON workspace_text_sources")
    op.execute("DROP TRIGGER workspace_pasted_text_deleted ON workspace_text_sources")
    op.execute("DROP FUNCTION workspace_withdraw_dependent_runs()")
    op.drop_index("ix_workspace_turn_pasted_text_dependency", table_name="workspace_chat_turns")
    op.drop_index("uq_workspace_text_paste", table_name="workspace_text_sources")
    op.create_unique_constraint(
        "uq_workspace_text_paste",
        "workspace_text_sources",
        ["notebook_id", "title", "format", "content_sha256"],
    )
    op.drop_column("workspace_text_sources", "removed_at")
