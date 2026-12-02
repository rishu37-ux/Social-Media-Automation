"""Photo and story images: a stock photo, cropped to size, with the hook drawn on it."""
import logging
import tempfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from app.agents.schemas import PostFormat, RenderedAsset, StaticPost
from app.core.config import get_settings
from app.pipeline.composer import wrap_text
from app.pipeline.fonts import bold_font
from app.pipeline.storage import upload_file

log = logging.getLogger(__name__)

# Facebook feed photos display best at 4:5; stories are full-screen 9:16.
SIZES = {PostFormat.PHOTO: (1080, 1350), PostFormat.STORY: (1080, 1920)}


def find_stock_photo(keywords: list[str], orientation: str, out_path: str) -> tuple[str, str]:
    """Pexels Photos API (free for commercial use). Returns (local_path, attribution)."""
    r = httpx.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": get_settings().pexels_api_key or ""},
        params={"query": " ".join(keywords), "orientation": orientation, "per_page": 10},
        timeout=30,
    )
    r.raise_for_status()
    photos = r.json().get("photos", [])
    if not photos:
        raise LookupError(f"No stock photo for {keywords}")
    photo = photos[0]
    with httpx.stream("GET", photo["src"]["large2x"], timeout=60, follow_redirects=True) as resp:
        resp.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in resp.iter_bytes():
                f.write(chunk)
    return out_path, f"Photo by {photo['photographer']} on Pexels"


def compose_image(src: str, overlay: str, size: tuple[int, int], out: str) -> str:
    """Cover-crop `src` to `size`, darken for legibility and draw `overlay` large and centered."""
    W, H = size
    img = Image.open(src).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((left, top, left + W, top + H))

    if overlay.strip():
        shade = Image.new("L", (1, H))
        for y in range(H):  # darker towards the vertical centre, where the text sits
            shade.putpixel((0, y), int(150 * (1 - abs(y - H / 2) / (H / 2)) ** 0.6))
        img.paste(Image.new("RGB", (W, H), (0, 0, 0)), mask=shade.resize((W, H)))

        draw = ImageDraw.Draw(img)
        text = overlay.strip()
        # Largest font size whose wrapped text fits 86% of the width and 45% of the height.
        for font_size in range(120, 39, -4):
            font = bold_font(text, font_size)
            wrapped = wrap_text(text, max(8, int(W * 0.86 / (font_size * 0.55))))
            box = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=font_size // 4, align="center")
            if box[2] - box[0] <= W * 0.86 and box[3] - box[1] <= H * 0.45:
                break
        draw.multiline_text((W // 2, H // 2), wrapped, font=font, fill="white", anchor="mm", align="center",
                            spacing=font_size // 4, stroke_width=max(3, font_size // 14), stroke_fill="black")
    img.save(out, "JPEG", quality=90)
    return out


def render_image(content_item_id: str, post: StaticPost, fmt: PostFormat) -> RenderedAsset:
    size = SIZES[fmt]
    with tempfile.TemporaryDirectory(prefix="image_") as tmp:
        src, credit = find_stock_photo(post.stock_keywords, "portrait", str(Path(tmp) / "src.jpg"))
        out = compose_image(src, post.overlay_text, size, str(Path(tmp) / "final.jpg"))
        key = f"renders/{content_item_id}/{fmt.value}.jpg"
        upload_file(out, key, "image/jpeg")
    log.info("rendered %s image for %s", fmt.value, content_item_id)
    return RenderedAsset(media_type="image", media_s3_key=key, thumbnail_s3_key=key, attributions=[credit])
