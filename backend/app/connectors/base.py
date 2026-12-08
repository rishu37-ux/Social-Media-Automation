from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from app.agents.schemas import PostFormat

if TYPE_CHECKING:
    from app.db.models import SocialAccount


class PublishRequest(BaseModel):
    idempotency_key: str
    format: PostFormat = PostFormat.REEL
    media_s3_key: str | None = None  # mp4 for reels/videos, jpg for photos/stories, None for text
    media_s3_keys: list[str] = []  # carousel slides (jpg), in order
    thumbnail_s3_key: str | None = None
    title: str
    caption: str
    tags: list[str] = []
    publish_at: datetime
    contains_synthetic_media: bool = False


class PublishResult(BaseModel):
    remote_id: str
    status: Literal["published", "scheduled"]
    permalink: str | None = None


class PlatformConnector(ABC):
    supports_native_scheduling: bool = False
    formats: frozenset[PostFormat] = frozenset({PostFormat.REEL})

    def schedules_natively(self, fmt: PostFormat, publish_at: datetime) -> bool:
        """True if the platform itself can hold this post until publish_at."""
        return self.supports_native_scheduling

    def __init__(self, account: "SocialAccount"):
        self.account = account

    @abstractmethod
    async def publish(self, req: PublishRequest) -> PublishResult: ...

    @abstractmethod
    async def fetch_metrics(self, remote_id: str, fmt: PostFormat = PostFormat.REEL) -> dict[str, float]:
        """Latest lifetime metrics for a post. Must include a "views" key when the platform reports one."""


class PlatformError(RuntimeError):
    def __init__(self, platform: str, status: int, body: str):
        super().__init__(f"{platform} API error {status}: {body[:500]}")
        self.status = status


def get_connector(platform, account) -> PlatformConnector:
    from app.connectors.facebook import FacebookConnector
    from app.connectors.instagram import InstagramReelsConnector
    from app.connectors.youtube import YouTubeConnector

    return {
        "youtube": YouTubeConnector,
        "instagram": InstagramReelsConnector,
        "facebook": FacebookConnector,
    }[str(platform)](account)
