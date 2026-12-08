"""Contracts passed between agents. Every hand-off is schema-validated."""
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Platform(StrEnum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class PostFormat(StrEnum):
    REEL = "reel"      # vertical short video: Facebook/Instagram Reels, YouTube Shorts
    VIDEO = "video"    # landscape video, 3+ minutes (Facebook)
    PHOTO = "photo"    # single image with caption (Facebook)
    TEXT = "text"      # text-only post (Facebook)
    STORY = "story"    # 24-hour vertical image story (Facebook)
    CAROUSEL = "carousel"  # 3-10 swipeable image slides (Instagram and Facebook)


# Only reels go to every platform; the other formats are published to Facebook.
FACEBOOK_ONLY_FORMATS = frozenset({PostFormat.VIDEO, PostFormat.PHOTO, PostFormat.TEXT, PostFormat.STORY})
VIDEO_FORMATS = frozenset({PostFormat.REEL, PostFormat.VIDEO})
# Carousels go to Instagram and Facebook (YouTube has no carousel posts).
CAROUSEL_PLATFORMS = frozenset({"instagram", "facebook"})


class ChannelBrief(BaseModel):
    niche: str
    audience: str
    tone: str
    language: str = "en"
    platforms: list[Platform]
    formats: list[PostFormat] = [PostFormat.REEL]
    videos_per_run: int = 5  # posts per run, across all formats (name kept for stored briefs)
    style_guide: str = ""
    banned_topics: list[str] = []
    # The audience's timezone: posts are timed to its local peak hours (agents/playbook.py)
    timezone: str = "Asia/Kolkata"


class ContentIdea(BaseModel):
    working_title: str
    format: PostFormat = PostFormat.REEL
    hook: str = Field(description="Opening line: first 2 s of a video, or the first line of a post")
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


class StaticPost(BaseModel):
    """Photo, text or story post written by the Creator."""
    title: str = Field(description="Internal label for the dashboard, <= 90 chars")
    caption: str = Field(description="Post text. For text posts this is the whole post")
    overlay_text: str = Field(description="Photo/story only: max 8 words drawn on the image; empty for text posts")
    image_prompt: str = Field(description="Photo/story only: what the image shows, no identifiable faces or logos")
    stock_keywords: list[str] = Field(description="Photo/story only: 2-4 keywords for stock photo search")
    alt_text: str = Field(description="Photo/story only: image description for screen readers")
    hashtags: list[str]
    uses_realistic_synthetic_media: bool = False


class Slide(BaseModel):
    headline: str = Field(description="Max 8 words, drawn large on the slide")
    body: str = Field(description="Max 30 words under the headline; empty on the cover slide is fine")
    image_keywords: list[str] = Field(description="2-4 keywords for this slide's stock background photo")


class CarouselPost(BaseModel):
    """Swipeable 3-10 slide post written by the Creator."""
    title: str = Field(description="Internal label for the dashboard, <= 90 chars")
    caption: str = Field(description="Post caption: 1-3 short paragraphs, the first line stands alone")
    slides: list[Slide] = Field(description="3-10 slides: a cover that hooks, value slides, a closing slide")
    hashtags: list[str]
    uses_realistic_synthetic_media: bool = False


class PlatformPost(BaseModel):
    platform: Platform
    caption: str
    title: str | None = None
    tags: list[str] = []
    publish_at: datetime


class PublishPlan(BaseModel):
    posts: list[PlatformPost]


class RenderedAsset(BaseModel):
    media_type: Literal["video", "image", "carousel", "none"]
    media_s3_key: str | None = None  # None for text posts; the cover slide for carousels
    media_s3_keys: list[str] = []  # carousel slides, in order
    thumbnail_s3_key: str | None = None
    duration_s: float = 0
    attributions: list[str] = []
    music_source: str | None = None   # which track/library the background music came from
    music_license: str | None = None  # its licence, as recorded in the music library
