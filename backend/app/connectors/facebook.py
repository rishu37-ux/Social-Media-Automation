"""Facebook Page Reels: start -> hosted-file upload -> finish (with native scheduling)."""
import time

import httpx

from app.connectors.base import PlatformConnector, PlatformError, PublishRequest, PublishResult
from app.connectors.meta_oauth import graph_url
from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.pipeline.storage import presigned_get_url


class FacebookReelsConnector(PlatformConnector):
    supports_native_scheduling = True

    @property
    def _token(self) -> str:
        return decrypt_secret(self.account.encrypted_token)["access_token"]

    @staticmethod
    def _check(r: httpx.Response) -> dict:
        if r.is_error:
            raise PlatformError("facebook", r.status_code, r.text)
        return r.json()

    async def publish(self, req: PublishRequest) -> PublishResult:
        page_id = self.account.external_id
        version = get_settings().meta_graph_version
        async with httpx.AsyncClient(timeout=120) as http:
            start = self._check(await http.post(graph_url(f"{page_id}/video_reels"), data={
                "upload_phase": "start",
                "access_token": self._token,
            }))
            video_id = start["video_id"]

            # Hosted-file upload: Meta pulls the file from S3 directly.
            self._check(await http.post(
                f"https://rupload.facebook.com/video-upload/{version}/{video_id}",
                headers={
                    "Authorization": f"OAuth {self._token}",
                    "file_url": presigned_get_url(req.video_s3_key, expires_s=3600),
                },
            ))

            finish = {
                "upload_phase": "finish",
                "video_id": video_id,
                "description": req.caption,
                "title": req.title,
                "access_token": self._token,
            }
            if req.publish_at.timestamp() > time.time() + 600:
                finish |= {"video_state": "SCHEDULED", "scheduled_publish_time": str(int(req.publish_at.timestamp()))}
                status = "scheduled"
            else:
                finish["video_state"] = "PUBLISHED"
                status = "published"
            self._check(await http.post(graph_url(f"{page_id}/video_reels"), data=finish))

        return PublishResult(remote_id=video_id, status=status,
                             permalink=f"https://www.facebook.com/reel/{video_id}")

    async def fetch_metrics(self, remote_id: str) -> dict[str, float]:
        async with httpx.AsyncClient(timeout=30) as http:
            data = self._check(await http.get(graph_url(f"{remote_id}/video_insights"),
                                              params={"access_token": self._token}))
        out: dict[str, float] = {}
        for m in data.get("data", []):
            value = m["values"][0]["value"]
            if isinstance(value, (int, float)):
                out[m["name"]] = float(value)
        return out

