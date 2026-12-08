"""clip jobs: reels cut from long videos and live streams

Revision ID: 0011
Revises: 0010
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clip_jobs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("brief_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("source_key", sa.String(length=300), nullable=True),
        sa.Column("source_title", sa.String(length=300), nullable=True),
        sa.Column("max_clips", sa.Integer(), server_default="5", nullable=False),
        sa.Column("max_minutes", sa.Integer(), server_default="60", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("progress", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("clips", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rights_confirmed_by", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name=op.f("fk_clip_jobs_workspace_id_workspaces"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["brief_id"], ["channel_briefs.id"], name=op.f("fk_clip_jobs_brief_id_channel_briefs"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], name=op.f("fk_clip_jobs_run_id_agent_runs"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["rights_confirmed_by"], ["users.id"],
                                name=op.f("fk_clip_jobs_rights_confirmed_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clip_jobs")),
    )
    op.create_index("ix_clip_jobs_ws_time", "clip_jobs", ["workspace_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_clip_jobs_ws_time", table_name="clip_jobs")
    op.drop_table("clip_jobs")
