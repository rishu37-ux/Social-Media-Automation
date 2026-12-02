"""Create/upgrade LangGraph's checkpoint tables. Idempotent; run after Alembic.

    python -m app.db.init_checkpoints
"""
import asyncio

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.config import get_settings


async def main() -> None:
    async with AsyncPostgresSaver.from_conn_string(get_settings().checkpoint_db_url) as saver:
        await saver.setup()
    print("LangGraph checkpoint tables ready")


if __name__ == "__main__":
    asyncio.run(main())
