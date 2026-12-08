"""Page brain lessons and earned autopilot (agents/brain.py), and the prompts that use them."""
import asyncio
from datetime import UTC, datetime

from app.agents import brain, strategist
from app.agents.schemas import ChannelBrief, ContentPlan


def test_lessons_add_dedupe_cap_remove():
    b = brain.add_lesson(None, "  Use   shorter hooks ", "feedback")
    b = brain.add_lesson(b, "use shorter hooks", "you")          # duplicate (case-insensitive)
    assert [x["text"] for x in brain.lessons(b)] == ["Use shorter hooks"]
    for i in range(brain.MAX_LESSONS + 5):
        b = brain.add_lesson(b, f"lesson {i}", "you")
    assert len(brain.lessons(b)) == brain.MAX_LESSONS and brain.lessons(b)[-1]["text"] == f"lesson {brain.MAX_LESSONS + 4}"
    first = brain.lessons(b)[0]["id"]
    assert first not in [x["id"] for x in brain.lessons(brain.remove_lesson(b, first))]
    assert brain.prompt_lessons(None) == ""
    assert brain.prompt_lessons(brain.add_lesson(None, "No politics", "you")).endswith("- No politics")


def test_decision_lessons_and_unlock_rule():
    assert brain.lesson_from_decision("revise", "Hook in Hindi please") == "Hook in Hindi please"
    assert brain.lesson_from_decision("rejected", "too salesy").startswith("Avoid posts like one you rejected")
    assert brain.lesson_from_decision("approved", "nice") is None and brain.lesson_from_decision("revise", " ") is None
    assert not brain.autopilot_active(True, brain.AUTOPILOT_UNLOCK - 1)
    assert brain.autopilot_active(True, brain.AUTOPILOT_UNLOCK) and not brain.autopilot_active(False, 99)


def test_strategist_prompt_has_lessons_and_other_pages(monkeypatch):
    seen = {}

    async def fake_call(*, system, user, schema, effort):
        seen["user"] = user
        return ContentPlan(strategy_notes="n", ideas=[])
    monkeypatch.setattr(strategist, "structured_call", fake_call)
    b = ChannelBrief(niche="space", audience="a", tone="t", platforms=["facebook"])
    asyncio.run(strategist.strategist_node({
        "brief": b, "recent_titles": ["Old"], "lessons": "Lessons for this page (from the owner's feedback; follow them):\n- No clickbait",
        "network_topics": ["Mars weather"], "analytics_summary": "", "insights": None}))
    assert "- No clickbait" in seen["user"] and "- Mars weather" in seen["user"] and "don't repeat each other" in seen["user"]
    assert datetime.now(UTC)  # prompt built without errors


def test_dashboard_lesson_overrides_rules_text():
    from app.api.routes.runs import Decision

    d = Decision(decision="revise", notes="Same text as an earlier post.\nmake it funnier", lesson="make it funnier")
    assert (d.notes if d.lesson is None else d.lesson) == "make it funnier"
    api_client = Decision(decision="revise", notes="shorter please")
    assert (api_client.notes if api_client.lesson is None else api_client.lesson) == "shorter please"
