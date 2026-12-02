from app.agents.prompts import STRATEGIST_SYSTEM
from app.agents.schemas import FACEBOOK_ONLY_FORMATS, ContentPlan, Platform, PostFormat
from app.agents.state import StrategyState
from app.core.llm import structured_call


async def strategist_node(state: StrategyState) -> dict:
    brief = state["brief"]
    user = (
        f"Plan {brief.videos_per_run} posts for the next 7 days, using only these formats: "
        f"{[f.value for f in brief.formats]}.\n\n"
        f"Performance of recent posts:\n{state.get('analytics_summary') or 'No data yet - explore 3 different formats.'}\n\n"
        f"Recent titles (do not repeat):\n" + "\n".join(f"- {t}" for t in state.get("recent_titles", []))
    )
    plan = await structured_call(
        system=STRATEGIST_SYSTEM.format(brief=brief.model_dump_json(indent=2)),
        user=user,
        schema=ContentPlan,
        effort="high",
    )
    # Enforce the brief's constraints in code, not only in the prompt.
    allowed = brief.formats or [PostFormat.REEL]
    for idea in plan.ideas:
        if idea.format not in allowed:
            idea.format = allowed[0]
        if idea.format in FACEBOOK_ONLY_FORMATS:
            idea.target_platforms = [Platform.FACEBOOK]
        else:
            idea.target_platforms = [p for p in idea.target_platforms if p in brief.platforms] or brief.platforms
    return {"plan": plan}
