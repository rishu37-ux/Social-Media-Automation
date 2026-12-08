"""Photo and story images: a stock photo, cropped to size, with the hook drawn on it."""
import logging
import tempfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from app.agents.schemas import PostFormat, RenderedAsset, StaticPost
from app.core.integrations import setting
from app.pipeline.composer import wrap_text
from app.pipeline.fonts import bold_font
from app.pipeline.storage import upload_file

log = logging.getLogger(__name__)

# Facebook feed photos display best at 4:5; stories are full-screen 9:16.
SIZES = {PostFormat.PHOTO: (1080, 1350), PostFormat.STORY: (1080, 1920)}


def _save(url: str, out_path: str) -> None:
    with httpx.stream("GET", url, timeout=60, follow_redirects=True) as resp:
        resp.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in resp.iter_bytes():
                f.write(chunk)


def _pexels_photo(keywords: list[str], orientation: str, out_path: str) -> tuple[str, str]:
    r = httpx.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": setting("pexels_api_key") or ""},
        params={"query": " ".join(keywords), "orientation": orientation, "per_page": 10},
        timeout=30,
    )
    r.raise_for_status()
    photos = r.json().get("photos", [])
    if not photos:
        raise LookupError(f"No Pexels photo for {keywords}")
    photo = photos[0]
    _save(photo["src"]["large2x"], out_path)
    return out_path, f"Photo by {photo['photographer']} on Pexels"


def _pixabay_photo(keywords: list[str], orientation: str, out_path: str) -> tuple[str, str]:
    r = httpx.get("https://pixabay.com/api/", params={
        "key": setting("pixabay_api_key") or "", "q": " ".join(keywords)[:100], "image_type": "photo",
        "orientation": "vertical" if orientation == "portrait" else "horizontal", "safesearch": "true",
        "per_page": 10}, timeout=30)
    r.raise_for_status()
    hits = r.json().get("hits", [])
    if not hits:
        raise LookupError(f"No Pixabay photo for {keywords}")
    _save(hits[0]["largeImageURL"], out_path)
    return out_path, f"Photo by {hits[0].get('user', 'a Pixabay creator')} on Pixabay"


def find_stock_photo(keywords: list[str], orientation: str, out_path: str) -> tuple[str, str]:
    """A free stock photo from Pexels, else Pixabay (whichever keys are saved). Returns (local_path, attribution)."""
    sources = [f for key, f in (("pexels_api_key", _pexels_photo), ("pixabay_api_key", _pixabay_photo)) if setting(key)]
    errors = []
    for find in sources or [_pexels_photo]:
        try:
            return find(keywords, orientation, out_path)
        except Exception as exc:
            errors.append(str(exc))
    raise LookupError("; ".join(errors))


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


# ---------- Carousels (Instagram and Facebook) ----------

SLIDE_SIZE = (1080, 1350)  # 4:5, the tallest feed size on both platforms


def _gradient(size: tuple[int, int], out: str) -> str:
    """Plain background when no stock photo fits: a deep diagonal gradient."""
    W, H = size
    top, bottom = (42, 10, 16), (110, 20, 36)
    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    img.save(out, "JPEG", quality=90)
    return out


def compose_slide(src: str, headline: str, body: str, index: int, total: int, out: str,
                  size: tuple[int, int] = SLIDE_SIZE) -> str:
    """Cover-crop the background, darken it, and draw the headline, body and "2/6" counter."""
    W, H = size
    img = Image.open(src).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((left, top, left + W, top + H))
    img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), 0.55 if index else 0.45)
    draw = ImageDraw.Draw(img)
    margin = int(W * 0.08)
    width = W - 2 * margin

    def fit(text: str, start: int, stop: int, max_h: float):
        for font_size in range(start, stop - 1, -4):
            font = bold_font(text, font_size)
            wrapped = wrap_text(text, max(8, int(width / (font_size * 0.55))))
            box = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=font_size // 4)
            if box[2] - box[0] <= width and box[3] - box[1] <= max_h:
                return font, wrapped, font_size, box[3] - box[1]
        return font, wrapped, stop, box[3] - box[1]

    head = headline.strip() or " "
    h_font, h_text, h_size, h_height = fit(head, 112 if index == 0 else 84, 44, H * (0.5 if index == 0 else 0.3))
    blocks = [(h_font, h_text, h_size, h_height)]
    if body.strip():
        blocks.append(fit(body.strip(), 52, 30, H * 0.4))
    gap = 36
    total_h = sum(b[3] for b in blocks) + gap * (len(blocks) - 1)
    y = (H - total_h) / 2
    for i, (font, text, size_, height) in enumerate(blocks):
        draw.multiline_text((margin, y), text, font=font, fill="white" if i == 0 else (235, 235, 235),
                            spacing=size_ // 4, stroke_width=max(2, size_ // 18) if i == 0 else 0, stroke_fill="black")
        y += height + gap
    counter = f"{index + 1}/{total}"
    draw.text((W - margin, H - margin // 2 - 24), counter, font=bold_font(counter, 30), fill=(230, 230, 230), anchor="rm")
    img.save(out, "JPEG", quality=90)
    return out


def render_carousel(content_item_id: str, post) -> RenderedAsset:
    """One 4:5 image per slide: a free stock photo (or a gradient) with the slide's text on it."""
    keys, credits = [], []
    with tempfile.TemporaryDirectory(prefix="carousel_") as tmp:
        for i, slide in enumerate(post.slides):
            src = str(Path(tmp) / f"src_{i}.jpg")
            try:
                src, credit = find_stock_photo(slide.image_keywords or post.slides[0].image_keywords, "portrait", src)
                credits.append(credit)
            except Exception as exc:  # no photo for these keywords: a plain background still reads well
                log.info("carousel slide %d: no stock photo (%s); using a gradient", i, exc)
                _gradient(SLIDE_SIZE, src)
            out = compose_slide(src, slide.headline, slide.body, i, len(post.slides), str(Path(tmp) / f"slide_{i}.jpg"))
            key = f"renders/{content_item_id}/slide-{i + 1}.jpg"
            upload_file(out, key, "image/jpeg")
            keys.append(key)
    log.info("rendered %d carousel slides for %s", len(keys), content_item_id)
    return RenderedAsset(media_type="carousel", media_s3_key=keys[0], thumbnail_s3_key=keys[0], media_s3_keys=keys,
                         attributions=sorted(set(credits)))

