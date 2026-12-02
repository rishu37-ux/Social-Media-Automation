import os

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

# Celery tasks each run their own event loop (asyncio.run), so workers must not
# share pooled asyncpg connections across loops.
_kwargs = {"poolclass": NullPool} if os.getenv("PROCESS_ROLE") == "worker" else {"pool_pre_ping": True}
engine = create_async_engine(get_settings().database_url, **_kwargs)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
