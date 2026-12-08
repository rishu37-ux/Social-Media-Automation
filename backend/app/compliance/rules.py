"""Automatic pre-publish checks for Facebook's monetization rules and platform limits.

Two severities:
- "block": the post can't be approved or auto-published until it's fixed
  (engagement bait, banned topics, unlicensed music, a copy of an earlier post,
  over a platform's hard limit).
- "warn": shown to the reviewer, doesn't stop publishing (clickbait phrasing,
  health or money claims, hashtag stuffing).

Engagement bait follows Meta's five published types: react, comment, share, tag
and vote baiting. Asking a genuine open question is fine; asking people to like,
share, tag, or comment a specific word/number/emoji is not. Patterns cover
English and Hindi (Devanagari and common Hinglish).

These are heuristics. They catch the common phrasings, not every possible one,
and they never replace the reviewer.
"""
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Literal

from app.pipeline.music import has_licence

Severity = Literal["block", "warn"]

# Hindi imperative endings: करो / करें / करिए / कीजिए / करना, also "kar do", "karo"
_HI_DO = r"(?:कर(?:ो|ें|िए|ना|\s*दो|\s*दें|\s*दीजिए)|कीजिए|कीजिये|karo|karein|kare|kar\s*do|kijiye)"
_TOKEN = r"(?:yes|no|amen|done|1|2|ok|haan|हाँ|हां|हा|जी|❤️?|🙏|👍|🔥|😍)"

_MEDIA = r"(?:post|video|reel|photo|pic|page|story)"
_HI_MEDIA = r"(?:पोस्ट|वीडियो|वीडियो|रील|फोटो|फ़ोटो|पेज)"
# a comment token only counts as bait at the end of the ask: "comment YES!", "type 1 if you agree"
_TOKEN_END = r"(?=\s*(?:$|[.!,?:;)\]]|if\b|for\b|to\b|below\b|in\b|and\b|👇|🙏|❤|👍))"

ENGAGEMENT_BAIT: list[tuple[str, str]] = [
    # react baiting
    ("react", rf"\blike\s+(?:this\s+{_MEDIA}|our\s+page|if\b|and\s+(?:share|follow|comment|subscribe))"),
    ("react", r"\b(?:hit|smash|press|tap)\s+(?:the\s+|that\s+)?(?:like|❤️?|heart)\b"),
    ("react", r"\breact\s+(?:with|if)\b"),
    ("react", rf"(?:लाइक|लाईक|\blike)\s*{_HI_DO}"),
    # comment baiting: comment/type a specific word, number or emoji
    ("comment", rf"\b(?:comment|type)\s+[\"'“]?{_TOKEN}[\"'”]?{_TOKEN_END}"),
    ("comment", rf"(?:कमेंट|कॉमेंट|comment)\s*(?:में|me|mein|box\s*(?:में|me))\s*[\"'“]?{_TOKEN}"),
    ("comment", rf"(?:कमेंट|कॉमेंट)\s*(?:में|बॉक्स\s*में)\s*[\"'“]?{_TOKEN}[\"'”]?\s*(?:लिखें|लिखो|लिखिए|डालें|डालो|करें|करो)"),
    # share baiting: asking people to share the post itself
    ("share", rf"\bshare\s+(?:this\s+{_MEDIA}|it\s+with|if\b|with\s+(?:your|all|every)|to\s+(?:your|all))"),
    ("share", rf"(?:इसे|इस\s*{_HI_MEDIA}\s*को|{_HI_MEDIA}\s*को)\s*(?:ज़रूर|जरूर|ज्यादा\s*से\s*ज्यादा)?\s*(?:शेयर|share)"),
    ("share", r"(?:शेयर|share)\s*(?:ज़रूर|जरूर)"),
    ("share", r"(?:दोस्तों|परिवार|सबके?|सभी)\s*(?:के\s*साथ|को|से)\s*(?:शेयर|share)"),
    ("share", r"\bshare\s*(?:karo|karein|kar\s*do|kijiye|zaroor|jaroor)"),
    # tag baiting
    ("tag", r"\btag\s+(?:a\s+friend|your|someone|somebody|3|three|two|2|who|friends|a\s+person)"),
    ("tag", rf"(?:टैग|\btag)\s*{_HI_DO}"),
    # vote baiting: reactions as ballots
    ("vote", r"(?:❤️|😍|😂|😮|😢|😡|👍|\blike|\blove|\bhaha|\bwow|\bsad|\bangry)\s*(?:for|=|➡️|→)\s*\w+.{0,60}?(?:❤️|😍|😂|😮|😢|😡|👍|\blike|\blove|\bhaha|\bwow|\bsad|\bangry)\s*(?:for|=|➡️|→)"),
    ("vote", r"\bvote\s+(?:with|using)\s+(?:a\s+|your\s+)?reactions?"),
]

CLICKBAIT = [
    r"you\s+won'?t\s+believe", r"doctors\s+hate", r"\bshocking\b", r"what\s+happens\s+next",
    r"शॉकिंग", r"यकीन\s+नहीं\s+होगा", r"होश\s+उड़", r"चौंक\s+जाएंगे",
]
CLAIMS = [
    r"\bcures?\b", r"\b100\s*%\s*(?:guaranteed|effective|safe)", r"guaranteed\s+(?:returns|profit|income)",
    r"\bget\s+rich\b", r"\bdouble\s+your\s+money\b",
    r"इलाज", r"गारंटी", r"पक्का\s+मुनाफ", r"पैसा\s+डबल", r"रामबाण",
]

LIMITS = {  # platform: (field, max chars, severity)
    "youtube": [("title", 100, "block"), ("caption", 5000, "block")],
    "instagram": [("caption", 2200, "block")],
    "facebook": [("caption", 63_206, "block"), ("caption", 2_000, "warn")],
}
MAX_HASHTAGS = {"instagram": 30}  # hard limit; more than 5 anywhere is a warning


@dataclass
class Issue:
    code: str
    severity: Severity
    message: str
    excerpt: str = ""


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)

    @property
    def blocking(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "block"]

    @property
    def ok(self) -> bool:
        return not self.blocking

    def notes_for_writer(self) -> str:
        return "\n".join(f"- {i.message}" + (f' (found: "{i.excerpt}")' if i.excerpt else "") for i in self.blocking)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "issues": [asdict(i) for i in self.issues]}

    def extend(self, other: "Report") -> "Report":
        self.issues += other.issues
        return self


def _norm(text: str) -> str:
    """NFC, minus zero-width joiners and the nukta, so ज़्यादा and ज्यादा (both common) compare equal."""
    return (unicodedata.normalize("NFC", text or "")
            .replace("\u200d", "").replace("\u200c", "").replace("\u093c", ""))


def _find(patterns, text: str) -> list[tuple[str, str]]:
    """[(label, excerpt)] for every pattern that matches. Patterns get the same normalization as text."""
    hits = []
    for item in patterns:
        label, pattern = item if isinstance(item, tuple) else ("", item)
        m = re.search(_norm(pattern), text, flags=re.IGNORECASE)
        if m:
            hits.append((label, m.group(0).strip()))
    return hits


def check_text(text: str, banned_topics: list[str] = ()) -> Report:
    text = _norm(text)
    report = Report()
    seen = set()
    for kind, excerpt in _find(ENGAGEMENT_BAIT, text):
        if kind in seen:
            continue
        seen.add(kind)
        report.issues.append(Issue(
            f"engagement_bait_{kind}", "block",
            f"Engagement bait ({kind} baiting): Facebook reduces reach and blocks monetization for posts that "
            f"ask people to {dict(react='like or react', comment='comment a set word, number or emoji', share='share', tag='tag friends', vote='vote with reactions')[kind]}. "
            "Ask a genuine question instead.",
            excerpt))
    lowered = text.casefold()
    for topic in banned_topics:
        t = _norm(topic).casefold().strip()
        if t and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", lowered):
            report.issues.append(Issue("banned_topic", "block", f"Mentions a topic the brief bans: {topic}.", topic))
    for _, excerpt in _find(CLICKBAIT, text)[:1]:
        report.issues.append(Issue("clickbait", "warn",
                                   "Clickbait phrasing: Facebook demotes headlines that withhold or exaggerate.", excerpt))
    for _, excerpt in _find(CLAIMS, text)[:1]:
        report.issues.append(Issue("health_or_money_claim", "warn",
                                   "Health or money claim: make sure it's accurate and not framed as advice.", excerpt))
    return report


def _hashtags(text: str, tags: list[str] = ()) -> int:
    return len(set(re.findall(r"#\w+", _norm(text)))) + len([t for t in tags if t])


def check_post(script, banned_topics: list[str], previous_texts: list[str] = ()) -> Report:
    """Creator output (VideoScript or StaticPost) before it's rendered."""
    parts = [getattr(script, f, "") or "" for f in ("title", "description", "caption", "overlay_text")]
    parts += [s.voiceover + " " + s.on_screen_text for s in getattr(script, "scenes", [])]
    parts += [s.headline + "\n" + s.body for s in getattr(script, "slides", [])]
    text = "\n".join(parts)
    report = check_text(text, banned_topics)

    tags = list(getattr(script, "hashtags", []) or [])
    if _hashtags(text, tags) > 5:
        report.issues.append(Issue("hashtag_stuffing", "warn",
                                   "More than 5 hashtags looks spammy; 1-3 relevant ones work best on Facebook."))

    # Unoriginal content: the same post text as an earlier post from this workspace
    def key(s: str) -> str:
        return re.sub(r"[\W_]+", " ", _norm(s).casefold()).strip()
    mine = {key(getattr(script, "caption", "") or ""), key(getattr(script, "title", "") or "")} - {""}
    for prev in previous_texts:
        if key(prev) in mine and len(key(prev)) > 20:
            report.issues.append(Issue("duplicate", "block",
                                       "Same text as an earlier post. Facebook treats repeated content as unoriginal.",
                                       prev[:80]))
            break
    return report


def check_asset(asset, fmt: str) -> Report:
    """Rendered media: videos must use a music track with a real licence on record."""
    report = Report()
    # Only when a track was actually used; voice-only videos have nothing to license.
    if fmt in ("reel", "video") and getattr(asset, "music_source", None):
        if not has_licence(getattr(asset, "music_license", None)):
            report.issues.append(Issue(
                "music_licence", "block",
                "The background music has no licence on record. Remove the track on the Music page "
                "or add it again with its licence, then send the post back to re-render.",
                getattr(asset, "music_source", "") or ""))
    return report


def check_platform_post(platform: str, caption: str, title: str | None, tags: list[str],
                        banned_topics: list[str]) -> Report:
    """The Publisher's per-platform caption, right before upload."""
    report = check_text(f"{title or ''}\n{caption}", banned_topics)
    values = {"title": title or "", "caption": caption or ""}
    for field_name, limit, severity in LIMITS.get(platform, []):
        if len(values[field_name]) > limit:
            report.issues.append(Issue(f"{field_name}_too_long", severity,
                                       f"{platform} {field_name} is {len(values[field_name])} characters; limit {limit}."))
    n = _hashtags(caption, tags if platform == "youtube" else [])
    if n > MAX_HASHTAGS.get(platform, 10**6):
        report.issues.append(Issue("too_many_hashtags", "block", f"{platform} allows at most {MAX_HASHTAGS[platform]} hashtags."))
    return report
