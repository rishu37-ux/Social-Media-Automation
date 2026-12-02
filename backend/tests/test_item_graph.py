"""Human-in-the-loop flow of the item graph with LLM, render and publish stubbed."""
import asyncio

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents import graph as G
from app.agents.schemas import ContentIdea, RenderedAsset, StaticPost, VideoScript


def test_revise_then_approve_publishes_once(monkeypatch):
    calls = {"creator": 0, "publish": 0}

    async def creator(state):
        calls["creator"] += 1
        return {"script": VideoScript(
            idea_title="i", scenes=[], music_mood="calm", title=f"draft-{calls['creator']}", description="",
            hashtags=[], youtube_tags=[], uses_realistic_synthetic_media=False), "review": None}

    async def noop(*a, **k):
        return False

    async def publish(state):
        calls["publish"] += 1
        return {"results": [{"platform": "youtube", "status": "scheduled"}]}

    async def plan(state):
        return {"publish_plan": None}

    monkeypatch.setattr(G, "creator_node", creator)
    monkeypatch.setattr(G, "plan_publish_node", plan)
    monkeypatch.setattr(G, "publish_node", publish)
    monkeypatch.setattr(G, "render_video",
                        lambda *a: RenderedAsset(media_type="video", media_s3_key="v", thumbnail_s3_key="t", duration_s=30))
    for fn in ("save_script", "set_item_status", "save_asset", "channel_auto_publish"):
        monkeypatch.setattr(G.repo, fn, noop)

    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    cfg = {"configurable": {"thread_id": "item-1"}}

    async def run():
        idea = ContentIdea(working_title="w", format="reel", hook="h", angle="a", why_now="n",
                           target_platforms=["youtube"], suggested_publish_at="2026-12-10T15:00:00Z")
        r = await graph.ainvoke({"content_item_id": "item-1", "brief": None, "idea": idea, "revisions": 0,
                                 "results": []}, cfg)
        assert "__interrupt__" in r and calls["creator"] == 1
        r = await graph.ainvoke(Command(resume={"decision": "revise", "notes": "punchier hook"}), cfg)
        assert "__interrupt__" in r and calls["creator"] == 2
        r = await graph.ainvoke(Command(resume={"decision": "approved"}), cfg)
        assert r["review"] == "approved" and calls["publish"] == 1
        assert r["script"].title == "draft-2"
        assert r["results"] == [{"platform": "youtube", "status": "scheduled"}]

    asyncio.run(run())


def test_reject_ends_without_publishing():
    state = {"review": "rejected"}
    assert G.route_after_review(state) == G.END
    assert G.route_after_review({"review": "revise", "revisions": G.MAX_REVISIONS}) == G.END
    assert G.route_after_review({"review": "revise", "revisions": 0}) == "creator"


def test_text_post_skips_render(monkeypatch):
    rendered = []

    async def creator(state):
        return {"script": StaticPost(title="t", caption="A question worth discussing?", overlay_text="",
                                     image_prompt="", stock_keywords=[], alt_text="", hashtags=[]), "review": None}

    async def noop(*a, **k):
        return False

    saved = []

    async def save_asset(item_id, asset):
        saved.append(asset)

    monkeypatch.setattr(G, "creator_node", creator)
    monkeypatch.setattr(G, "render_video", lambda *a: rendered.append("video"))
    monkeypatch.setattr(G, "render_image", lambda *a: rendered.append("image"))
    for fn in ("save_script", "set_item_status", "channel_auto_publish"):
        monkeypatch.setattr(G.repo, fn, noop)
    monkeypatch.setattr(G.repo, "save_asset", save_asset)

    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    idea = ContentIdea(working_title="w", format="text", hook="h", angle="a", why_now="n",
                       target_platforms=["facebook"], suggested_publish_at="2026-12-10T15:00:00Z")
    r = asyncio.run(graph.ainvoke({"content_item_id": "item-t", "brief": None, "idea": idea, "revisions": 0,
                                   "results": []}, {"configurable": {"thread_id": "item-t"}}))
    assert rendered == [] and saved == []  # nothing to render or store for a text post
    assert r["asset"].media_type == "none"
    assert r["__interrupt__"][0].value["format"] == "text"
