"""Facebook Page publishing for every post format.

| format | endpoint(s)                                               | scheduling                  |
|--------|-----------------------------------------------------------|-----------------------------|
| reel   | /{page}/video_reels start -> rupload file_url -> finish   | Facebook (video_state)      |
| video  | graph-video /{page}/videos with file_url                  | Facebook (published=false)  |
| text   | /{page}/feed                                              | Facebook (published=false)  |
| photo  | /{page}/photos with url                                   | our scheduler               |
| story  | /{page}/photos (unpublished) -> /{page}/photo_stories     | our scheduler (no API)      |

Facebook accepts scheduled times 10 minutes to about a month ahead; anything outside
that window goes through our scheduler instead. Verify field names against the current
Graph API version before going live: Meta renames insights metrics fairly often.
"""
from datetime import UTC, datetime, timedelta

import httpx

from app.agents.schemas import PostFormat
from app.connectors.base import PlatformConnector, PlatformError, PublishRequest, PublishResult
from app.connectors.meta_oauth import graph_url
from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.pipeline.storage import presigned_get_url

NATIVE_SCHEDULING = frozenset({PostFormat.REEL, PostFormat.VIDEO, PostFormat.TEXT})
MIN_LEAD, MAX_LEAD = timedelta(minutes=10), timedelta(days=28)

# Insights metric names that mean "views", newest first. Meta replaced impressions
# with views in 2025; older names are kept so older API versions still work.
VIEW_METRICS = ("views", "post_media_view", "blue_reels_play_count", "fb_reels_total_plays",
                "post_video_views", "total_video_views", "post_impressions")


def normalize_views(metrics: dict[str, float]) -> dict[str, float]:
    out = dict(metrics)
    for name in VIEW_METRICS:
        if name in metrics:
            out["views"] = metrics[name]
            break
    return out


class FacebookConnector(PlatformConnector):
    supports_native_scheduling = True
    formats = frozenset(PostFormat)

    def schedules_natively(self, fmt: PostFormat, publish_at: datetime) -> bool:
        lead = publish_at - datetime.now(UTC)
        return fmt in NATIVE_SCHEDULING and MIN_LEAD < lead < MAX_LEAD

    @property
    def _token(self) -> str:
        return decrypt_secret(self.account.encrypted_token)["access_token"]

    @staticmethod
    def _check(r: httpx.Response) -> dict:
        if r.is_error:
            raise PlatformError("facebook", r.status_code, r.text)
        return r.json()

    def _schedule_fields(self, req: PublishRequest) -> dict:
        """published=false + scheduled_publish_time when Facebook should hold the post."""
        if self.schedules_natively(req.format, req.publish_at):
            return {"published": "false", "scheduled_publish_time": str(int(req.publish_at.timestamp()))}
        return {}

    async def publish(self, req: PublishRequest) -> PublishResult:
        if req.format != PostFormat.TEXT and not (req.media_s3_key or req.media_s3_keys):
            raise ValueError(f"{req.format} post has no media")
        handler = {
            PostFormat.REEL: self._reel, PostFormat.VIDEO: self._video, PostFormat.TEXT: self._text,
            PostFormat.PHOTO: self._photo, PostFormat.STORY: self._story, PostFormat.CAROUSEL: self._carousel,
        }[req.format]
        async with httpx.AsyncClient(timeout=120) as http:
            return await handler(http, req)

    async def _reel(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        page_id, version = self.account.external_id, get_settings().meta_graph_version
        start = self._check(await http.post(graph_url(f"{page_id}/video_reels"), data={
            "upload_phase": "start", "access_token": self._token,
        }))
        video_id = start["video_id"]
        # Hosted-file upload: Meta pulls the file from S3 directly.
        self._check(await http.post(
            f"https://rupload.facebook.com/video-upload/{version}/{video_id}",
            headers={"Authorization": f"OAuth {self._token}",
                     "file_url": presigned_get_url(req.media_s3_key, expires_s=3600)},
        ))
        finish = {"upload_phase": "finish", "video_id": video_id, "description": req.caption,
                  "title": req.title, "access_token": self._token}
        if self.schedules_natively(req.format, req.publish_at):
            finish |= {"video_state": "SCHEDULED", "scheduled_publish_time": str(int(req.publish_at.timestamp()))}
            status = "scheduled"
        else:
            finish["video_state"] = "PUBLISHED"
            status = "published"
        self._check(await http.post(graph_url(f"{page_id}/video_reels"), data=finish))
        return PublishResult(remote_id=video_id, status=status, permalink=f"https://www.facebook.com/reel/{video_id}")

    async def _video(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        sched = self._schedule_fields(req)
        url = graph_url(f"{self.account.external_id}/videos").replace("://graph.", "://graph-video.")
        data = self._check(await http.post(url, data={
            "file_url": presigned_get_url(req.media_s3_key, expires_s=6 * 3600),
            "title": req.title, "description": req.caption, "access_token": self._token, **sched,
        }))
        return PublishResult(remote_id=data["id"], status="scheduled" if sched else "published",
                             permalink=f"https://www.facebook.com/watch/?v={data['id']}")

    async def _text(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        sched = self._schedule_fields(req)
        data = self._check(await http.post(graph_url(f"{self.account.external_id}/feed"), data={
            "message": req.caption, "access_token": self._token, **sched,
        }))
        return PublishResult(remote_id=data["id"], status="scheduled" if sched else "published",
                             permalink=f"https://www.facebook.com/{data['id']}")

    async def _photo(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        data = self._check(await http.post(graph_url(f"{self.account.external_id}/photos"), data={
            "url": presigned_get_url(req.media_s3_key, expires_s=3600),
            "caption": req.caption, "access_token": self._token,
        }))
        post_id = data.get("post_id") or data["id"]  # insights live on the post, not the photo
        return PublishResult(remote_id=post_id, status="published", permalink=f"https://www.facebook.com/{post_id}")

    async def _carousel(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        """Multi-photo post: upload each slide unpublished, then one feed post that attaches them in order."""
        page_id = self.account.external_id
        keys = req.media_s3_keys or [req.media_s3_key]
        ids = []
        for key in keys:
            photo = self._check(await http.post(graph_url(f"{page_id}/photos"), data={
                "url": presigned_get_url(key, expires_s=3600), "published": "false", "access_token": self._token,
            }))
            ids.append(photo["id"])
        data = {"message": req.caption, "access_token": self._token}
        data |= {f"attached_media[{i}]": f'{{"media_fbid":"{pid}"}}' for i, pid in enumerate(ids)}
        post = self._check(await http.post(graph_url(f"{page_id}/feed"), data=data))
        return PublishResult(remote_id=post["id"], status="published", permalink=f"https://www.facebook.com/{post['id']}")

    async def _story(self, http: httpx.AsyncClient, req: PublishRequest) -> PublishResult:
        page_id = self.account.external_id
        photo = self._check(await http.post(graph_url(f"{page_id}/photos"), data={
            "url": presigned_get_url(req.media_s3_key, expires_s=3600),
            "published": "false", "access_token": self._token,
        }))
        story = self._check(await http.post(graph_url(f"{page_id}/photo_stories"), data={
            "photo_id": photo["id"], "access_token": self._token,
        }))
        post_id = story.get("post_id") or photo["id"]
        return PublishResult(remote_id=post_id, status="published", permalink=f"https://www.facebook.com/{post_id}")

    async def fetch_metrics(self, remote_id: str, fmt: PostFormat = PostFormat.REEL) -> dict[str, float]:
        if fmt == PostFormat.STORY:
            return {}  # stories expire after 24 h; their views show in the Page's own insights
        async with httpx.AsyncClient(timeout=30) as http:
            if fmt in (PostFormat.REEL, PostFormat.VIDEO):
                data = self._check(await http.get(graph_url(f"{remote_id}/video_insights"),
                                                  params={"access_token": self._token}))
            else:
                try:
                    data = self._check(await http.get(graph_url(f"{remote_id}/insights"), params={
                        "metric": "post_media_view", "access_token": self._token}))
                except PlatformError:  # older API versions: impressions instead of views
                    data = self._check(await http.get(graph_url(f"{remote_id}/insights"), params={
                        "metric": "post_impressions", "access_token": self._token}))
        out: dict[str, float] = {}
        for m in data.get("data", []):
            value = m["values"][0]["value"] if m.get("values") else None
            if isinstance(value, (int, float)):
                out[m["name"]] = float(value)
        return normalize_views(out)


FacebookReelsConnector = FacebookConnector  # backwards-compatible name
