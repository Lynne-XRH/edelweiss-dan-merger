"""Cover artwork processing (desaturation / dimming) via Pillow."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps


def process_cover_image(
    source_path: Path,
    desaturate: float = 0.0,
    brightness: float = 1.0,
    max_width: int = 1920,
    quality: int = 92,
) -> bytes:
    """Load cover artwork, apply desaturation & brightness adjustments, and return JPEG bytes.

    Args:
        source_path: Input image (.jpg / .png / .webp / etc.).
        desaturate: 0.0 keeps original saturation, 1.0 produces full grayscale.
        brightness: 1.0 keeps original brightness, <1.0 dims (e.g. 0.65 for dark Dan aesthetic).
        max_width: Resize gracefully if wider than 1920px to keep .osz lean.
        quality: JPEG encoding quality.
    """
    desaturate = max(0.0, min(1.0, float(desaturate)))
    brightness = max(0.1, min(2.0, float(brightness)))

    with Image.open(source_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            # Flatten transparency onto dark Dan background (#0d0d13)
            rgba = img.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (13, 13, 19, 255))
            img = Image.alpha_composite(bg, rgba).convert("RGB")
        else:
            img = img.convert("RGB")

        if max_width > 0 and img.width > max_width:
            ratio = max_width / float(img.width)
            new_h = max(1, int(round(img.height * ratio)))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

        if desaturate > 0.0:
            color_factor = 1.0 - desaturate
            img = ImageEnhance.Color(img).enhance(color_factor)

        if abs(brightness - 1.0) > 1e-4:
            img = ImageEnhance.Brightness(img).enhance(brightness)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
