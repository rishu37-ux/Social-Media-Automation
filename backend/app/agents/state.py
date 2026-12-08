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
    revisions: int          # reviewer-requested revisions
    auto_fix: bool          # the current revision was requested by the rules check, not a person
    auto_fixes: int         # automatic rules-check revisions so far
    compliance: dict        # latest rules-check report (compliance.Report.to_dict())
    publish_plan: PublishPlan
    results: Annotated[list[dict], operator.add]


class StrategyState(TypedDict, total=False):
    """One Strategist pass. Each resulting idea becomes its own ItemState thread,
    so every video gets an independent approval and can fail/retry alone."""

    run_id: str
    brief: ChannelBrief
    analytics_summary: str
    lessons: str  # this page's brain (agents/brain.py), as prompt text
    network_topics: list[str]  # what the workspace's other pages post this week (central brain)
    insights: dict | None  # the Analyst's learnings (best hours etc.), see automation/analyst.py
    recent_titles: list[str]
    plan: ContentPlan
