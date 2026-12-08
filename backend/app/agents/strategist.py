from app.agents import playbook
from app.agents.prompts import STRATEGIST_SYSTEM
from app.agents.schemas import CAROUSEL_PLATFORMS, FACEBOOK_ONLY_FORMATS, ContentPlan, Platform, PostFormat
from app.agents.state import StrategyState
from app.core.llm import structured_call


async def strategist_node(state: StrategyState) -> dict:
    brief = state["brief"]
    user = (
        f"Plan {brief.videos_per_run} posts for the next 7 days, using only these formats: "
        f"{[f.value for f in brief.formats]}.\n\n"
        f"Performance of recent posts:\n{state.get('analytics_summary') or 'No data yet - explore 3 different formats.'}\n\n"
        f"Platform playbook (research on when audiences are online and what they watch):\n"
        f"{playbook.prompt_text(brief.platforms, brief.timezone, state.get('insights'))}\n\n"
        + (f"{state['lessons']}\n\n" if state.get("lessons") else "")
        + ("Your workspace's other pages are posting these this week; pick different topics so pages don't "
           "repeat each other:\n" + "\n".join(f"- {t}" for t in state["network_topics"]) + "\n\n"
           if state.get("network_topics") else "")
        + "Recent titles (do not repeat):\n" + "\n".join(f"- {t}" for t in state.get("recent_titles", []))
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
        elif idea.format == PostFormat.CAROUSEL:
            idea.target_platforms = ([p for p in idea.target_platforms if p in CAROUSEL_PLATFORMS and p in brief.platforms]
                                     or [p for p in brief.platforms if p in CAROUSEL_PLATFORMS] or [Platform.FACEBOOK])
        else:
            idea.target_platforms = [p for p in idea.target_platforms if p in brief.platforms] or brief.platforms
    # Timing is done in code: each post goes to the best free peak hour for its platform
    playbook.schedule_ideas(plan.ideas, brief.timezone, insights=state.get("insights"))
    return {"plan": plan}
