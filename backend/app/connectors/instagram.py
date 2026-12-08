"""Instagram Reels and carousels via the Instagram Graph API (container -> poll -> publish)."""
import asyncio

import httpx

from app.agents.schemas import PostFormat
from app.connectors.base import PlatformConnector, PlatformError, PublishRequest, PublishResult
from app.connectors.meta_oauth import graph_url
from app.core.security import decrypt_secret
from app.pipeline.storage import presigned_get_url

POLL_INTERVAL_S = 10
POLL_TIMEOUT_S = 15 * 60


class InstagramReelsConnector(PlatformConnector):
    supports_native_scheduling = False  # scheduler calls publish() at the slot
    formats = frozenset({PostFormat.REEL, PostFormat.CAROUSEL})

    @property
    def _token(self) -> str:
        return decrypt_secret(self.account.encrypted_token)["access_token"]

    async def _check(self, r: httpx.Response) -> dict:
        if r.is_error:
            raise PlatformError("instagram", r.status_code, r.text)
        return r.json()

    async def publish(self, req: PublishRequest) -> PublishResult:
        ig_user = self.account.external_id
        async with httpx.AsyncClient(timeout=60) as http:
            # Rolling 24h publish cap
            quota = await self._check(await http.get(
                graph_url(f"{ig_user}/content_publishing_limit"),
                params={"fields": "quota_usage,config", "access_token": self._token},
            ))
            usage = quota["data"][0]
            if usage["quota_usage"] >= usage["config"]["quota_total"]:
                raise PlatformError("instagram", 429, "content_publishing_limit reached")

            if req.format == PostFormat.CAROUSEL:
                creation_id = await self._carousel_container(http, ig_user, req)
            else:
                # 1. Create the Reels container. Meta fetches the video from this URL.
                container = await self._check(await http.post(graph_url(f"{ig_user}/media"), data={
                    "media_type": "REELS",
                    "video_url": presigned_get_url(req.media_s3_key, expires_s=3600),
                    "caption": req.caption,
                    "share_to_feed": "true",
                    "access_token": self._token,
                }))
                creation_id = container["id"]

            # 2. Wait for Meta to finish processing.
            await self._wait_ready(http, creation_id)

            # 3. Publish.
            published = await self._check(await http.post(
                graph_url(f"{ig_user}/media_publish"),
                data={"creation_id": creation_id, "access_token": self._token},
            ))
            media = await self._check(await http.get(
                graph_url(published["id"]), params={"fields": "permalink", "access_token": self._token}
            ))
        return PublishResult(remote_id=published["id"], status="published", permalink=media.get("permalink"))

    async def _wait_ready(self, http: httpx.AsyncClient, creation_id: str) -> None:
        waited = 0
        while True:
            status = await self._check(await http.get(
                graph_url(creation_id), params={"fields": "status_code,status", "access_token": self._token}
            ))
            code = status.get("status_code")
            if code in ("FINISHED", None):  # image containers may not report a status
                return
            if code in ("ERROR", "EXPIRED"):
                raise PlatformError("instagram", 422, f"container {code}: {status.get('status')}")
            if waited >= POLL_TIMEOUT_S:
                raise TimeoutError("Instagram container processing timed out")
            await asyncio.sleep(POLL_INTERVAL_S)
            waited += POLL_INTERVAL_S

    async def _carousel_container(self, http: httpx.AsyncClient, ig_user: str, req: PublishRequest) -> str:
        """One container per slide (is_carousel_item), then the CAROUSEL container that holds them."""
        keys = req.media_s3_keys or ([req.media_s3_key] if req.media_s3_key else [])
        if not 2 <= len(keys) <= 10:
            raise ValueError(f"Instagram carousels take 2-10 slides, this one has {len(keys)}")
        children = []
        for key in keys:
            child = await self._check(await http.post(graph_url(f"{ig_user}/media"), data={
                "image_url": presigned_get_url(key, expires_s=3600), "is_carousel_item": "true",
                "access_token": self._token,
            }))
            children.append(child["id"])
        for child in children:
            await self._wait_ready(http, child)
        container = await self._check(await http.post(graph_url(f"{ig_user}/media"), data={
            "media_type": "CAROUSEL", "children": ",".join(children), "caption": req.caption,
            "access_token": self._token,
        }))
        return container["id"]

    async def fetch_metrics(self, remote_id: str, fmt=None) -> dict[str, float]:
        async with httpx.AsyncClient(timeout=30) as http:
            data = await self._check(await http.get(graph_url(f"{remote_id}/insights"), params={
                "metric": "views,reach,likes,comments,shares,saved",
                "access_token": self._token,
            }))
        return {m["name"]: float(m["values"][0]["value"]) for m in data.get("data", [])}
