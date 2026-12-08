"""Clip items: reels cut from your own long videos and streams (pipeline/clipper.py).

clip_graph:  START -> clip_check --ok--> request_review -> human_review --approved--> plan_publish -> publish -> END
                        ^    '--blocked, auto-fix--> clip_rewrite        |--revise--> clip_rewrite
                        '---------------------------------'               '--rejected--> END

The video is already cut; what can change is the title, caption and hashtags, so "request
changes" and rules-check fixes rewrite those (the hook stays burned into the video).
"""
from types import SimpleNamespace
from typing import Literal

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.graph import MAX_AUTO_FIXES, MAX_REVISIONS, human_review_node, request_review_node, route_after_request
from app.agents.publisher import plan_publish_node, publish_node
from app.agents.state import ItemState
from app.compliance import check_post
from app.core.llm import structured_call
from app.db import repo


class ClipText(BaseModel):
    title: str = Field(description="Reel title, <= 80 chars")
    caption: str = Field(description="1-3 sentences, no engagement bait")
    hashtags: list[str]


REWRITE_SYSTEM = """You rewrite the title, caption and hashtags of a reel cut from a longer video. The video
itself can't change. Keep the language of the original. Never ask for likes, comments, shares, tags or votes.
"""


def _text_of(script) -> SimpleNamespace:
    """What the rules check reads for a clip: the words we wrote (title, caption, hook), not the speech."""
    hook = script.scenes[0].on_screen_text if script.scenes else ""
    return SimpleNamespace(title=script.title, description=script.description, caption="", overlay_text=hook,
                           hashtags=script.hashtags)


async def clip_check_node(state: ItemState) -> dict:
    item_id, script = state["content_item_id"], state["script"]
    report = check_post(_text_of(script), state["brief"].banned_topics, await repo.previous_post_texts(item_id))
    issues = [{"code": i.code, "severity": i.severity, "excerpt": i.excerpt} for i in report.issues]
    if not report.ok:
        await repo.log_event(item_id, "rules", "rules_blocked", "Rules check found problems: "
                             + "; ".join(i.message for i in report.blocking), {"issues": issues})
    else:
        await repo.log_event(item_id, "rules", "rules_warned" if report.issues else "rules_passed",
                             "Rules check passed" + (" with warnings." if report.issues else "."), {"issues": issues})
    compliance = report.to_dict()
    await repo.save_compliance(item_id, compliance)
    update: dict = {"compliance": compliance}
    if not report.ok and state.get("auto_fixes", 0) < MAX_AUTO_FIXES:
        await repo.log_event(item_id, "rules", "sent_back", "Rewriting the title and caption to fix it.",
                             {"attempt": state.get("auto_fixes", 0) + 1, "max": MAX_AUTO_FIXES})
        update |= {"review": "revise", "auto_fix": True, "auto_fixes": state.get("auto_fixes", 0) + 1,
                   "review_notes": report.notes_for_writer()}
    return update


def route_after_clip_check(state: ItemState) -> Literal["clip_rewrite", "request_review"]:
    return "clip_rewrite" if state.get("auto_fix") else "request_review"


async def clip_rewrite_node(state: ItemState) -> dict:
    script = state["script"]
    lessons = await repo.page_lessons(state["content_item_id"])
    user = (f"Current title: {script.title}\nCurrent caption: {script.description}\nHashtags: {script.hashtags}\n"
            f"What the video says: {script.scenes[0].voiceover[:1500] if script.scenes else ''}\n\n"
            f"Change requested: {state.get('review_notes', '')}" + (f"\n\n{lessons}" if lessons else ""))
    text = await structured_call(system=REWRITE_SYSTEM, user=user, schema=ClipText, effort="low")
    new = script.model_copy(update={"title": text.title, "idea_title": text.title, "description": text.caption,
                                    "hashtags": text.hashtags,
                                    "youtube_tags": [h.lstrip("#") for h in text.hashtags]})
    await repo.save_script(state["content_item_id"], new.model_dump(mode="json"))
    await repo.log_event(state["content_item_id"], "creator", "drafted", f"Rewrote the title and caption: {new.title}",
                         {"title": new.title, "draft": state.get("revisions", 0) + state.get("auto_fixes", 0) + 1})
    revised = 0 if state.get("auto_fix") else 1
    return {"script": new, "review": None, "auto_fix": False, "revisions": state.get("revisions", 0) + revised}


def route_after_clip_review(state: ItemState) -> Literal["plan_publish", "clip_rewrite", "__end__"]:
    if state["review"] == "approved":
        return "plan_publish"
    if state["review"] == "revise" and state.get("revisions", 0) < MAX_REVISIONS:
        return "clip_rewrite"
    return END


def build_clip_graph() -> StateGraph:
    g = StateGraph(ItemState)
    g.add_node("clip_check", clip_check_node)
    g.add_node("clip_rewrite", clip_rewrite_node)
    g.add_node("request_review", request_review_node)
    g.add_node("human_review", human_review_node)
    g.add_node("plan_publish", plan_publish_node)
    g.add_node("publish", publish_node)
    g.add_edge(START, "clip_check")
    g.add_conditional_edges("clip_check", route_after_clip_check)
    g.add_edge("clip_rewrite", "clip_check")
    g.add_conditional_edges("request_review", route_after_request)
    g.add_conditional_edges("human_review", route_after_clip_review)
    g.add_edge("plan_publish", "publish")
    g.add_edge("publish", END)
    return g
