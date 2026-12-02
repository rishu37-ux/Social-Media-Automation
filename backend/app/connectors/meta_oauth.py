"""Facebook Login for Business: connect Pages and their linked IG accounts."""
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.core.integrations import setting

SCOPES = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "read_insights",
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_insights",
    "business_management",
]


def graph_url(path: str) -> str:
    return f"https://graph.facebook.com/{get_settings().meta_graph_version}/{path.lstrip('/')}"


def authorize_url(state: str) -> str:
    s = get_settings()
    params = {
        "client_id": setting("meta_app_id"),
        "redirect_uri": f"{s.public_base_url}/api/accounts/meta/callback",
        "state": state,  # CSRF token, verified in the callback
        "scope": ",".join(SCOPES),
        "response_type": "code",
    }
    return f"https://www.facebook.com/{s.meta_graph_version}/dialog/oauth?{urlencode(params)}"


async def exchange_code(code: str) -> list[dict]:
    """Returns one entry per Page (and its IG account) with a long-lived Page token."""
    s = get_settings()
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(graph_url("oauth/access_token"), params={
            "client_id": setting("meta_app_id"),
            "client_secret": setting("meta_app_secret"),
            "redirect_uri": f"{s.public_base_url}/api/accounts/meta/callback",
            "code": code,
        })
        r.raise_for_status()
        short_token = r.json()["access_token"]

        # Short-lived -> long-lived user token (~60 days)
        r = await http.get(graph_url("oauth/access_token"), params={
            "grant_type": "fb_exchange_token",
            "client_id": setting("meta_app_id"),
            "client_secret": setting("meta_app_secret"),
            "fb_exchange_token": short_token,
        })
        r.raise_for_status()
        long_user_token = r.json()["access_token"]

        # Page tokens obtained from a long-lived user token do not expire.
        r = await http.get(graph_url("me/accounts"), params={
            "access_token": long_user_token,
            "fields": "id,name,access_token,instagram_business_account{id,username}",
        })
        r.raise_for_status()

    accounts = []
    for page in r.json().get("data", []):
        accounts.append({
            "platform": "facebook",
            "external_id": page["id"],
            "display_name": page["name"],
            "token": {"access_token": page["access_token"]},
        })
        if ig := page.get("instagram_business_account"):
            accounts.append({
                "platform": "instagram",
                "external_id": ig["id"],
                "display_name": ig.get("username", ig["id"]),
                # IG publishing uses the parent Page's token
                "token": {"access_token": page["access_token"], "page_id": page["id"]},
            })
    return accounts
