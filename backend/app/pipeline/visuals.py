"""B-roll for each scene: generative text-to-video, falling back to stock footage."""
import time
from abc import ABC, abstractmethod

import httpx

from app.core.config import get_settings


class VisualProvider(ABC):
    @abstractmethod
    def clip_for_scene(self, prompt: str, keywords: list[str], seconds: float, out_path: str,
                       orientation: str = "portrait") -> tuple[str, str | None]:
        """Returns (local_path, attribution_or_None). orientation: "portrait" or "landscape"."""


class PexelsStock(VisualProvider):
    """Pexels licence: free commercial use, attribution appreciated (we add it)."""

    URL = "https://api.pexels.com/videos/search"

    def clip_for_scene(self, prompt, keywords, seconds, out_path, orientation="portrait"):
        r = httpx.get(
            self.URL,
            headers={"Authorization": get_settings().pexels_api_key or ""},
            params={"query": " ".join(keywords), "orientation": orientation, "size": "medium", "per_page": 10},
            timeout=30,
        )
        r.raise_for_status()
        portrait = orientation == "portrait"
        for video in r.json().get("videos", []):
            if video["duration"] < seconds:
                continue
            files = [f for f in video["video_files"]
                     if max(f.get("height", 0), f.get("width", 0)) >= 1280
                     and (f.get("width", 0) < f.get("height", 0)) == portrait]
            if not files:
                continue
            best = min(files, key=lambda f: f["height"] * f["width"])  # smallest file that is >= 720p
            _download(best["link"], out_path)
            return out_path, f"Video by {video['user']['name']} on Pexels"
        raise LookupError(f"No portrait stock clip for {keywords}")


class AsyncTextToVideo(VisualProvider):
    """Adapter shape for generative vendors (Veo, Runway, Luma, Kling...).

    All of them follow submit -> poll -> download. Implement `submit` and
    `poll` against the vendor's official SDK/REST docs; keep prompts free of
    real people, brands and copyrighted characters.
    """

    poll_every_s = 5
    timeout_s = 600

    @abstractmethod
    def submit(self, prompt: str, seconds: float, aspect_ratio: str = "9:16") -> str: ...

    @abstractmethod
    def poll(self, job_id: str) -> str | None:
        """Return the result URL when done, None while running; raise on failure."""

    def clip_for_scene(self, prompt, keywords, seconds, out_path, orientation="portrait"):
        job = self.submit(prompt, seconds, "9:16" if orientation == "portrait" else "16:9")
        deadline = time.monotonic() + self.timeout_s
        while time.monotonic() < deadline:
            if url := self.poll(job):
                _download(url, out_path)
                return out_path, None
            time.sleep(self.poll_every_s)
        raise TimeoutError(f"text-to-video job {job} timed out")


class FallbackChain(VisualProvider):
    def __init__(self, *providers: VisualProvider):
        self.providers = providers

    def clip_for_scene(self, prompt, keywords, seconds, out_path, orientation="portrait"):
        errors = []
        for p in self.providers:
            try:
                return p.clip_for_scene(prompt, keywords, seconds, out_path, orientation)
            except Exception as exc:
                errors.append(f"{type(p).__name__}: {exc}")
        raise RuntimeError("; ".join(errors))


def _download(url: str, path: str) -> None:
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)


def get_visual_provider() -> VisualProvider:
    # Prepend your generative adapter here once implemented, e.g.
    # FallbackChain(VeoProvider(), PexelsStock())
    return FallbackChain(PexelsStock())
