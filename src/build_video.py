"""
build_video.py
--------------
Reads timeline.json and assembles the final video using MoviePy.
"""

from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import numpy as np

from moviepy import (
    AudioFileClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ColorClip,
    ImageClip,
    concatenate_videoclips,
)
from moviepy.audio.fx import AudioFadeOut

from src.config import CONFIG

# ─────────────────────────── Config ──────────────────────────────────────────
CHAT_DIR        = Path('data/output/frames')
ASSETS_DIR      = Path('assets/images')
SFX_DIR         = Path('assets/sfx')
EFFECTS_DIR     = Path('assets/effects')
OUTPUT_FPS      = 24
TARGET_W        = 1280
TARGET_H        = 720
BG_COLOR        = (49, 51, 56)
DEFAULT_SFX     = 'message.mp3'

ZOOM_SCALE            = CONFIG["zoom_scale"]
SMALL_TRANS_SCALE     = CONFIG["small_transition_scale"]
BIG_TRANS_SCALE       = CONFIG["big_transition_scale"]
CUT_ZOOM_SCALE        = 1.60
BLINK_DURATION        = 0.5
SLOW_ZOOM_SCALE       = 1.12     # final scale for Ken Burns slow zoom
FADE_DURATION         = 0.6      # seconds for fade-in / fade-out
ZOOM_EASE_DURATION    = 0.16     # cubic ease-out duration when zoom_mode == "ease"
AUDIO_DUCKING_VOL     = CONFIG["audio_ducking_volume"]

# ─────────────────────────── Helpers ─────────────────────────────────────────

def resolve_image_path(filename: str, video_name: str | None = None) -> Path:
    if video_name:
        p = Path('Videos') / video_name / 'Assets' / 'images' / filename
        if p.exists(): return p
    p = ASSETS_DIR / 'global' / filename
    if p.exists(): return p
    p_old = ASSETS_DIR / filename
    if p_old.exists(): return p_old
    return ASSETS_DIR / 'global' / filename  # fallback

def resolve_sfx_path(filename: str, video_name: str | None = None) -> Path:
    from src.sync_sfx import resolve_sfx_path as _sync_resolve_sfx
    return _sync_resolve_sfx(filename, video_name=video_name)

def _letterbox(clip, target_w: int, target_h: int):
    """
    Scale to fit WIDTH, pin to top if taller. Good for chat frames.
    Uses PIL to eagerly composite — avoids CompositeVideoClip mask-chain OOM
    when hundreds of clips are concatenated.
    """
    from PIL import Image as _PILImg
    import numpy as _np
    cw, ch = clip.size
    scale  = target_w / cw
    new_w  = int(cw * scale)
    new_h  = int(ch * scale)
    x_off  = (target_w - new_w) // 2
    y_off  = 0 if new_h >= target_h else (target_h - new_h) // 2

    def _make_frame(t):
        frame = clip.get_frame(t)
        img   = _PILImg.fromarray(frame).resize((new_w, new_h), _PILImg.LANCZOS)
        canvas = _PILImg.new('RGB', (target_w, target_h), (0, 0, 0))
        canvas.paste(img, (x_off, y_off))
        return _np.array(canvas)

    from moviepy import VideoClip
    return VideoClip(_make_frame, duration=clip.duration)


def _letterbox_fit(clip, target_w: int, target_h: int):
    """
    Scale to fit ENTIRELY inside target box (no cropping). Good for [IMAGE] tags.
    Uses PIL eager compositing — no mask chain, no OOM.
    """
    from PIL import Image as _PILImg
    import numpy as _np
    cw, ch = clip.size
    scale  = min(target_w / cw, target_h / ch)
    new_w  = int(cw * scale)
    new_h  = int(ch * scale)
    x_off  = (target_w - new_w) // 2
    y_off  = (target_h - new_h) // 2

    def _make_frame(t):
        frame = clip.get_frame(t)
        img   = _PILImg.fromarray(frame).resize((new_w, new_h), _PILImg.LANCZOS)
        canvas = _PILImg.new('RGB', (target_w, target_h), (0, 0, 0))
        canvas.paste(img, (x_off, y_off))
        return _np.array(canvas)

    from moviepy import VideoClip
    return VideoClip(_make_frame, duration=clip.duration)

_MP3_ENCODER_DELAY = 0.026  # seconds of leading silence LAME adds to MP3 files

def _snap_to_frame(t: float, fps: int = OUTPUT_FPS) -> float:
    """Snap a timestamp to the nearest video frame boundary.
    Prevents sub-frame drift accumulating across 250+ clips, which causes
    notification sounds to appear slightly late.
    """
    return round(t * fps) / fps

def _load_sfx(sfx_path: Path, max_duration: float, start_ts: float):
    audio = AudioFileClip(str(sfx_path))

    # Skip the MP3 encoder delay (leading silence) so the sound snaps in immediately
    seek = _MP3_ENCODER_DELAY if str(sfx_path).lower().endswith('.mp3') else 0.0
    if seek > 0 and audio.duration > seek + 0.05:
        audio = audio.subclipped(seek)

    # Let short SFX (notification dings, hit sounds) play at their natural duration.
    # Only cap if the SFX is longer than the clip (e.g. a long sting on a 2s frame).
    if audio.duration > max_duration:
        audio = audio.subclipped(0, max_duration)

    fade_len = max(0.05, min(0.3, audio.duration * 0.15))
    audio = audio.with_effects([AudioFadeOut(fade_len)])

    # Snap start to frame boundary to eliminate accumulated timing drift
    snapped_start = _snap_to_frame(start_ts)
    return audio.with_start(snapped_start)


def _build_typing_sfx(duration: float, start_ts: float, video_name: str | None = None):
    """Loads typing.mp3 if available, else synthesizes subtle keyboard clicks."""
    typing_path = resolve_sfx_path('typing.mp3', video_name)
    # Only use file if it specifically resolved to typing.mp3 (not default message.mp3 fallback)
    if typing_path.exists() and typing_path.stem.lower() == 'typing':
        return _load_sfx(typing_path, duration, start_ts)

    from moviepy.audio.AudioClip import AudioArrayClip
    sr = 44100
    n_samples = max(1, int(round(duration * sr)))
    buf = np.zeros((n_samples, 2), dtype=np.float32)
    rng = np.random.default_rng(101)
    t_cursor = 0.05
    click_len = int(0.012 * sr)
    env = np.exp(-np.linspace(0, 6.0, click_len)).astype(np.float32)
    while t_cursor < duration - 0.05:
        idx = int(t_cursor * sr)
        end_idx = min(n_samples, idx + click_len)
        ln = end_idx - idx
        if ln > 0:
            tone = np.sin(2 * np.pi * rng.uniform(700, 1300) * np.arange(ln) / sr).astype(np.float32)
            noise = rng.normal(0, 0.25, size=ln).astype(np.float32)
            sig = (tone * 0.5 + noise * 0.5) * env[:ln] * 0.14
            buf[idx:end_idx, 0] += sig
            buf[idx:end_idx, 1] += sig
        t_cursor += float(rng.uniform(0.11, 0.22))
    clip = AudioArrayClip(buf, fps=sr)
    return clip.with_start(_snap_to_frame(start_ts))

def _center_crop(clip, target_w: int, target_h: int):
    w, h = clip.size
    x1 = max(0, (w - target_w) // 2)
    y1 = max(0, (h - target_h) // 2)
    return clip.cropped(x1=x1, y1=y1, x2=x1 + target_w, y2=y1 + target_h)

def _apply_zoom(clip, scale: float = None) -> object:
    if scale is None: scale = ZOOM_SCALE
    w, h = clip.size
    scaled = clip.resized(scale)
    sw, sh = scaled.size
    
    # Anchor zoom on Avatar & Chat bubble (left-biased focus)
    focus_x = int(w * 0.35)
    focus_y = int(h * 0.45)
    cx = int(focus_x * scale)
    cy = int(focus_y * scale)
    
    x1 = max(0, min(sw - w, cx - w // 2))
    y1 = max(0, min(sh - h, cy - h // 2))
    return scaled.cropped(x1=x1, y1=y1, x2=x1 + w, y2=y1 + h).with_duration(clip.duration)

def _apply_small_transition(clip) -> object:
    w, h = clip.size
    scaled = clip.resized(SMALL_TRANS_SCALE)
    sw, sh = scaled.size
    return scaled.cropped(x1=0, y1=0, x2=min(sw, w), y2=min(sh, h)).with_duration(clip.duration)

def _apply_big_transition(clip) -> object:
    return _apply_zoom(clip, scale=BIG_TRANS_SCALE)

def _motion_blur_transition(frame_unzoomed, frame_zoomed, duration=0.1):
    def make_frame(t):
        alpha = min(1.0, t / duration)
        return np.clip(frame_unzoomed * (1 - alpha) + frame_zoomed * alpha, 0, 255).astype(np.uint8)
    from moviepy import VideoClip
    return VideoClip(make_frame, duration=duration)

def _apply_cut_zoom(clip, word: str, word_coords: dict, canvas_width: int = 1777) -> object:
    key = word.lower().strip('.,!?;:\'"')
    if not word_coords or key not in word_coords:
        return _apply_zoom(clip, scale=CUT_ZOOM_SCALE)
    wx, wy, ww, wh = word_coords[key]
    w, h = clip.size
    lb_scale = TARGET_W / canvas_width
    wx_lb, wy_lb = int(wx * lb_scale), int(wy * lb_scale)
    ww_lb, wh_lb = int(ww * lb_scale), int(wh * lb_scale)
    scaled = clip.resized(CUT_ZOOM_SCALE)
    sw, sh = scaled.size
    cx_word = int(wx_lb * CUT_ZOOM_SCALE) + int(ww_lb * CUT_ZOOM_SCALE) // 2
    cy_word = int(wy_lb * CUT_ZOOM_SCALE) + int(wh_lb * CUT_ZOOM_SCALE) // 2
    cx_word = max(w // 2, min(sw - w // 2, cx_word))
    cy_word = max(h // 2, min(sh - h // 2, cy_word))
    return scaled.cropped(x1=cx_word - w // 2, y1=cy_word - h // 2, x2=cx_word + w // 2, y2=cy_word + h // 2).with_duration(clip.duration)

def _apply_shake(clip, intensity: int = 8) -> object:
    w, h = clip.size
    duration = clip.duration
    scaled = clip.resized(1.05)
    def make_frame(t):
        frame = scaled.get_frame(t)
        h_sc, w_sc = frame.shape[:2]
        np.random.seed(int(t * 1000) ^ int(duration * 100))
        shift_x = np.random.randint(-intensity, intensity + 1)
        shift_y = np.random.randint(-intensity, intensity + 1)
        x_start = max(0, min((w_sc // 2) + shift_x - w // 2, w_sc - w))
        y_start = max(0, min((h_sc // 2) + shift_y - h // 2, h_sc - h))
        return frame[y_start:y_start + h, x_start:x_start + w]
    from moviepy import VideoClip
    return VideoClip(make_frame, duration=duration)

def _blink_clip(duration: float = BLINK_DURATION) -> object:
    return ColorClip((TARGET_W, TARGET_H), color=(0, 0, 0), duration=duration)


# ──────────────────── High-res zoom & unified clip renderer ───────────────────

def _prepare_highres_canvas(img_path: Path, ftype: str = 'chat'):
    """
    Loads the raw PNG/image at full resolution and pads onto a 16:9 high-res
    canvas (e.g. 1777x1000) without downscaling text before zoom crops.
    Returns (hi_img_rgb, y_offset, src_w, src_h).
    """
    from PIL import Image as _PILImg
    src = _PILImg.open(img_path).convert('RGB')
    src_w, src_h = src.size

    if ftype == 'image':
        hi_w = CONFIG.get('canvas_width', 1777)
        hi_h = round(hi_w * TARGET_H / TARGET_W)
        scale = min(hi_w / src_w, hi_h / src_h)
        new_w = max(1, int(round(src_w * scale)))
        new_h = max(1, int(round(src_h * scale)))
        resized = src.resize((new_w, new_h), _PILImg.LANCZOS)
        canvas = _PILImg.new('RGB', (hi_w, hi_h), (0, 0, 0))
        x_off = (hi_w - new_w) // 2
        y_off = (hi_h - new_h) // 2
        canvas.paste(resized, (x_off, y_off))
        return canvas, y_off, hi_w, new_h

    hi_w = src_w
    base_h = round(hi_w * TARGET_H / TARGET_W)
    if src_h <= base_h:
        canvas = _PILImg.new('RGB', (hi_w, base_h), (0, 0, 0))
        y_off = (base_h - src_h) // 2
        canvas.paste(src, (0, y_off))
        return canvas, y_off, src_w, src_h

    return src, 0, src_w, src_h


def _resolve_zoom_target(
    entry: dict,
    hi_w: int,
    hi_h: int,
    y_off: int,
    src_h: int,
) -> tuple[float, float, float, float, float, str]:
    """
    Returns (target_scale, cx0, cy0, target_cx, target_cy, zoom_kind).
    All coordinates live in high-res hi_img space so crops never go out of bounds.
    """
    ref_h = min(hi_h, round(hi_w * TARGET_H / TARGET_W))
    cx0 = hi_w / 2.0
    # On tall chat chains, default unzoomed viewport rests at the bottom (latest messages)
    cy0 = (hi_h - ref_h / 2.0) if hi_h > ref_h else (hi_h / 2.0)

    # Default anchor: latest_msg_bbox if present, else center of source content
    bbox = entry.get('latest_msg_bbox')
    if bbox and len(bbox) == 4:
        bx, by, bw, bh = bbox
        anchor_cx = float(bx) + min(float(bw) / 2.0, 520.0)
        anchor_cy = float(y_off) + float(by) + float(bh) / 2.0
    else:
        anchor_cx = hi_w * 0.35
        anchor_cy = float(y_off) + float(src_h) * 0.55

    if entry.get('cut_zoom'):
        key = str(entry['cut_zoom']).lower().strip('.,!?;:\'"')
        wc = entry.get('word_coords') or {}
        if key in wc:
            wx, wy, ww, wh = wc[key]
            return CUT_ZOOM_SCALE, cx0, cy0, float(wx) + float(ww) / 2.0, float(y_off) + float(wy) + float(wh) / 2.0, 'punch'
        return CUT_ZOOM_SCALE, cx0, cy0, anchor_cx, anchor_cy, 'punch'
    if entry.get('big_transition'):
        return BIG_TRANS_SCALE, cx0, cy0, anchor_cx, anchor_cy, 'punch'
    if entry.get('small_transition'):
        return SMALL_TRANS_SCALE, cx0, cy0, anchor_cx, anchor_cy, 'punch'
    if entry.get('zoom'):
        return ZOOM_SCALE, cx0, cy0, anchor_cx, anchor_cy, 'punch'
    if entry.get('slow_zoom'):
        return SLOW_ZOOM_SCALE, cx0, cy0, anchor_cx, anchor_cy, 'slow'

    return 1.0, cx0, cy0, cx0, cy0, 'none'


def _crop_highres_frame(
    hi_img,
    scale: float,
    cx: float,
    cy: float,
    shake_dx: int = 0,
    shake_dy: int = 0,
    target_w: int = TARGET_W,
    target_h: int = TARGET_H,
) -> np.ndarray:
    """
    Crops directly from the high-res PIL image and resizes ONCE to target_w x target_h.
    Strictly clamped to image bounds so black edges / out-of-bounds never occur.
    """
    from PIL import Image as _PILImg
    hi_w, hi_h = hi_img.size
    ref_h = min(hi_h, round(hi_w * target_h / target_w))
    s = max(1.0, float(scale))
    crop_w = max(64, min(hi_w, int(round(hi_w / s))))
    crop_h = max(36, min(hi_h, int(round(ref_h / s))))

    x1 = max(0, min(hi_w - crop_w, int(round(cx - crop_w / 2.0)) + shake_dx))
    y1 = max(0, min(hi_h - crop_h, int(round(cy - crop_h / 2.0)) + shake_dy))

    cropped = hi_img.crop((x1, y1, x1 + crop_w, y1 + crop_h))
    if cropped.size != (target_w, target_h):
        cropped = cropped.resize((target_w, target_h), _PILImg.LANCZOS)
    return np.array(cropped)


def render_clip_from_entry(
    entry: dict,
    img_path: Path,
    duration: float,
    video_name: str | None = None,
):
    """
    Unified high-res video clip builder shared by build_video.py and build_video_parallel.py.
    Eliminates ghosting cross-fades, anchors dynamically to latest_msg_bbox,
    and performs zoom crops on the 1777px source image before downscaling to 1280x720.
    """
    from moviepy import VideoClip
    ftype = entry.get('frame_type', 'chat')
    hi_img, y_off, _, src_h = _prepare_highres_canvas(img_path, ftype=ftype)
    hi_w, hi_h = hi_img.size
    target_scale, cx0, cy0, t_cx, t_cy, zoom_kind = _resolve_zoom_target(entry, hi_w, hi_h, y_off, src_h)
    has_shake = bool(entry.get('shake'))
    zoom_mode = CONFIG.get('zoom_mode', 'punch')

    if ftype == 'typing':
        from PIL import ImageDraw as _PILDraw
        bar_y = int(entry.get('typing_bar_y') or max(0, src_h - 58))
        dot_y_base = y_off + bar_y + 28

        def _make_typing_frame(t, _hi=hi_img, _dy=dot_y_base, _cx=cx0, _cy=cy0):
            frame_pil = _hi.copy()
            d = _PILDraw.Draw(frame_pil)
            for idx_dot, dx_pos in enumerate((44, 66, 88)):
                wave = max(0.0, math.sin(t * 7.5 - idx_dot * 0.9))
                dy = _dy - int(round(wave * 7.0))
                val = int(145 + 110 * wave)
                r = 7
                d.ellipse([dx_pos - r, dy - r, dx_pos + r, dy + r], fill=(val, val, val))
            return _crop_highres_frame(frame_pil, 1.0, _cx, _cy)

        frame_clip = VideoClip(_make_typing_frame, duration=duration)
    elif zoom_kind == 'none' and not has_shake:
        arr = _crop_highres_frame(hi_img, 1.0, cx0, cy0)
        frame_clip = ImageClip(arr, duration=duration)
    elif zoom_kind == 'punch' and zoom_mode != 'ease' and not has_shake:
        # Instant Hard Punch-In on frame 0 — zero settle delay, zero ghosting
        arr = _crop_highres_frame(hi_img, target_scale, t_cx, t_cy)
        frame_clip = ImageClip(arr, duration=duration)
    else:
        base_scale = max(target_scale, 1.05 if has_shake else 1.0)
        ease_dur = ZOOM_EASE_DURATION

        def _make_frame(t, _hi=hi_img, _zk=zoom_kind, _zm=zoom_mode, _ts=target_scale,
                        _bs=base_scale, _cx0=cx0, _cy0=cy0, _tcx=t_cx, _tcy=t_cy,
                        _dur=duration, _ed=ease_dur, _shk=has_shake):
            if _zk == 'slow':
                p = min(1.0, t / max(_dur, 0.01))
                eased = 1.0 - (1.0 - p) ** 2
                s = 1.0 + (_ts - 1.0) * eased
                cx = _cx0 + (_tcx - _cx0) * eased
                cy = _cy0 + (_tcy - _cy0) * eased
            elif _zk == 'punch' and _zm == 'ease':
                p = min(1.0, t / max(_ed, 0.01))
                eased = 1.0 - (1.0 - p) ** 3
                s = 1.0 + (_ts - 1.0) * eased
                cx = _cx0 + (_tcx - _cx0) * eased
                cy = _cy0 + (_tcy - _cy0) * eased
            elif _zk == 'punch':
                s = _ts
                cx, cy = _tcx, _tcy
            else:
                s = _bs
                cx, cy = _cx0, _cy0

            dx, dy = 0, 0
            if _shk:
                rng_seed = (int(t * 1000) ^ int(_dur * 100)) & 0xFFFFFFFF
                rng = np.random.default_rng(rng_seed)
                dx = int(rng.integers(-11, 12))
                dy = int(rng.integers(-11, 12))
            return _crop_highres_frame(_hi, s, cx, cy, shake_dx=dx, shake_dy=dy)

        frame_clip = VideoClip(_make_frame, duration=duration)

    effect_name = entry.get('effect')
    if effect_name:
        effect_start = float(entry.get('effect_start') or 0.0)
        effect_duration = entry.get('effect_duration')
        frame_clip = _apply_effect(frame_clip, effect_name, effect_start, effect_duration, video_name)

    if entry.get('fade_in'):
        _base = frame_clip
        _fd = min(FADE_DURATION, duration * 0.4)
        def _fi_frame(t, _b=_base, _d=_fd):
            f = _b.get_frame(t)
            if t < _d:
                alpha = t / max(_d, 1e-6)
                return (f.astype(np.float32) * alpha).astype(np.uint8)
            return f
        frame_clip = VideoClip(_fi_frame, duration=duration)

    if entry.get('fade_out'):
        _base2 = frame_clip
        _fd2 = min(FADE_DURATION, duration * 0.4)
        def _fo_frame(t, _b=_base2, _d=_fd2, _dur=duration):
            f = _b.get_frame(t)
            remaining = _dur - t
            if remaining < _d:
                alpha = max(0.0, remaining / max(_d, 1e-6))
                return (f.astype(np.float32) * alpha).astype(np.uint8)
            return f
        frame_clip = VideoClip(_fo_frame, duration=duration)

    return frame_clip

# ─────────────────────────── Effects engine ───────────────────────────────────

def _effect_flash(base_clip, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        half = effect_dur / 2.0
        alpha = max(0.0, min(1.0, (local / half) if local <= half else (2.0 - local / half))) * 0.90
        flash = np.ones_like(base, dtype=np.float32) * 255
        return np.clip(base.astype(np.float32) * (1 - alpha) + flash * alpha, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_glitch(base_clip, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    rng = np.random.default_rng(42)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        out = base.copy().astype(np.int16)
        local = t - effect_start
        strobe = (local * 12) % 1.0
        intense = 0.4 + 0.6 * strobe
        shift = int(intense * 18)
        if shift > 0:
            out[:, shift:, 0] = base[:, :-shift, 0]
            out[:, :-shift, 2] = base[:, shift:, 2]
        for _ in range(max(1, int(intense * 6))):
            y = rng.integers(0, h)
            offset = rng.integers(-40, 41)
            out[y] = np.roll(out[y], offset, axis=0)
        return np.clip(out, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_fire(base_clip, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    rng = np.random.default_rng(7)
    noise = rng.random((h, w)).astype(np.float32)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        shift = int(local * 80) % h
        animated = np.roll(noise, -shift, axis=0)
        y_coords = np.linspace(1.0, 0.0, h).reshape(h, 1)
        intensity = (y_coords * animated).astype(np.float32)
        fire_r = np.clip(intensity * 2.5 * 255, 0, 255).astype(np.uint8)
        fire_g = np.clip((intensity - 0.3) * 1.5 * 255, 0, 255).astype(np.uint8)
        fire_b = np.zeros((h, w), dtype=np.uint8)
        alpha = np.clip(intensity * 1.8, 0, 0.75).astype(np.float32)
        out = base.copy().astype(np.float32)
        out[..., 0] = out[..., 0] * (1 - alpha) + fire_r * alpha
        out[..., 1] = out[..., 1] * (1 - alpha) + fire_g * alpha
        out[..., 2] = out[..., 2] * (1 - alpha) + fire_b * alpha
        return np.clip(out, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_vignette(base_clip, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    xs, ys = np.linspace(-1, 1, w), np.linspace(-1, 1, h)
    xv, yv = np.meshgrid(xs, ys)
    vignette = np.clip((np.sqrt(xv**2 + yv**2) - 0.5) / 0.9, 0, 1).astype(np.float32)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        pulse = 0.4 + 0.45 * (0.5 + 0.5 * np.sin((t - effect_start) * np.pi * 1.5))
        alpha = (vignette * pulse)[..., np.newaxis]
        return np.clip(base.astype(np.float32) * (1 - alpha), 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_rain(base_clip, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    rng = np.random.default_rng(13)
    N_DROPS = 200
    DROP_LEN = rng.integers(15, 60, size=N_DROPS)
    drop_x, drop_speed = rng.integers(0, w, size=N_DROPS), rng.uniform(300, 700, size=N_DROPS)
    drop_y0, drop_alpha = rng.integers(-h, 0, size=N_DROPS).astype(float), rng.uniform(0.25, 0.75, size=N_DROPS)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local, out = t - effect_start, base.copy()
        for i in range(N_DROPS):
            y_t = int((drop_y0[i] + drop_speed[i] * local) % (h + DROP_LEN[i]) - DROP_LEN[i])
            y_b = min(h, y_t + int(DROP_LEN[i]))
            y_t = max(0, y_t)
            if y_b > y_t and 0 <= drop_x[i] < w:
                a = drop_alpha[i]
                out[y_t:y_b, drop_x[i]] = np.clip(out[y_t:y_b, drop_x[i]].astype(np.float32) * (1 - a) + 220 * a, 0, 255).astype(np.uint8)
        return out
    return VideoClip(make_frame, duration=total)

def _effect_gif(base_clip, gif_path: Path, effect_start: float, effect_dur: float) -> object:
    from moviepy import VideoFileClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    gif = VideoFileClip(str(gif_path), has_mask=True)
    gw, gh = gif.size
    scale = min(w / gw, h / gh, 1.0)
    if scale < 1.0: gif = gif.resized(scale)
    gw, gh = gif.size
    if gif.duration < effect_dur:
        loops = int(np.ceil(effect_dur / gif.duration))
        gif = concatenate_videoclips([gif] * loops).subclipped(0, effect_dur)
    else: gif = gif.subclipped(0, effect_dur)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        gframe = gif.get_frame(t - effect_start)
        if gframe.shape[2] == 4:
            alpha = gframe[..., 3:4].astype(np.float32) / 255.0
            rgb = gframe[..., :3].astype(np.float32)
        else:
            alpha = np.full((gh, gw, 1), 0.8, dtype=np.float32)
            rgb = gframe.astype(np.float32)
        out = base.copy().astype(np.float32)
        out[(h-gh)//2:(h-gh)//2+gh, (w-gw)//2:(w-gw)//2+gw] = out[(h-gh)//2:(h-gh)//2+gh, (w-gw)//2:(w-gw)//2+gw] * (1 - alpha) + rgb * alpha
        return np.clip(out, 0, 255).astype(np.uint8)
    from moviepy import VideoClip
    return VideoClip(make_frame, duration=total)

# ─────────────────────────── New effects ──────────────────────────────────────

def _effect_grayscale(base_clip, effect_start: float, effect_dur: float) -> object:
    """Drains all color to black & white — flashbacks, loss of hope."""
    from moviepy import VideoClip
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        gray = np.dot(base[..., :3].astype(np.float32), [0.2989, 0.5870, 0.1140])
        return np.stack([gray, gray, gray], axis=-1).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_redtint(base_clip, effect_start: float, effect_dur: float) -> object:
    """Menacing red color wash — rage, danger, villain aura."""
    from moviepy import VideoClip
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        pulse = 0.25 + 0.15 * np.sin(local * np.pi * 2.0)
        out = base.astype(np.float32)
        out[..., 0] = np.clip(out[..., 0] + 80 * pulse, 0, 255)  # boost red
        out[..., 1] = out[..., 1] * (1.0 - pulse * 0.4)           # suppress green
        out[..., 2] = out[..., 2] * (1.0 - pulse * 0.5)           # suppress blue
        return np.clip(out, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_blur(base_clip, effect_start: float, effect_dur: float) -> object:
    """Progressive box blur — dream sequences, flashbacks, disorientation."""
    from moviepy import VideoClip
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        progress = min(1.0, local / max(effect_dur * 0.3, 0.1))
        k = max(1, int(progress * 12)) * 2 + 1  # odd kernel size 1-25
        out = base.astype(np.float32)
        # Simple multi-pass box blur (fast NumPy approximation of Gaussian)
        for _ in range(2):
            # Horizontal pass
            pad = np.pad(out, ((0, 0), (k//2, k//2), (0, 0)), mode='edge')
            out = np.stack([np.convolve(pad[r, :, c], np.ones(k)/k, mode='valid')
                           for r in range(out.shape[0]) for c in range(3)]).reshape(out.shape)
        return np.clip(out, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_invert(base_clip, effect_start: float, effect_dur: float) -> object:
    """Full color inversion (negative) — horror, corruption, mind control."""
    from moviepy import VideoClip
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        # Smooth transition in/out over 0.15s
        fade_len = min(0.15, effect_dur / 4.0)
        if local < fade_len:
            alpha = local / fade_len
        elif local > effect_dur - fade_len:
            alpha = (effect_dur - local) / fade_len
        else:
            alpha = 1.0
        inverted = (255 - base).astype(np.float32)
        return np.clip(base.astype(np.float32) * (1 - alpha) + inverted * alpha, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

def _effect_speedlines(base_clip, effect_start: float, effect_dur: float) -> object:
    """Anime-style radial impact lines from center — hype, power moments."""
    from moviepy import VideoClip
    w, h = base_clip.size
    total = base_clip.duration
    e_end = min(effect_start + effect_dur, total)
    # Pre-compute radial line mask
    cy, cx = h // 2, w // 2
    ys, xs = np.mgrid[0:h, 0:w]
    angles = np.arctan2(ys - cy, xs - cx)
    radii = np.sqrt((xs - cx)**2 + (ys - cy)**2)
    max_r = np.sqrt(cx**2 + cy**2)
    radial_norm = radii / max_r  # 0 at center, 1 at corners
    def make_frame(t):
        base = base_clip.get_frame(t)
        if t < effect_start or t > e_end: return base
        local = t - effect_start
        # Rotating angular stripes
        rotation = local * 3.0
        stripe = np.sin((angles + rotation) * 40.0)
        # Lines only appear in outer ring
        mask = (stripe > 0.3).astype(np.float32) * np.clip((radial_norm - 0.3) * 2.5, 0, 1)
        pulse = 0.3 + 0.2 * np.sin(local * np.pi * 4.0)
        alpha = (mask * pulse)[..., np.newaxis]
        white = np.ones_like(base, dtype=np.float32) * 255
        return np.clip(base.astype(np.float32) * (1 - alpha) + white * alpha, 0, 255).astype(np.uint8)
    return VideoClip(make_frame, duration=total)

_BUILTIN_EFFECTS = {
    'flash': _effect_flash, 'glitch': _effect_glitch, 'fire': _effect_fire,
    'vignette': _effect_vignette, 'rain': _effect_rain,
    'grayscale': _effect_grayscale, 'redtint': _effect_redtint,
    'blur': _effect_blur, 'invert': _effect_invert, 'speedlines': _effect_speedlines,
}

def _apply_effect(clip, effect_name: str, effect_start: float, effect_duration, video_name: str | None = None) -> object:
    name_lower = effect_name.lower().strip()
    frame_dur = clip.duration or 1.0
    if effect_duration is None:
        if name_lower in ['flash', 'glitch']: effect_dur = min(0.5, max(0.0, frame_dur - effect_start))
        else: effect_dur = max(0.0, frame_dur - effect_start)
    else: effect_dur = min(float(effect_duration), max(0.0, frame_dur - effect_start))
    if effect_dur <= 0: return clip
    if name_lower in _BUILTIN_EFFECTS: return _BUILTIN_EFFECTS[name_lower](clip, effect_start, effect_dur)
    
    gif_path = None
    if effect_name:
        if video_name:
            local_gif_path = Path('Videos') / video_name / 'Assets' / 'effects' / effect_name
            if local_gif_path.exists(): 
                gif_path = local_gif_path
            else:
                for ext in ('.gif', '.mp4', '.webm'):
                    local_gif_path_ext = Path('Videos') / video_name / 'Assets' / 'effects' / (effect_name + ext)
                    if local_gif_path_ext.exists():
                        gif_path = local_gif_path_ext
                        break
                        
        if not gif_path:
            gif_path = EFFECTS_DIR / effect_name
            if not gif_path.exists():
                for ext in ('.gif', '.mp4', '.webm'):
                    if (EFFECTS_DIR / (effect_name + ext)).exists():
                        gif_path = EFFECTS_DIR / (effect_name + ext)
                        break
                        
    if gif_path and gif_path.exists(): return _effect_gif(clip, gif_path, effect_start, effect_dur)
    return clip

# ─────────────────────────── Main assembly ────────────────────────────────────

def build_video(timeline_path: str | Path = 'data/output/timeline.json', output_path: str | Path = 'data/output/videos/final_video.mp4', chat_dir: str | Path = CHAT_DIR, video_name: str | None = None) -> None:
    timeline_path, output_path = Path(timeline_path), Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(timeline_path, encoding='utf-8') as f:
        timeline = json.load(f)

    if not timeline: raise ValueError("timeline.json is empty")

    default_sfx_path = resolve_sfx_path(DEFAULT_SFX, video_name)
    has_default_sfx = default_sfx_path.exists()

    # ── High-Precision Time Map ──
    time_map, total_clock = {}, 0.0
    for i, entry in enumerate(timeline):
        dur = float(entry.get('duration', 3.0))
        time_map[i + 1] = (total_clock, total_clock + dur)
        total_clock += dur
        if entry.get('blink', False):
            total_clock += BLINK_DURATION

    video_clips, audio_clips, current_ts = [], [], 0.0
    print(f"[build_video] Assembling {len(timeline)} clips ({total_clock:.2f}s) ...")

    for i, entry in enumerate(timeline):
        fname, duration = entry.get('filename', ''), float(entry.get('duration', 3.0))
        sfx_file, ftype = entry.get('sfx'), entry.get('frame_type', 'chat')
        effect_name = entry.get('effect')
        effect_start = float(entry.get('effect_start') or 0.0)
        effect_duration = entry.get('effect_duration')

        img_path = resolve_image_path(entry.get('image_source', fname), video_name) if ftype == 'image' else (Path(chat_dir) / fname)
        if not img_path.exists():
            current_ts += duration
            continue

        frame_clip = render_clip_from_entry(entry, img_path, duration, video_name=video_name)

        video_clips.append(frame_clip)

        if ftype == 'typing':
            if not entry.get('no_sfx'):
                if sfx_file:
                    s_path = resolve_sfx_path(sfx_file, video_name)
                    if s_path.exists():
                        audio_clips.append(_load_sfx(s_path, duration, current_ts))
                else:
                    audio_clips.append(_build_typing_sfx(duration, current_ts, video_name))
        else:
            if not entry.get('no_sfx') and has_default_sfx:
                audio_clips.append(_load_sfx(default_sfx_path, duration, current_ts))

            if sfx_file and not entry.get('no_sfx'):
                s_path = resolve_sfx_path(sfx_file, video_name)
                if s_path.exists() and s_path.resolve() != default_sfx_path.resolve():
                    audio_clips.append(_load_sfx(s_path, duration, current_ts))

        current_ts += duration
        if entry.get('blink', False):
            video_clips.append(_blink_clip())
            current_ts += BLINK_DURATION

    # ── Resolve Background Music Spans & Audio Ducking ──
    seen_spans = set()
    bgm_clips = []
    
    # Collect loud SFX for ducking windows
    ducking_windows = []
    for entry, a_clip in zip(timeline, audio_clips):
        if hasattr(a_clip, 'start'):
            ducking_windows.append((a_clip.start, a_clip.start + a_clip.duration))

    for entry in timeline:
        spans = entry.get('play_spans') or []
        for span in spans:
            sfx_fname = span['file']
            key = (sfx_fname, span['from_ss'], span['to_ss'], span.get('start_offset'), span.get('end_offset'))
            if key in seen_spans: continue
            seen_spans.add(key)
            # Clamp out-of-range ss indices to valid bounds instead of silently skipping.
            n_entries = len(time_map)
            if span['from_ss'] not in time_map:
                print(f"  [WARN] PLAY span from_ss={span['from_ss']} out of range — skipping span for '{sfx_fname}'.")
                continue
            if span['to_ss'] not in time_map:
                clamped = max(k for k in time_map if k <= span['to_ss'])
                print(f"  [WARN] PLAY span to_ss={span['to_ss']} out of range — clamping to ss{clamped}.")
                span = dict(span, to_ss=clamped)
            s_ts, _ = time_map[span['from_ss']]
            _, e_ts = time_map[span['to_ss']]
            span_dur = e_ts - s_ts
            s_path = resolve_sfx_path(sfx_fname, video_name)
            if s_path.exists() and span_dur > 0:
                audio = AudioFileClip(str(s_path))
                s_off = float(span.get('start_offset') or 0.0)
                e_off = span.get('end_offset')
                if e_off is not None: audio = audio.subclipped(s_off, min(audio.duration, float(e_off)))
                elif s_off > 0: audio = audio.subclipped(s_off)
                audio = audio.subclipped(0, min(audio.duration, span_dur))
                f_l = max(0.3, min(1.5, audio.duration * 0.05)) if audio.duration > 1.5 else (0.1 if audio.duration > 0.5 else 0.0)
                
                # Audio ducking filter
                def make_duck_filter(windows, duck_vol=AUDIO_DUCKING_VOL, fade_dur=0.2):
                    def filter_func(get_frame, t):
                        f = get_frame(t)
                        vol = np.ones_like(t)
                        for s, e in windows:
                            in_fade_down = (t >= s - fade_dur) & (t < s)
                            vol[in_fade_down] = np.minimum(vol[in_fade_down], 1.0 - (1.0 - duck_vol) * (t[in_fade_down] - (s - fade_dur)) / fade_dur)
                            in_window = (t >= s) & (t <= e)
                            vol[in_window] = np.minimum(vol[in_window], duck_vol)
                            in_fade_up = (t > e) & (t <= e + fade_dur)
                            vol[in_fade_up] = np.minimum(vol[in_fade_up], duck_vol + (1.0 - duck_vol) * (t[in_fade_up] - e) / fade_dur)
                        
                        m = vol if f.ndim == 1 else vol[:, np.newaxis]
                        return f * m
                    return filter_func
                
                audio = audio.with_effects([AudioFadeOut(f_l)]).with_start(s_ts)
                # Apply ducking if any windows exist
                if ducking_windows:
                    try:
                        # MoviePy v2 standard fl
                        audio = audio.fl(make_duck_filter(ducking_windows), keep_duration=True)
                    except AttributeError:
                        try:
                            audio = audio.transform(make_duck_filter(ducking_windows), apply_to=["audio"])
                        except Exception:
                            pass
                
                bgm_clips.append(audio)
                print(f"  [PLAY] Resolved \"{sfx_fname}\" | Start={s_ts:.2f}s Dur={span_dur:.2f}s")

    all_audio = audio_clips + bgm_clips
    final_video = concatenate_videoclips(video_clips, method='chain')
    if all_audio:
        final_video = final_video.with_audio(CompositeAudioClip(all_audio))
    n_cpu = os.cpu_count() or 4
    final_video.write_videofile(str(output_path), fps=OUTPUT_FPS, codec='libx264', preset='ultrafast', audio_codec='aac', logger='bar', threads=n_cpu)
    print(f"\n[DONE] Video saved: {output_path.resolve()}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--timeline', default='data/output/timeline.json')
    parser.add_argument('--output', default='data/output/videos/final_video.mp4')
    parser.add_argument('--chat_dir', default='data/output/frames')
    args = parser.parse_args()
    build_video(args.timeline, args.output, args.chat_dir)
