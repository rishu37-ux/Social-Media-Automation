"""Fonts for text drawn on images and captions.

Noto Sans Devanagari covers Hindi (and Latin), Noto Sans covers Latin. Correct
Devanagari shaping (matras, conjuncts) needs Pillow built with raqm, which the
official wheels include. The Docker image installs fonts-noto-core.
"""
import os

from PIL import ImageFont

FONT_DIR = os.getenv("FONT_DIR", "/usr/share/fonts/truetype/noto")
LATIN_BOLD = "NotoSans-Bold.ttf"
DEVANAGARI_BOLD = "NotoSansDevanagari-Bold.ttf"


def has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def font_family(text: str) -> str:
    """Font family name for libass (burned-in video captions)."""
    return "Noto Sans Devanagari" if has_devanagari(text) else "Noto Sans"


def bold_font(text: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = DEVANAGARI_BOLD if has_devanagari(text) else LATIN_BOLD
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size,
                                  layout_engine=ImageFont.Layout.RAQM if has_devanagari(text) else None)
    except OSError:
        return ImageFont.load_default(size=size)
