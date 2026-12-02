"""Clerk token verification and workspace authorization, with a local RSA key."""
import asyncio
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api import deps
from app.core.config import get_settings

ISSUER = "https://example.clerk.accounts.dev"
ORIGIN = "http://localhost:3000"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})()


@pytest.fixture(autouse=True)
def clerk_env(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "clerk")
    monkeypatch.setattr(s, "clerk_issuer", ISSUER)
    monkeypatch.setattr(s, "frontend_url", ORIGIN)
    monkeypatch.setattr(s, "clerk_authorized_parties", [])
    monkeypatch.setattr(deps, "_jwks_client", lambda: FakeJWKS())


def token(key=KEY, **overrides) -> str:
    now = int(time.time())
    claims = {"sub": "user_abc", "sid": "sess_1", "iss": ISSUER, "azp": ORIGIN,
              "iat": now, "nbf": now, "exp": now + 60} | overrides
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "ins_1"})


def run(coro):
    return asyncio.run(coro)


def test_valid_token():
    assert run(deps.verify_clerk_token(token()))["sub"] == "user_abc"


@pytest.mark.parametrize("bad", [
    token(exp=int(time.time()) - 60),            # expired
    token(iss="https://evil.clerk.accounts.dev"),  # wrong issuer
    token(azp="https://evil.example"),             # wrong authorized party
    token(key=OTHER_KEY),                          # wrong signature
    token(sub=None),                               # missing subject
    token(sts="pending"),                          # session has unfinished tasks
    "not-a-jwt",
])
def test_rejected_tokens(bad):
    with pytest.raises(HTTPException) as e:
        run(deps.verify_clerk_token(bad))
    assert e.value.status_code == 401


def test_hs256_token_is_rejected():
    forged = jwt.encode({"sub": "user_abc", "iss": ISSUER, "iat": 0, "exp": 2**31}, "secret", algorithm="HS256")
    with pytest.raises(HTTPException):
        run(deps.verify_clerk_token(forged))


def test_principal_requires_membership(monkeypatch):
    uid, ws = uuid.uuid4(), uuid.uuid4()

    async def get_or_create_user_with_role(clerk_id):
        assert clerk_id == "user_abc"
        return uid, False

    async def get_role(user_id, workspace_id):
        return "editor" if (user_id, workspace_id) == (uid, ws) else None

    monkeypatch.setattr(deps.repo, "get_or_create_user_with_role", get_or_create_user_with_role)
    monkeypatch.setattr(deps.repo, "get_role", get_role)

    user = run(deps.current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token())))
    p = run(deps.current_principal(user, str(ws)))
    assert (p.user_id, p.workspace_id, p.role, p.clerk_user_id) == (uid, ws, "editor", "user_abc")

    with pytest.raises(HTTPException) as e:
        run(deps.current_principal(user, str(uuid.uuid4())))
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        run(deps.current_principal(user, "nope"))
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        run(deps.current_user(None))
    assert e.value.status_code == 401
