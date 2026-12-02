"""Test env defaults. Set TEST_DATABASE_URL (asyncpg URL to a throwaway DB)
to run the Postgres integration tests in test_db.py; they are skipped otherwise."""
import base64
import os

os.environ.setdefault("DATABASE_URL", os.getenv("TEST_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"))
if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("CHECKPOINT_DB_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("TOKEN_ENCRYPTION_KEY", base64.b64encode(b"0" * 32).decode())
os.environ.setdefault("PROCESS_ROLE", "worker")  # NullPool: each test runs its own event loop
