import logging

from app.agents.prompts import (
    CREATOR_CAROUSEL_SYSTEM,
    CREATOR_LONG_VIDEO_SYSTEM,
    CREATOR_STATIC_SYSTEM,
    CREATOR_SYSTEM,
)
from app.agents.schemas import CarouselPost, PostFormat, StaticPost, VideoScript
from app.agents.state import ItemState
from app.core.llm import structured_call

log = logging.getLogger(__name__)

# (min, max) total seconds per video format
DURATION_LIMITS = {PostFormat.REEL: (0.0, 60.0), PostFormat.VIDEO: (180.0, 420.0)}


async def _lessons(item_id: str) -> str:
    """The page brain's lessons; writing goes on without them if they can't be read."""
    from app.db import repo

    try:
        return await repo.page_lessons(item_id)
    except Exception as exc:
        log.warning("page lessons unavailable for %s: %s", item_id, exc)
        return ""


async def creator_node(state: ItemState) -> dict:
    idea = state["idea"]
    brief_json = state["brief"].model_dump_json(indent=2)
    user = f"Write the {idea.format.value} for this idea:\n{idea.model_dump_json(indent=2)}"
    lessons = await _lessons(state["content_item_id"]) if state.get("content_item_id") else ""
    if lessons:
        user += f"\n\n{lessons}"
    if state.get("review") == "revise":
        who = "An automatic rules check rejected" if state.get("auto_fix") else "The reviewer asked for changes to"
        user += f"\n\n{who} the previous draft:\n{state.get('review_notes', '')}"
        user += f"\n\nPrevious draft:\n{state['script'].model_dump_json(indent=2)}"

    if idea.format in DURATION_LIMITS:
        system = (CREATOR_SYSTEM if idea.format == PostFormat.REEL else CREATOR_LONG_VIDEO_SYSTEM).format(brief=brief_json)
        script = await structured_call(system=system, user=user, schema=VideoScript,
                                       effort="medium", max_tokens=32000 if idea.format == PostFormat.VIDEO else 16000)
        lo, hi = DURATION_LIMITS[idea.format]
        total = sum(s.est_seconds for s in script.scenes)
        if not lo <= total <= hi:
            raise ValueError(f"{idea.format.value} script is {total:.0f}s, outside {lo:.0f}-{hi:.0f}s; retry")
    elif idea.format == PostFormat.CAROUSEL:
        system = CREATOR_CAROUSEL_SYSTEM.format(brief=brief_json)
        script = await structured_call(system=system, user=user, schema=CarouselPost, effort="medium")
        if not 3 <= len(script.slides) <= 10:
            raise ValueError(f"carousel has {len(script.slides)} slides, need 3-10; retry")
    else:
        system = CREATOR_STATIC_SYSTEM.format(format=idea.format.value, brief=brief_json)
        script = await structured_call(system=system, user=user, schema=StaticPost, effort="low")
        if idea.format != PostFormat.TEXT and not script.stock_keywords:
            raise ValueError(f"{idea.format.value} post has no image keywords; retry")

    # Automatic fixes don't use up the reviewer's revision budget.
    revised = 1 if state.get("review") == "revise" and not state.get("auto_fix") else 0
    return {"script": script, "review": None, "auto_fix": False, "revisions": state.get("revisions", 0) + revised}
