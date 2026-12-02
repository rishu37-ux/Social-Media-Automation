import operator
from typing import Annotated, Literal, TypedDict

from app.agents.schemas import (
    ChannelBrief,
    ContentIdea,
    ContentPlan,
    PublishPlan,
    RenderedAsset,
    StaticPost,
    VideoScript,
)


class ItemState(TypedDict, total=False):
    """State for one video; LangGraph thread_id == content_item_id."""

    run_id: str
    content_item_id: str
    brief: ChannelBrief
    idea: ContentIdea
    script: VideoScript | StaticPost
    asset: RenderedAsset
    review: Literal["approved", "rejected", "revise"]
    review_notes: str
    revisions: int
    publish_plan: PublishPlan
    results: Annotated[list[dict], operator.add]


class StrategyState(TypedDict, total=False):
    """One Strategist pass. Each resulting idea becomes its own ItemState thread,
    so every video gets an independent approval and can fail/retry alone."""

    run_id: str
    brief: ChannelBrief
    analytics_summary: str
    recent_titles: list[str]
    plan: ContentPlan
