"""Human-in-the-loop flow of the item graph with LLM, render and publish stubbed."""
import asyncio

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents import graph as G
from app.agents.schemas import ChannelBrief, ContentIdea, RenderedAsset, StaticPost, VideoScript

BRIEF = ChannelBrief(niche="Space", audience="a", tone="t", platforms=["facebook"], banned_topics=["astrology"])


def stub_repo(monkeypatch, auto_publish=False, saved=None, events=None):
    async def noop(*a, **k):
        return None

    async def log_event(item_id, actor, kind, message, data=None, user_id=None):
        if events is not None:
            events.append((actor, kind))

    async def auto(*a, **k):
        return auto_publish

    async def previous(*a, **k):
        return []

    async def save_compliance(item_id, report):
        if saved is not None:
            saved.append(report)

    async def no_lessons(*a, **k):
        return ""

    for fn in ("save_script", "set_item_status", "save_asset", "reset_streak_for_block"):
        monkeypatch.setattr(G.repo, fn, noop)
    monkeypatch.setattr(G.repo, "page_lessons", no_lessons)
    monkeypatch.setattr(G.repo, "channel_auto_publish", auto)
    monkeypatch.setattr(G.repo, "previous_post_texts", previous)
    monkeypatch.setattr(G.repo, "save_compliance", save_compliance)
    monkeypatch.setattr(G.repo, "log_event", log_event)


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
                        lambda *a: RenderedAsset(media_type="video", media_s3_key="v", thumbnail_s3_key="t",
                                                 duration_s=30, music_license="Pixabay Content License"))
    events = []
    stub_repo(monkeypatch, events=events)

    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    cfg = {"configurable": {"thread_id": "item-1"}}

    async def run():
        idea = ContentIdea(working_title="w", format="reel", hook="h", angle="a", why_now="n",
                           target_platforms=["youtube"], suggested_publish_at="2026-12-10T15:00:00Z")
        r = await graph.ainvoke({"content_item_id": "item-1", "brief": BRIEF, "idea": idea, "revisions": 0,
                                 "results": []}, cfg)
        assert "__interrupt__" in r and calls["creator"] == 1
        r = await graph.ainvoke(Command(resume={"decision": "revise", "notes": "punchier hook"}), cfg)
        assert "__interrupt__" in r and calls["creator"] == 2
        r = await graph.ainvoke(Command(resume={"decision": "approved"}), cfg)
        assert r["review"] == "approved" and calls["publish"] == 1
        assert r["script"].title == "draft-2"
        assert r["results"] == [{"platform": "youtube", "status": "scheduled"}]
        # one review request per draft, not another one when the approval resumes the run
        assert [k for _, k in events].count("review_requested") == 2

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
    stub_repo(monkeypatch)
    monkeypatch.setattr(G.repo, "save_asset", save_asset)

    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    idea = ContentIdea(working_title="w", format="text", hook="h", angle="a", why_now="n",
                       target_platforms=["facebook"], suggested_publish_at="2026-12-10T15:00:00Z")
    r = asyncio.run(graph.ainvoke({"content_item_id": "item-t", "brief": BRIEF, "idea": idea, "revisions": 0,
                                   "results": []}, {"configurable": {"thread_id": "item-t"}}))
    assert rendered == [] and saved == []  # nothing to render or store for a text post
    assert r["asset"].media_type == "none"
    assert r["__interrupt__"][0].value["format"] == "text"


def _idea(fmt="text"):
    return ContentIdea(working_title="w", format=fmt, hook="h", angle="a", why_now="n",
                       target_platforms=["facebook"], suggested_publish_at="2026-12-10T15:00:00Z")


def _post(caption):
    return StaticPost(title="t", caption=caption, overlay_text="", image_prompt="", stock_keywords=[],
                      alt_text="", hashtags=[])


def _run(graph, thread, **state):
    base = {"content_item_id": thread, "brief": BRIEF, "idea": _idea(), "revisions": 0, "results": []}
    return asyncio.run(graph.ainvoke(base | state, {"configurable": {"thread_id": thread}}))


def test_rules_check_sends_bait_back_to_creator(monkeypatch):
    drafts = iter(["Like this post and share it with your friends!", "Which planet would you visit first?"])
    seen_notes = []

    async def creator(state):
        if state.get("auto_fix"):
            seen_notes.append(state["review_notes"])
        return {"script": _post(next(drafts)), "review": None, "auto_fix": False}

    published = []

    async def publish(state):
        published.append(1)
        return {"results": []}

    async def plan(state):
        return {"publish_plan": None}

    events = []
    stub_repo(monkeypatch, auto_publish=True, events=events)
    monkeypatch.setattr(G, "creator_node", creator)
    monkeypatch.setattr(G, "plan_publish_node", plan)
    monkeypatch.setattr(G, "publish_node", publish)
    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    r = _run(graph, "fix-1")
    assert len(seen_notes) == 1 and "react baiting" in seen_notes[0] and "share baiting" in seen_notes[0]
    assert r["auto_fixes"] == 1 and r["revisions"] == 0      # the automatic fix didn't use the reviewer's budget
    assert r["compliance"]["ok"] and published == [1]         # clean second draft auto-published
    assert events == [("creator", "drafted"), ("rules", "rules_blocked"), ("rules", "sent_back"),
                      ("creator", "drafted"), ("rules", "rules_passed"), ("renderer", "rendered"),
                      ("system", "auto_approved")]


def test_persistent_bait_never_auto_publishes(monkeypatch):
    calls = []

    async def creator(state):
        calls.append(1)
        return {"script": _post("Tag a friend who loves space!"), "review": None, "auto_fix": False}

    saved = []
    stub_repo(monkeypatch, auto_publish=True, saved=saved)
    monkeypatch.setattr(G, "creator_node", creator)
    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    r = _run(graph, "fix-2")
    assert len(calls) == 1 + G.MAX_AUTO_FIXES                 # original + automatic rewrites, then stop
    assert "__interrupt__" in r                               # waits for a person despite auto-publish
    payload = r["__interrupt__"][0].value
    assert payload["compliance"]["ok"] is False and saved[-1]["issues"][0]["code"] == "engagement_bait_tag"

    # approving anyway is refused: the post goes back for changes instead of publishing
    r = asyncio.run(graph.ainvoke(Command(resume={"decision": "approved"}),
                                  {"configurable": {"thread_id": "fix-2"}}))
    assert "results" not in r or r["results"] == []
    assert len(calls) == 1 + G.MAX_AUTO_FIXES + 1


def test_unlicensed_music_blocks_after_render(monkeypatch):
    async def creator(state):
        return {"script": VideoScript(idea_title="i", scenes=[], music_mood="calm", title="Venus spins backwards",
                                      description="d", hashtags=[], youtube_tags=[],
                                      uses_realistic_synthetic_media=False), "review": None, "auto_fix": False}

    stub_repo(monkeypatch, auto_publish=True)
    monkeypatch.setattr(G, "creator_node", creator)
    monkeypatch.setattr(G, "render_video", lambda *a: RenderedAsset(media_type="video", media_s3_key="v",
                                                                    music_source="music/old-track.mp3",
                                                                    music_license="Replace with the licence"))
    graph = G.build_item_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    r = _run(graph, "music-1", idea=_idea("reel"))
    assert "__interrupt__" in r and r["compliance"]["issues"][0]["code"] == "music_licence"
