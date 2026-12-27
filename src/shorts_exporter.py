"""
shorts_exporter.py
------------------
Exports a crisp 1080x1920 (9:16 vertical) YouTube Short from a rendered project's
timeline.json + frames using # SHORT_CLIP: start-end metadata.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import AudioFileClip, CompositeAudioClip, ImageClip, VideoClip, concatenate_videoclips

from src.build_video import (
    BLINK_DURATION,
    DEFAULT_SFX,
    OUTPUT_FPS,
    _build_typing_sfx,
    _load_sfx,
    resolve_image_path,
    resolve_sfx_path,
)
from src.config import CONFIG
from src.parse_script import parse_script_metadata

SHORTS_W = 1080
SHORTS_H = 1920
DISCORD_BG = (54, 57, 63)
VC_BG = (30, 31, 34)


def parse_short_clip_range(short_clip_str: str | None, max_dur: float) -> tuple[float, float]:
    """Parses '# SHORT_CLIP: start-end' into (start_s, end_s), clamped to [0, max_dur]."""
    if short_clip_str:
        m = re.match(r'^\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*$', short_clip_str)
        if m:
            s = max(0.0, float(m.group(1)))
            e = min(max_dur, float(m.group(2)))
            if e > s:
                return s, e
    # Default: first 30s (or full video if shorter)
    return 0.0, min(max_dur, 30.0)


def _compose_vertical_frame(
    img_path: Path,
    entry: dict,
    *,
    hook_title: str | None = None,
    dot_phase_t: float | None = None,
) -> np.ndarray:
    """
    Renders a single 1080x1920 vertical frame with mobile-readable chat width
    over a seamless dark Discord canvas.
    """
    ftype = entry.get('frame_type', 'chat')
    src = Image.open(img_path).convert('RGB')

    # Animate typing dots on high-res source before vertical compositing
    if ftype == 'typing' and dot_phase_t is not None:
        bar_y = int(entry.get('typing_bar_y') or max(0, src.height - 58))
        d = ImageDraw.Draw(src)
        for idx_dot, dx_pos in enumerate((44, 66, 88)):
            wave = max(0.0, math.sin(dot_phase_t * 7.5 - idx_dot * 0.9))
            dy = (bar_y + 28) - int(round(wave * 7.0))
            val = int(145 + 110 * wave)
            d.ellipse([dx_pos - 7, dy - 7, dx_pos + 7, dy + 7], fill=(val, val, val))

    bg_color = VC_BG if ftype == 'vc_join' else ((0, 0, 0) if ftype == 'image' else DISCORD_BG)
    canvas = Image.new('RGB', (SHORTS_W, SHORTS_H), bg_color)

    # Slight punch scale for zoomed moments while keeping full mobile legibility
    is_zoomed = any(entry.get(k) for k in ('zoom', 'cut_zoom', 'big_transition', 'small_transition'))
    scale_boost = 1.12 if (is_zoomed and ftype == 'chat') else 1.0

    # Target width fills 100% of 1080px for chat (or 1080 * scale_boost cropped cleanly)
    target_w = int(round(SHORTS_W * scale_boost))
    scale = target_w / src.width
    new_w = target_w
    new_h = max(1, int(round(src.height * scale)))
    resized = src.resize((new_w, new_h), Image.LANCZOS)

    # Crop horizontally around latest_msg_bbox or left-aligned chat text if zoomed
    if new_w > SHORTS_W:
        bbox = entry.get('latest_msg_bbox')
        if bbox and len(bbox) == 4:
            cx = int(round((bbox[0] + min(bbox[2] / 2.0, 480.0)) * scale))
            x1 = max(0, min(new_w - SHORTS_W, cx - SHORTS_W // 2))
        else:
            x1 = 0
        resized = resized.crop((x1, 0, x1 + SHORTS_W, new_h))
        new_w = SHORTS_W

    # If taller than 1920, pin to bottom so latest messages stay visible
    if new_h > SHORTS_H:
        resized = resized.crop((0, new_h - SHORTS_H, SHORTS_W, new_h))
        y_pos = 0
    else:
        y_pos = (SHORTS_H - new_h) // 2

    canvas.paste(resized, (0, y_pos))

    # Optional subtle top hook banner when there is ample space above the chat card
    if hook_title and y_pos >= 220:
        draw = ImageDraw.Draw(canvas)
        try:
            hfont = ImageFont.truetype('assets/fonts/whitneymedium.otf', 48)
        except Exception:
            hfont = ImageFont.load_default()
        clean_hook = re.sub(r'[^\x00-\x7F]+', '', hook_title).strip()
        if clean_hook:
            bb = draw.textbbox((0, 0), clean_hook, font=hfont)
            tw = bb[2] - bb[0]
            tx = max(40, (SHORTS_W - tw) // 2)
            ty = max(120, y_pos // 2 - 20)
            draw.rounded_rectangle([tx - 24, ty - 14, tx + tw + 24, ty + 62], radius=16, fill=(43, 45, 49))
            draw.text((tx, ty), clean_hook, fill=(255, 230, 0), font=hfont)

    return np.array(canvas)


def export_short(
    timeline_path: str | Path,
    chat_dir: str | Path,
    output_path: str | Path,
    *,
    script_path: str | Path | None = None,
    video_name: str | None = None,
) -> Path:
    """
    Exports a 1080x1920 YouTube Short covering # SHORT_CLIP: start-end.
    """
    timeline_p = Path(timeline_path)
    chat_p = Path(chat_dir)
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    timeline = json.loads(timeline_p.read_text(encoding='utf-8'))
    if not timeline:
        raise ValueError("timeline.json is empty")

    # Build time map
    time_map = {}
    spans = []
    clock = 0.0
    for i, entry in enumerate(timeline):
        dur = float(entry.get('duration', 1.5))
        s_t = clock
        e_t = clock + dur
        time_map[i + 1] = (s_t, e_t)
        spans.append((i, entry, s_t, e_t))
        clock = e_t
        if entry.get('blink', False):
            clock += BLINK_DURATION

    meta = parse_script_metadata(script_path) if script_path else {}
    win_start, win_end = parse_short_clip_range(meta.get('short_clip'), clock)
    hook_title = meta.get('thumbnail_hook') or meta.get('title')

    selected = []
    for idx, entry, s_t, e_t in spans:
        ov_s = max(win_start, s_t)
        ov_e = min(win_end, e_t)
        if ov_e - ov_s >= 0.15:
            selected.append((idx, entry, ov_s, ov_e))

    if not selected:
        selected = [(i, e, s, en) for i, e, s, en in spans[:min(8, len(spans))]]
        win_start = selected[0][2]
        win_end = selected[-1][3]

    video_clips = []
    audio_clips = []
    default_sfx_path = resolve_sfx_path(DEFAULT_SFX, video_name)
    has_default_sfx = default_sfx_path.exists()

    local_ts = 0.0
    for idx, entry, ov_s, ov_e in selected:
        seg_dur = ov_e - ov_s
        fname = entry.get('filename', '')
        ftype = entry.get('frame_type', 'chat')
        img_path = resolve_image_path(entry.get('image_source', fname), video_name) if ftype == 'image' else (chat_p / fname)
        if not img_path.exists():
            continue

        if ftype == 'typing':
            def _mk_typing(t, _ip=img_path, _en=entry, _ht=hook_title):
                return _compose_vertical_frame(_ip, _en, hook_title=_ht, dot_phase_t=t)
            vclip = VideoClip(_mk_typing, duration=seg_dur)
        else:
            arr = _compose_vertical_frame(img_path, entry, hook_title=hook_title)
            vclip = ImageClip(arr, duration=seg_dur)

        video_clips.append(vclip)

        # Place SFX relative to Short local timeline if clip starts inside/near window
        if not entry.get('no_sfx'):
            if ftype == 'typing':
                sfx_file = entry.get('sfx')
                if sfx_file:
                    sp = resolve_sfx_path(sfx_file, video_name)
                    if sp.exists():
                        audio_clips.append(_load_sfx(sp, seg_dur, local_ts))
                else:
                    audio_clips.append(_build_typing_sfx(seg_dur, local_ts, video_name))
            else:
                if has_default_sfx:
                    audio_clips.append(_load_sfx(default_sfx_path, seg_dur, local_ts))
                sfx_file = entry.get('sfx')
                if sfx_file:
                    sp = resolve_sfx_path(sfx_file, video_name)
                    if sp.exists() and sp.resolve() != default_sfx_path.resolve():
                        audio_clips.append(_load_sfx(sp, seg_dur, local_ts))

        local_ts += seg_dur

    if not video_clips:
        raise RuntimeError("No clips available for Shorts export.")

    # Slice any overlapping [PLAY:] BGM spans into the Short window
    seen_spans = set()
    for entry in timeline:
        for span in (entry.get('play_spans') or []):
            key = (span['file'], span['from_ss'], span['to_ss'], span.get('start_offset'), span.get('end_offset'))
            if key in seen_spans:
                continue
            seen_spans.add(key)
            if span['from_ss'] not in time_map:
                continue
            to_ss = span['to_ss'] if span['to_ss'] in time_map else max(k for k in time_map if k <= span['to_ss'])
            s_ts, _ = time_map[span['from_ss']]
            _, e_ts = time_map[to_ss]
            ov_s = max(win_start, s_ts)
            ov_e = min(win_end, e_ts)
            if ov_e <= ov_s:
                continue
            s_path = resolve_sfx_path(span['file'], video_name)
            if s_path.exists():
                audio = AudioFileClip(str(s_path))
                base_off = float(span.get('start_offset') or 0.0) + (ov_s - s_ts)
                if base_off < audio.duration - 0.1:
                    audio = audio.subclipped(base_off, min(audio.duration, base_off + (ov_e - ov_s)))
                    audio = audio.with_volume_scaled(CONFIG.get('audio_ducking_volume', 0.6))
                    audio = audio.with_start(ov_s - win_start)
                    audio_clips.append(audio)

    final_short = concatenate_videoclips(video_clips, method='chain')
    if audio_clips:
        final_short = final_short.with_audio(CompositeAudioClip(audio_clips))

    final_short.write_videofile(
        str(out_p),
        fps=OUTPUT_FPS,
        codec='libx264',
        preset='ultrafast',
        audio_codec='aac',
        ffmpeg_params=['-pix_fmt', 'yuv420p'],
        logger=None,
    )
    print(f"[SHORTS] Exported 1080x1920 Short -> {out_p} ({local_ts:.2f}s)")
    return out_p


def main() -> None:
    parser = argparse.ArgumentParser(description="Export 1080x1920 YouTube Short from timeline")
    parser.add_argument("--timeline", required=True)
    parser.add_argument("--chat-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--script", default=None)
    parser.add_argument("--video", default=None)
    args = parser.parse_args()
    export_short(args.timeline, args.chat_dir, args.output, script_path=args.script, video_name=args.video)


if __name__ == '__main__':
    main()
