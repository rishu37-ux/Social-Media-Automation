"""page brain (lessons from feedback) and earned autopilot (approval streak)

Revision ID: 0010
Revises: 0009
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("channel_briefs", sa.Column("approval_streak", sa.Integer(), server_default="0", nullable=False))
    op.add_column("channel_briefs", sa.Column("brain", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("channel_briefs", "brain")
    op.drop_column("channel_briefs", "approval_streak")
