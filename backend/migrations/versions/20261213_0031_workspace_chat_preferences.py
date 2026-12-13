"""Add per-account default preferences and per-chat run settings.

Revision ID: 20261213_0031
Revises: 20261124_0030
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261213_0031"
down_revision: str | Sequence[str] | None = "20261124_0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_EXECUTION_JSON = (
    '\'{"mode": "automatic", "automatic_policy": "local_only", "manual_target": null}\'::jsonb'
)


def upgrade() -> None:
    op.add_column(
        "workspace_accounts",
        sa.Column(
            "default_run_preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text(DEFAULT_EXECUTION_JSON),
        ),
    )
    op.alter_column("workspace_accounts", "default_run_preferences", server_default=None)

    op.add_column(
        "workspace_chats",
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text(DEFAULT_EXECUTION_JSON),
        ),
    )
    op.add_column(
        "workspace_chats",
        sa.Column(
            "preferences_revision",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "workspace_chats",
        sa.Column(
            "preferences_updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column(
        "workspace_chats",
        sa.Column(
            "pending_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "workspace_chats",
        sa.Column(
            "pending_settings_revision",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_workspace_chat_preferences_revision",
        "workspace_chats",
        "preferences_revision >= 0",
    )
    op.create_check_constraint(
        "ck_workspace_chat_pending_settings_revision",
        "workspace_chats",
        "pending_settings_revision >= 0",
    )
    op.alter_column("workspace_chats", "preferences", server_default=None)
    op.alter_column("workspace_chats", "preferences_revision", server_default=None)
    op.alter_column("workspace_chats", "preferences_updated_at", server_default=None)
    op.alter_column("workspace_chats", "pending_settings_revision", server_default=None)


def downgrade() -> None:
    op.drop_constraint(
        "ck_workspace_chat_pending_settings_revision", "workspace_chats", type_="check"
    )
    op.drop_constraint("ck_workspace_chat_preferences_revision", "workspace_chats", type_="check")
    op.drop_column("workspace_chats", "pending_settings_revision")
    op.drop_column("workspace_chats", "pending_settings")
    op.drop_column("workspace_chats", "preferences_updated_at")
    op.drop_column("workspace_chats", "preferences_revision")
    op.drop_column("workspace_chats", "preferences")
    op.drop_column("workspace_accounts", "default_run_preferences")
