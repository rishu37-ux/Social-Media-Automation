"""LangGraph wiring.

strategy_graph:  START -> strategist -> END
item_graph:      START -> creator -> render -> human_review --approved--> plan_publish -> publish -> END
                                         ^            |--revise--> creator
                                         |            '--rejected--> END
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
from app.db import repo
from app.pipeline.composer import render_video
from app.pipeline.images import render_image

MAX_REVISIONS = 2

# Pydantic models stored in graph state must be allow-listed for checkpoint
# deserialization (LangGraph blocks unknown types by default).
_STATE_TYPES = (schemas.ChannelBrief, schemas.ContentIdea, schemas.ContentPlan, schemas.Scene,
                schemas.VideoScript, schemas.StaticPost, schemas.PlatformPost, schemas.PublishPlan,
                schemas.RenderedAsset, schemas.Platform, schemas.PostFormat)
CHECKPOINT_SERDE = JsonPlusSerializer(allowed_msgpack_modules=[(t.__module__, t.__name__) for t in _STATE_TYPES])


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
    else:
        asset = await asyncio.to_thread(render_image, item_id, state["script"], fmt)
    if asset.media_s3_key:
        await repo.save_asset(item_id, asset)
    return {"asset": asset}


async def human_review_node(state: ItemState) -> dict:
    if await repo.channel_auto_publish(state["content_item_id"]):
        return {"review": "approved"}
    await repo.set_item_status(state["content_item_id"], "awaiting_approval")
    # Pauses the run; state is checkpointed in Postgres. The API resumes it with
    # Command(resume={"decision": ..., "notes": ...}) when the operator acts.
    decision = interrupt(
        {
            "content_item_id": state["content_item_id"],
            "script": state["script"].model_dump(mode="json"),
            "format": state["idea"].format.value,
            "media_s3_key": state["asset"].media_s3_key,
        }
    )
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
    g.add_node("render", render_node)
    g.add_node("human_review", human_review_node)
    g.add_node("plan_publish", plan_publish_node)
    g.add_node("publish", publish_node)

    g.add_edge(START, "creator")
    g.add_edge("creator", "render")
    g.add_edge("render", "human_review")
    g.add_conditional_edges("human_review", route_after_review)
    g.add_edge("plan_publish", "publish")
    g.add_edge("publish", END)
    return g


__all__ = ["build_strategy_graph", "build_item_graph", "CHECKPOINT_SERDE"]
