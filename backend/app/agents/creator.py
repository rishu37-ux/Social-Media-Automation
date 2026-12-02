from app.agents.prompts import CREATOR_SYSTEM
from app.agents.schemas import VideoScript
from app.agents.state import ItemState
from app.core.llm import structured_call

MAX_SECONDS = 60.0


async def creator_node(state: ItemState) -> dict:
    idea = state["idea"]
    user = f"Write the script for this idea:\n{idea.model_dump_json(indent=2)}"
    if state.get("review") == "revise":
        user += f"\n\nThe reviewer asked for changes to the previous draft:\n{state.get('review_notes', '')}"
        user += f"\n\nPrevious draft:\n{state['script'].model_dump_json(indent=2)}"

    script = await structured_call(
        system=CREATOR_SYSTEM.format(brief=state["brief"].model_dump_json(indent=2)),
        user=user,
        schema=VideoScript,
        effort="medium",
    )
    total = sum(s.est_seconds for s in script.scenes)
    if total > MAX_SECONDS:
        raise ValueError(f"Script too long ({total:.0f}s); retry")
    return {"script": script, "review": None, "revisions": state.get("revisions", 0) + (1 if state.get("review") == "revise" else 0)}
