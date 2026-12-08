"""LangGraph wiring.

strategy_graph:  START -> strategist -> END
item_graph:      START -> creator -> check_content -> render -> request_review -> human_review --approved--> plan_publish -> publish -> END
                            ^              |                         |--revise--> creator
                            '-- auto-fix --'                         '--rejected--> END
"""
import asyncio
from typing import Literal

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents import schemas
from app.agents.creator import creator_node
from app.agents.publisher import plan_publish_node, publish_node
from app.agents.state import ItemState, StrategyState
from app.agents.strategist import strategist_node
from app.compliance import check_asset, check_post
from app.db import repo
from app.pipeline.composer import render_video
from app.pipeline.images import render_carousel, render_image

MAX_REVISIONS = 2
MAX_AUTO_FIXES = 2  # rules-check rewrites before a person has to look

# Pydantic models stored in graph state must be allow-listed for checkpoint
# deserialization (LangGraph blocks unknown types by default).
_STATE_TYPES = (schemas.ChannelBrief, schemas.ContentIdea, schemas.ContentPlan, schemas.Scene,
                schemas.VideoScript, schemas.StaticPost, schemas.Slide, schemas.CarouselPost, schemas.PlatformPost, schemas.PublishPlan,
                schemas.RenderedAsset, schemas.Platform, schemas.PostFormat)
CHECKPOINT_SERDE = JsonPlusSerializer(allowed_msgpack_modules=[(t.__module__, t.__name__) for t in _STATE_TYPES])


async def check_content_node(state: ItemState) -> dict:
    """Rules check on the Creator's draft (engagement bait, banned topics, copies of earlier posts...).
    Blocking issues go straight back to the Creator, up to MAX_AUTO_FIXES times."""
    item_id, script = state["content_item_id"], state["script"]
    draft_no = state.get("revisions", 0) + state.get("auto_fixes", 0) + 1
    await repo.log_event(item_id, "creator", "drafted", f"Wrote draft {draft_no}: {script.title}",
                         {"title": script.title, "draft": draft_no,
                          "hook": getattr(script, "overlay_text", "") or getattr(script, "description", "")})
    previous = await repo.previous_post_texts(item_id)
    report = check_post(script, state["brief"].banned_topics, previous)
    issues = [{"code": i.code, "severity": i.severity, "excerpt": i.excerpt} for i in report.issues]
    if not report.ok:
        await repo.log_event(item_id, "rules", "rules_blocked", "Rules check found problems: "
                             + "; ".join(i.message for i in report.blocking), {"issues": issues})
    elif report.issues:
        await repo.log_event(item_id, "rules", "rules_warned", "Rules check passed with warnings.", {"issues": issues})
    else:
        await repo.log_event(item_id, "rules", "rules_passed", "Rules check passed.", {})
    update: dict = {"compliance": report.to_dict()}
    if not report.ok and state.get("auto_fixes", 0) < MAX_AUTO_FIXES:
        await repo.log_event(item_id, "rules", "sent_back", "Sent back to the Creator to fix automatically.",
                             {"attempt": state.get("auto_fixes", 0) + 1, "max": MAX_AUTO_FIXES})
        update |= {"review": "revise", "auto_fix": True, "auto_fixes": state.get("auto_fixes", 0) + 1,
                   "review_notes": "Fix these Facebook-policy problems and keep everything else:\n"
                                   + report.notes_for_writer()}
    return update


def route_after_check(state: ItemState) -> Literal["creator", "render"]:
    return "creator" if state.get("auto_fix") else "render"


async def render_node(state: ItemState) -> dict:
    await repo.save_script(state["content_item_id"], state["script"].model_dump(mode="json"))
    await repo.set_item_status(state["content_item_id"], "rendering")
    item_id, fmt = state["content_item_id"], state["idea"].format
    # CPU-heavy FFmpeg/Pillow work runs in a thread; the graph itself runs on the
    # dedicated `agents` Celery queue, renders scale via worker concurrency.
    if fmt in schemas.VIDEO_FORMATS:
        asset = await asyncio.to_thread(render_video, item_id, state["script"], state["brief"],
                                        fmt == schemas.PostFormat.VIDEO)
    elif fmt == schemas.PostFormat.TEXT:
        asset = schemas.RenderedAsset(media_type="none")
    elif fmt == schemas.PostFormat.CAROUSEL:
        asset = await asyncio.to_thread(render_carousel, item_id, state["script"])
    else:
        asset = await asyncio.to_thread(render_image, item_id, state["script"], fmt)
    if asset.media_s3_key:
        await repo.save_asset(item_id, asset)
    await repo.log_event(item_id, "renderer", "rendered",
                         {"video": f"Rendered a {asset.duration_s:.0f}-second video", "image": "Made the image",
                          "carousel": f"Made {len(asset.media_s3_keys)} carousel slides",
                          "none": "Text post: nothing to render"}[asset.media_type]
                         + (f" with music ({asset.music_license})" if asset.music_source
                            else " with the voiceover only" if asset.media_type == "video" else "") + ".",
                         {"media_type": asset.media_type, "duration_s": asset.duration_s, "slides": len(asset.media_s3_keys),
                          "music": asset.music_source, "music_license": asset.music_license})
    # Media checks (music licence) join the text checks from check_content.
    report = check_asset(asset, fmt.value)
    compliance = state.get("compliance") or {"ok": True, "issues": []}
    issues = compliance["issues"] + report.to_dict()["issues"]
    compliance = {"ok": not any(i["severity"] == "block" for i in issues), "issues": issues}
    await repo.save_compliance(item_id, compliance)
    return {"asset": asset, "compliance": compliance}


async def request_review_node(state: ItemState) -> dict:
    """Side effects before the pause, in their own step: LangGraph re-runs the interrupted step from
    its start when it resumes, so anything here would otherwise happen twice."""
    blocked = not (state.get("compliance") or {}).get("ok", True)
    if blocked:  # a page publishing on its own goes back to asking first
        reset = await repo.reset_streak_for_block(state["content_item_id"])
        if reset and reset["paused"]:
            from app.automation.common import log

            await log(reset["workspace_id"], "autopilot", "paused",
                      f"Publishing without review is paused for “{reset['niche']}”: the rules check blocked a post.")
    # Auto-publish only clean posts on pages that earned it; everything else waits for a person.
    if not blocked and await repo.channel_auto_publish(state["content_item_id"]):
        await repo.log_event(state["content_item_id"], "system", "auto_approved",
                             "Approved automatically (the brief publishes without review).", {})
        return {"review": "approved"}
    await repo.set_item_status(state["content_item_id"], "awaiting_approval")
    await repo.log_event(state["content_item_id"], "system", "review_requested", "Waiting for your review.",
                         {"blocked": blocked})
    return {"review": "pending"}


def route_after_request(state: ItemState) -> Literal["plan_publish", "human_review"]:
    return "plan_publish" if state.get("review") == "approved" else "human_review"


async def human_review_node(state: ItemState) -> dict:
    blocked = not (state.get("compliance") or {}).get("ok", True)
    # Pauses the run; state is checkpointed in Postgres. The API resumes it with
    # Command(resume={"decision": ..., "notes": ...}) when the operator acts.
    decision = interrupt(
        {
            "content_item_id": state["content_item_id"],
            "script": state["script"].model_dump(mode="json"),
            "format": state["idea"].format.value,
            "media_s3_key": state["asset"].media_s3_key,
            "compliance": state.get("compliance"),
        }
    )
    if decision["decision"] == "approved" and blocked:
        # The API refuses this too; never publish a post with blocking issues.
        return {"review": "revise", "review_notes": decision.get("notes", ""), "auto_fix": False}
    return {"review": decision["decision"], "review_notes": decision.get("notes", "")}


def route_after_review(state: ItemState) -> Literal["creator", "plan_publish", "__end__"]:
    if state["review"] == "approved":
        return "plan_publish"
    if state["review"] == "revise" and state.get("revisions", 0) < MAX_REVISIONS:
        return "creator"
    return END


def build_strategy_graph() -> StateGraph:
    g = StateGraph(StrategyState)
    g.add_node("strategist", strategist_node)
    g.add_edge(START, "strategist")
    g.add_edge("strategist", END)
    return g


def build_item_graph() -> StateGraph:
    g = StateGraph(ItemState)
    g.add_node("creator", creator_node)
    g.add_node("check_content", check_content_node)
    g.add_node("render", render_node)
    g.add_node("request_review", request_review_node)
    g.add_node("human_review", human_review_node)
    g.add_node("plan_publish", plan_publish_node)
    g.add_node("publish", publish_node)

    g.add_edge(START, "creator")
    g.add_edge("creator", "check_content")
    g.add_conditional_edges("check_content", route_after_check)
    g.add_edge("render", "request_review")
    g.add_conditional_edges("request_review", route_after_request)
    g.add_conditional_edges("human_review", route_after_review)
    g.add_edge("plan_publish", "publish")
    g.add_edge("publish", END)
    return g


__all__ = ["build_strategy_graph", "build_item_graph", "CHECKPOINT_SERDE"]
