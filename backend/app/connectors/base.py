from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

if TYPE_CHECKING:
    from app.db.models import SocialAccount


class PublishRequest(BaseModel):
    idempotency_key: str
    video_s3_key: str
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

    def __init__(self, account: "SocialAccount"):
        self.account = account

    @abstractmethod
    async def publish(self, req: PublishRequest) -> PublishResult: ...

    @abstractmethod
    async def fetch_metrics(self, remote_id: str) -> dict[str, float]: ...


class PlatformError(RuntimeError):
    def __init__(self, platform: str, status: int, body: str):
        super().__init__(f"{platform} API error {status}: {body[:500]}")
        self.status = status


def get_connector(platform, account) -> PlatformConnector:
    from app.connectors.facebook import FacebookReelsConnector
    from app.connectors.instagram import InstagramReelsConnector
    from app.connectors.youtube import YouTubeConnector

    return {
        "youtube": YouTubeConnector,
        "instagram": InstagramReelsConnector,
        "facebook": FacebookReelsConnector,
    }[str(platform)](account)
