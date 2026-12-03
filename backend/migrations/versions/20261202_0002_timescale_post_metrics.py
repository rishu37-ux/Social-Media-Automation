"""Make post_metrics a TimescaleDB hypertable.

Runs only where the timescaledb extension is installed (the docker-compose
image has it). Elsewhere it logs a warning and leaves post_metrics a plain
table; every query in the app still works, just without Timescale's
partitioning. Set REQUIRE_TIMESCALE=1 to make a missing extension an error
(docker-compose does this).

If Timescale is installed later, re-apply with:
    alembic downgrade 0001 && alembic upgrade head
(downgrade is a no-op and upgrade is idempotent).

Revision ID: 0002
Revises: 0001
"""
import logging
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()
    available = bind.execute(
        sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb'")
    ).scalar()
    if not available:
        if os.getenv("REQUIRE_TIMESCALE") == "1":
            raise RuntimeError("REQUIRE_TIMESCALE=1 but the timescaledb extension is not installed")
        log.warning("timescaledb not installed; post_metrics stays a regular table")
        return

    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    # create_default_indexes => FALSE: the primary key (time, publish_job_id)
    # already indexes time, and an extra index would show up as drift in
    # `alembic check` because the models don't declare it.
    op.execute(
        "SELECT create_hypertable('post_metrics', 'time', "
        "chunk_time_interval => INTERVAL '7 days', create_default_indexes => FALSE, "
        "if_not_exists => TRUE, migrate_data => TRUE)"
    )


def downgrade() -> None:
    # A hypertable can't be converted back in place; 0001's downgrade drops
    # the table entirely, so there is nothing useful to undo here.
    pass
