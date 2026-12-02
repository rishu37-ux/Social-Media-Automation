"""Contracts passed between agents. Every hand-off is schema-validated."""
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Platform(StrEnum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class ChannelBrief(BaseModel):
    niche: str
    audience: str
    tone: str
    language: str = "en"
    platforms: list[Platform]
    videos_per_run: int = 5
    style_guide: str = ""
    banned_topics: list[str] = []


class ContentIdea(BaseModel):
    working_title: str
    hook: str = Field(description="First 2 seconds of voiceover; must stop the scroll")
    angle: str
    why_now: str = Field(description="Reasoning tied to analytics or trends")
    target_platforms: list[Platform]
    suggested_publish_at: datetime


class ContentPlan(BaseModel):
    strategy_notes: str
    ideas: list[ContentIdea]


class Scene(BaseModel):
    voiceover: str = Field(description="Narration spoken during this scene")
    on_screen_text: str = Field(description="Max 6 words, shown large")
    visual_prompt: str = Field(description="Prompt for a text-to-video model, vertical 9:16, no people's faces")
    stock_keywords: list[str] = Field(description="2-4 keywords for stock footage search")
    est_seconds: float


class VideoScript(BaseModel):
    idea_title: str
    scenes: list[Scene]
    music_mood: str = Field(description="One of: calm, uplifting, dramatic, mysterious, energetic, lofi")
    title: str = Field(description="<= 90 chars")
    description: str
    hashtags: list[str]
    youtube_tags: list[str]
    uses_realistic_synthetic_media: bool = Field(
        description="True if visuals would be generated realistic footage (disclosure required)"
    )


class PlatformPost(BaseModel):
    platform: Platform
    caption: str
    title: str | None = None
    tags: list[str] = []
    publish_at: datetime


class PublishPlan(BaseModel):
    posts: list[PlatformPost]


class RenderedAsset(BaseModel):
    video_s3_key: str
    thumbnail_s3_key: str
    duration_s: float
    attributions: list[str] = []
