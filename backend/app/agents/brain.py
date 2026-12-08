"""Page brain and earned autopilot.

* Each brief (one page or channel) keeps lessons learned from your feedback: when you ask for
  changes or reject a post with a note, that note becomes a lesson the Strategist and the
  Creator follow from then on. You can also add or remove lessons yourself.
* The central brain: the Strategist sees what the workspace's other pages are posting this
  week, so pages don't repeat each other.
* Earned autopilot: "Publish without review" only takes effect after AUTOPILOT_UNLOCK approvals
  in a row. Asking for changes, rejecting, or a rules-check block sends the page back to
  asking first, and the count starts again.
"""
import uuid
from datetime import UTC, datetime

AUTOPILOT_UNLOCK = 10
MAX_LESSONS = 25


def lessons(brain: dict | None) -> list[dict]:
    return list((brain or {}).get("lessons", []))


def add_lesson(brain: dict | None, text: str, source: str) -> dict:
    """Returns the updated brain; ignores empty or duplicate lessons and keeps the newest MAX_LESSONS."""
    text = " ".join(text.split())[:300]
    current = lessons(brain)
    if not text or any(item["text"].lower() == text.lower() for item in current):
        return {**(brain or {}), "lessons": current}
    current.append({"id": uuid.uuid4().hex[:12], "text": text, "source": source, "at": datetime.now(UTC).isoformat()})
    return {**(brain or {}), "lessons": current[-MAX_LESSONS:]}


def remove_lesson(brain: dict | None, lesson_id: str) -> dict:
    return {**(brain or {}), "lessons": [item for item in lessons(brain) if item["id"] != lesson_id]}


def lesson_from_decision(decision: str, notes: str) -> str | None:
    notes = (notes or "").strip()
    if not notes or decision == "approved":
        return None
    return notes if decision == "revise" else f"Avoid posts like one you rejected: {notes}"


def prompt_lessons(brain: dict | None) -> str:
    items = lessons(brain)
    if not items:
        return ""
    return ("Lessons for this page (from the owner's feedback; follow them):\n"
            + "\n".join(f"- {item['text']}" for item in items))


def autopilot_active(auto_publish: bool, streak: int) -> bool:
    return bool(auto_publish) and streak >= AUTOPILOT_UNLOCK
