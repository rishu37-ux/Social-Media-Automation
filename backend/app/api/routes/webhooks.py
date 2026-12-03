"""Clerk webhooks (delivered by Svix). Configure in Clerk Dashboard -> Webhooks:

    Endpoint URL:  https://<api host>/api/webhooks/clerk
    Events:        user.deleted

Authentication is the Svix signature, not a Clerk session token.
"""
import json
import logging

from fastapi import APIRouter, HTTPException, Request
from svix.webhooks import Webhook, WebhookVerificationError

from app.core.config import get_settings
from app.db import repo

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])
log = logging.getLogger(__name__)


@router.post("/clerk")
async def clerk_webhook(request: Request) -> dict:
    secret = get_settings().clerk_webhook_signing_secret
    if not secret:
        raise HTTPException(500, "CLERK_WEBHOOK_SIGNING_SECRET is not configured")

    payload = await request.body()  # verify the exact bytes, before any parsing
    try:
        # Checks the HMAC signature and rejects timestamps > 5 min old (replay protection).
        Webhook(secret).verify(payload, {
            "svix-id": request.headers.get("svix-id", ""),
            "svix-timestamp": request.headers.get("svix-timestamp", ""),
            "svix-signature": request.headers.get("svix-signature", ""),
        })
    except WebhookVerificationError as exc:
        raise HTTPException(400, "invalid webhook signature") from exc

    event = json.loads(payload)
    event_type = event.get("type")
    if event_type == "user.deleted":
        clerk_user_id = (event.get("data") or {}).get("id")
        if not clerk_user_id:
            # Signed by Clerk but nothing to act on; 200 so Svix doesn't retry forever.
            log.warning("user.deleted without data.id (svix-id=%s)", request.headers.get("svix-id"))
            return {"ok": True, "ignored": "missing user id"}
        result = await repo.delete_user_by_clerk_id(clerk_user_id)
        log.info("clerk user.deleted %s -> %s", clerk_user_id, result)
        return {"ok": True, **result}

    # Unsubscribed or future event types: acknowledge so they aren't retried.
    return {"ok": True, "ignored": event_type}
