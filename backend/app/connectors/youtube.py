"""YouTube Data API v3: OAuth, resumable upload with native scheduling, analytics."""
import asyncio
import logging
import tempfile
from datetime import UTC, datetime, timedelta

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from app.connectors.base import PlatformConnector, PublishRequest, PublishResult
from app.core.config import get_settings
from app.core.integrations import setting
from app.core.security import decrypt_secret
from app.pipeline.storage import download_to

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
CATEGORY_EDUCATION = "27"


def _client_config() -> dict:
    return {"web": {
        "client_id": setting("google_client_id") or "",
        "client_secret": setting("google_client_secret") or "",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}


def make_flow(state: str | None = None) -> Flow:
    flow = Flow.from_client_config(_client_config(), scopes=SCOPES, state=state)
    flow.redirect_uri = f"{get_settings().public_base_url}/api/accounts/youtube/callback"
    return flow


def authorize_url(state: str) -> tuple[str, str | None]:
    """Returns (url, code_verifier); store the verifier alongside the CSRF state
    and pass it back to exchange_code (PKCE)."""
    flow = make_flow(state)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    return url, flow.code_verifier


def exchange_code(code: str, state: str, code_verifier: str | None = None) -> dict:
    flow = make_flow(state)
    flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    creds = flow.credentials
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    channel = yt.channels().list(part="snippet", mine=True).execute()["items"][0]
    return {
        "platform": "youtube",
        "external_id": channel["id"],
        "display_name": channel["snippet"]["title"],
        "token": {"refresh_token": creds.refresh_token, "token": creds.token},
    }


class YouTubeConnector(PlatformConnector):
    supports_native_scheduling = True

    def _creds(self) -> Credentials:
        secret = decrypt_secret(self.account.encrypted_token)
        cfg = _client_config()["web"]
        creds = Credentials(
            token=secret.get("token"),
            refresh_token=secret["refresh_token"],
            token_uri=cfg["token_uri"],
            client_id=cfg["client_id"],
            client_secret=cfg["client_secret"],
            scopes=SCOPES,
        )
        creds.refresh(Request())
        return creds

    def _upload_sync(self, req: PublishRequest) -> PublishResult:
        yt = build("youtube", "v3", credentials=self._creds(), cache_discovery=False)
        schedule = req.publish_at > datetime.now(UTC) + timedelta(minutes=15)
        body = {
            "snippet": {
                "title": req.title[:100],
                "description": req.caption[:5000],
                "tags": req.tags[:15],
                "categoryId": CATEGORY_EDUCATION,
            },
            "status": {
                # private + publishAt == native scheduled publish
                "privacyStatus": "private" if schedule else "public",
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": req.contains_synthetic_media,
            },
        }
        if schedule:
            body["status"]["publishAt"] = req.publish_at.astimezone(UTC).isoformat().replace("+00:00", "Z")

        with tempfile.TemporaryDirectory() as tmp:
            video_path = download_to(req.media_s3_key, f"{tmp}/video.mp4")
            insert = yt.videos().insert(
                part="snippet,status",
                body=body,
                media_body=MediaFileUpload(video_path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True),
            )
            response = None
            while response is None:
                _, response = insert.next_chunk(num_retries=5)  # resumable; retries 5xx
            video_id = response["id"]

            if req.thumbnail_s3_key:  # custom thumbnails require a verified channel
                thumb = download_to(req.thumbnail_s3_key, f"{tmp}/thumb.jpg")
                try:
                    yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumb)).execute()
                except Exception:
                    logging.getLogger(__name__).warning("thumbnail upload failed for %s", video_id, exc_info=True)

        return PublishResult(
            remote_id=video_id,
            status="scheduled" if schedule else "published",
            permalink=f"https://youtube.com/shorts/{video_id}",
        )

    async def publish(self, req: PublishRequest) -> PublishResult:
        # Quota: videos.insert costs 1600 units of a 10k/day default; the caller
        # checks the Redis quota counter before getting here.
        return await asyncio.to_thread(self._upload_sync, req)

    def _metrics_sync(self, remote_id: str) -> dict[str, float]:
        yta = build("youtubeAnalytics", "v2", credentials=self._creds(), cache_discovery=False)
        report = yta.reports().query(
            ids="channel==MINE",
            startDate="2020-01-01",
            endDate=datetime.now(UTC).date().isoformat(),
            metrics="views,estimatedMinutesWatched,averageViewPercentage,likes,comments,shares,subscribersGained",
            dimensions="video",
            filters=f"video=={remote_id}",
        ).execute()
        if not report.get("rows"):
            return {}
        headers = [h["name"] for h in report["columnHeaders"]][1:]
        return dict(zip(headers, map(float, report["rows"][0][1:])))

    async def fetch_metrics(self, remote_id: str, fmt=None) -> dict[str, float]:
        return await asyncio.to_thread(self._metrics_sync, remote_id)
