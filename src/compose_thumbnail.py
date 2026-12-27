"""
compose_thumbnail.py
Composites Nano Banana Pro base artwork + Discord chat snippet + 3D Impact header.
"""
from __future__ import annotations

import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter


def _fit_impact_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, start_size: int) -> ImageFont.FreeTypeFont:
    font_path = "C:/Windows/Fonts/impact.ttf"
    size = start_size
    while size >= 28:
        try:
            font = ImageFont.truetype(font_path, size)
        except Exception:
            return ImageFont.load_default()
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
        size -= 4
    try:
        return ImageFont.truetype(font_path, 28)
    except Exception:
        return ImageFont.load_default()


def _render_fallback_base(width: int = 1280, height: int = 720) -> Image.Image:
    """Creates a clean dark-Discord gradient background when base.png is absent."""
    import numpy as np
    y = np.linspace(0.0, 1.0, height)[:, None]
    x = np.linspace(0.0, 1.0, width)[None, :]
    r = np.clip(30 + 28 * (1 - y) + 25 * x, 0, 255).astype(np.uint8)
    g = np.clip(31 + 20 * (1 - y) + 15 * (1 - x), 0, 255).astype(np.uint8)
    b = np.clip(40 + 48 * (1 - y) + 35 * x, 0, 255).astype(np.uint8)
    a = np.full((height, width), 255, dtype=np.uint8)
    arr = np.stack([r, g, b, a], axis=-1)
    return Image.fromarray(arr, mode='RGBA')


def make_thumbnail(
    base_image_path: str | Path | None,
    snippet_path: str | Path,
    output_path: str | Path,
    header_text: str,
) -> Path:
    if base_image_path and Path(base_image_path).exists():
        base = Image.open(base_image_path).convert('RGBA')
        if base.size != (1280, 720):
            base = base.resize((1280, 720), Image.Resampling.LANCZOS)
    else:
        base = _render_fallback_base(1280, 720)

    W, H = base.size

    # 1. Overlay chat snippet on left inside glowing cyan shadow card
    if Path(snippet_path).exists():
        snippet = Image.open(snippet_path).convert('RGBA')
        target_w = int(W * 0.46)
        aspect = snippet.height / max(1, snippet.width)
        target_h = int(target_w * aspect)
        if target_h > int(H * 0.65):
            target_h = int(H * 0.65)
            target_w = int(target_h / max(1e-4, aspect))
        snippet = snippet.resize((target_w, target_h), Image.Resampling.LANCZOS)

        pos_x = int(W * 0.03)
        pos_y = int(H * 0.62 - target_h / 2)

        shadow_box = Image.new('RGBA', (target_w + 24, target_h + 24), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_box)
        sdraw.rounded_rectangle(
            [4, 4, target_w + 20, target_h + 20],
            radius=16,
            fill=(0, 0, 0, 210),
            outline=(0, 240, 255, 200),
            width=3,
        )
        shadow_box = shadow_box.filter(ImageFilter.GaussianBlur(radius=2))

        base.paste(shadow_box, (pos_x - 12, pos_y - 12), shadow_box)
        base.paste(snippet, (pos_x, pos_y), snippet)

    # 2. Add Top 3D Bold Impact Header (auto-fitted to width)
    draw = ImageDraw.Draw(base)
    clean_header = re.sub(r'[^\x00-\x7F]+', '', header_text or '').strip()
    if not clean_header:
        clean_header = "EXPOSED!"

    font = _fit_impact_font(draw, clean_header, max_width=int(W * 0.90), start_size=int(H * 0.13))
    bbox = draw.textbbox((0, 0), clean_header, font=font)
    tw = bbox[2] - bbox[0]
    font_size = getattr(font, 'size', int(H * 0.12))
    tx = (W - tw) // 2
    ty = int(H * 0.04)

    stroke_w = max(2, int(font_size * 0.08))
    for ox in range(-stroke_w, stroke_w + 1):
        for oy in range(-stroke_w, stroke_w + 1):
            if ox != 0 or oy != 0:
                draw.text((tx + ox, ty + oy), clean_header, font=font, fill=(0, 0, 0, 255))

    for drop in range(1, max(2, int(font_size * 0.1))):
        draw.text((tx, ty + drop), clean_header, font=font, fill=(180, 140, 0, 255))

    draw.text((tx, ty), clean_header, font=font, fill=(255, 230, 0, 255))

    final_img = base.convert('RGB')
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(str(out), quality=95)
    print(f"[OK] Thumbnail saved -> {out} ({final_img.size})")
    return out


if __name__ == '__main__':
    import sys
    if len(sys.argv) >= 5:
        make_thumbnail(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        print("Usage: python -m src.compose_thumbnail <base_img> <snippet_img> <output_path> <header_text>")
