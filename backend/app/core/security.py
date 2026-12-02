"""Encrypt OAuth tokens at rest with AES-256-GCM.

In production, replace the static key with envelope encryption: fetch a data
key from AWS KMS / Vault per workspace and store only the wrapped key.
"""
import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _key() -> bytes:
    key = base64.b64decode(get_settings().token_encryption_key)
    if len(key) != 32:
        raise ValueError("TOKEN_ENCRYPTION_KEY must decode to 32 bytes")
    return key


def encrypt_secret(payload: dict) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, json.dumps(payload).encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt_secret(blob: str) -> dict:
    raw = base64.b64decode(blob)
    return json.loads(AESGCM(_key()).decrypt(raw[:12], raw[12:], None))
