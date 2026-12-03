"""automation agents (Autopilot, Analyst, Distributor) and the Share kit

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02 19:08:30.591604

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('agent_events',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('agent', sa.String(length=20), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_agent_events_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_events'))
    )
    op.create_index('ix_agent_events_ws_time', 'agent_events', ['workspace_id', 'created_at'], unique=False)
    op.create_table('autopilot_settings',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('min_queue', sa.Integer(), server_default='6', nullable=False),
    sa.Column('retry_failed', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('cross_post', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('insights', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('last_tick_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_autopilot_settings_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('workspace_id', name=op.f('pk_autopilot_settings'))
    )
    op.create_table('share_targets',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('kind', sa.String(length=10), server_default='group', nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_share_targets_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_share_targets'))
    )
    op.create_index(op.f('ix_share_targets_workspace_id'), 'share_targets', ['workspace_id'], unique=False)
    op.create_table('cross_posts',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('publish_job_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('remote_post_id', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['publish_job_id'], ['publish_jobs.id'], name=op.f('fk_cross_posts_publish_job_id_publish_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_cross_posts_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cross_posts')),
    sa.UniqueConstraint('publish_job_id', 'social_account_id', name=op.f('uq_cross_posts_publish_job_id_social_account_id'))
    )
    op.create_table('share_drafts',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('publish_job_id', sa.UUID(), nullable=False),
    sa.Column('target_id', sa.UUID(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('shared_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('shared_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['publish_job_id'], ['publish_jobs.id'], name=op.f('fk_share_drafts_publish_job_id_publish_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shared_by'], ['users.id'], name=op.f('fk_share_drafts_shared_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['target_id'], ['share_targets.id'], name=op.f('fk_share_drafts_target_id_share_targets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_share_drafts')),
    sa.UniqueConstraint('publish_job_id', 'target_id', name=op.f('uq_share_drafts_publish_job_id_target_id'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('share_drafts')
    op.drop_table('cross_posts')
    op.drop_index(op.f('ix_share_targets_workspace_id'), table_name='share_targets')
    op.drop_table('share_targets')
    op.drop_table('autopilot_settings')
    op.drop_index('ix_agent_events_ws_time', table_name='agent_events')
    op.drop_table('agent_events')
