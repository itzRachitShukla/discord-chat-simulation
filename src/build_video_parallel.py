"""
build_video_parallel.py — FFmpeg-first parallel video assembly.

Strategy:
  Phase 1: Render each clip as an individual .mp4 segment (parallel)
    - "Simple" clips (static image) → FFmpeg from PNG (near-instant)
    - "Complex" clips (effects/zoom/shake/fade) → short MoviePy render
    - Blink clips → FFmpeg color source
  Phase 2: Concat all segments with FFmpeg concat demuxer (NO re-encode)
  Phase 3: Build audio track with MoviePy, mux onto video with FFmpeg
"""
from __future__ import annotations
import json, os, subprocess, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from moviepy import (
    AudioFileClip, CompositeAudioClip, ImageClip,
    concatenate_videoclips,
)
from moviepy.audio.fx import AudioFadeOut

from .build_video import (
    CHAT_DIR, ASSETS_DIR, SFX_DIR, OUTPUT_FPS, TARGET_W, TARGET_H,
    DEFAULT_SFX, BLINK_DURATION, SLOW_ZOOM_SCALE, FADE_DURATION,
    _letterbox, _load_sfx, _build_typing_sfx, _apply_zoom, _apply_small_transition,
    _apply_big_transition, _apply_cut_zoom, _apply_shake, _apply_effect,
    resolve_image_path, resolve_sfx_path, _motion_blur_transition,
    render_clip_from_entry, AUDIO_DUCKING_VOL
)
from src.config import CONFIG

# ─────────── Frame-snap helper ────────────────────────────────────────────────

def _snap(duration: float, fps: int = OUTPUT_FPS) -> tuple[int, float]:
    """Snap a duration to exact frame boundaries.
    Returns (n_frames, snapped_duration).
    This prevents audio drift: both video segments and audio timestamps
    use the same snapped values."""
    n = max(1, round(duration * fps))
    return n, n / fps

# ─────────── Classification ───────────────────────────────────────────────────
_COMPLEX_FLAGS = [
    'zoom', 'cut_zoom', 'big_transition', 'small_transition',
    'shake', 'slow_zoom', 'effect', 'fade_in', 'fade_out',
]

def _is_simple(entry: dict) -> bool:
    if entry.get('frame_type') == 'typing':
        return False
    return not any(entry.get(f) for f in _COMPLEX_FLAGS)

# ─────────── FFmpeg helpers ───────────────────────────────────────────────────

# Replicates _letterbox: scale to 1280 wide, crop bottom 720 if taller (shows newest msg), pad if shorter
_VF = "scale=1280:-2:flags=lanczos,crop=1280:min(ih\\,720):0:max(0\\,ih-720),pad=1280:720:0:(720-ih)/2:color=black"
_VF_FIT = "scale=1280:720:force_original_aspect_ratio=decrease:flags=lanczos,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black"

def _ffmpeg_simple(img_path: str, n_frames: int, out: str, ftype: str = 'chat') -> None:
    """Render a static image as an exact number of frames."""
    vf = _VF_FIT if ftype == 'image' else _VF
    subprocess.run([
        'ffmpeg', '-y', '-loop', '1', '-i', img_path,
        '-frames:v', str(n_frames), '-r', str(OUTPUT_FPS),
        '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'stillimage',
        '-pix_fmt', 'yuv420p', '-vf', vf,
        '-movflags', '+faststart', out,
    ], check=True, capture_output=True)

def _ffmpeg_blink(out: str) -> None:
    n_frames, _ = _snap(BLINK_DURATION)
    subprocess.run([
        'ffmpeg', '-y', '-f', 'lavfi',
        '-i', f'color=c=black:s={TARGET_W}x{TARGET_H}:r={OUTPUT_FPS}',
        '-frames:v', str(n_frames),
        '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart', out,
    ], check=True, capture_output=True)

def _ffmpeg_concat(segment_paths: list[str], out: str) -> None:
    list_file = Path(out).with_suffix('.txt')
    with open(list_file, 'w') as f:
        for p in segment_paths:
            f.write(f"file '{Path(p).resolve().as_posix()}'\n")
    subprocess.run([
        'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
        '-i', str(list_file), '-c', 'copy',
        '-movflags', '+faststart', out,
    ], check=True, capture_output=True)
    list_file.unlink(missing_ok=True)

def _ffmpeg_mux(video: str, audio: str, out: str) -> None:
    subprocess.run([
        'ffmpeg', '-y', '-i', video, '-i', audio,
        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
        '-movflags', '+faststart', out,
    ], check=True, capture_output=True)

# ─────────── Complex clip renderer (MoviePy, short clips only) ────────────────

def _moviepy_complex(entry: dict, chat_dir: Path, out: str, snapped_dur: float, video_name: str | None = None) -> None:
    """Render a complex clip using the unified high-res renderer and frame-snapped duration."""
    fname = entry.get('filename', '')
    ftype = entry.get('frame_type', 'chat')
    img_path = resolve_image_path(entry.get('image_source', fname), video_name) if ftype == 'image' else (chat_dir / fname)

    frame_clip = render_clip_from_entry(entry, img_path, snapped_dur, video_name=video_name)
    frame_clip.write_videofile(
        out, fps=OUTPUT_FPS, codec='libx264', preset='ultrafast',
        ffmpeg_params=['-pix_fmt', 'yuv420p'], audio=False, logger=None,
    )

# ─────────── Worker: render one segment ───────────────────────────────────────

def _render_one(idx: int, entry: dict, chat_dir: Path, tmp: Path, video_name: str | None = None) -> tuple[list[str], float]:
    """Returns (segment_paths, total_snapped_duration).
    The snapped duration is used to build the audio time_map so it stays
    perfectly in sync with the actual video frames."""
    fname = entry.get('filename', '')
    raw_dur = float(entry.get('duration', 3.0))
    ftype = entry.get('frame_type', 'chat')

    img_path = resolve_image_path(entry.get('image_source', fname), video_name) if ftype == 'image' else (chat_dir / fname)
    if not img_path.exists():
        return [], raw_dur  # still count duration for skipped frames

    n_frames, snapped_dur = _snap(raw_dur)
    seg = str(tmp / f'seg_{idx:04d}.mp4')
    paths = []
    total_dur = snapped_dur

    if _is_simple(entry):
        _ffmpeg_simple(str(img_path), n_frames, seg, ftype=ftype)
    else:
        _moviepy_complex(entry, chat_dir, seg, snapped_dur, video_name)
    paths.append(seg)

    if entry.get('blink', False):
        blink_seg = str(tmp / f'seg_{idx:04d}_blink.mp4')
        _ffmpeg_blink(blink_seg)
        _, blink_snapped = _snap(BLINK_DURATION)
        total_dur += blink_snapped
        paths.append(blink_seg)

    return paths, total_dur

# ─────────── Public API ───────────────────────────────────────────────────────

def build_video_parallel(
    timeline_path: str | Path = 'data/output/timeline.json',
    output_path:   str | Path = 'data/output/videos/final_video.mp4',
    chat_dir:      str | Path = 'data/output/frames',
    n_workers:     int | None = None,
    video_name:    str | None = None,
) -> None:
    timeline_path = Path(timeline_path)
    output_path   = Path(output_path)
    chat_dir_p    = Path(chat_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(timeline_path, encoding='utf-8') as f:
        timeline = json.load(f)
    if not timeline:
        raise ValueError("timeline.json is empty")

    if n_workers is None:
        n_workers = min(os.cpu_count() or 4, 8)

    n_simple  = sum(1 for e in timeline if _is_simple(e))
    n_complex = len(timeline) - n_simple
    print(f"\n[PARALLEL] {len(timeline)} clips: {n_simple} simple (FFmpeg) + {n_complex} complex (MoviePy)")
    print(f"[PARALLEL] Using {n_workers} workers\n")

    # ── Phase 1: Render segments in parallel ──────────────────────────────────
    tmp = output_path.parent / '_seg_tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # ordered_segments[i] = (list_of_segment_paths, snapped_total_duration)
    ordered_segments: list[tuple[list[str], float]] = [None] * len(timeline)

    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        futs = {}
        for i, entry in enumerate(timeline):
            futs[pool.submit(_render_one, i, entry, chat_dir_p, tmp, video_name)] = i

        done = 0
        for fut in as_completed(futs):
            idx = futs[fut]
            try:
                ordered_segments[idx] = fut.result()
            except Exception as e:
                print(f"  [FAIL] Clip {idx}: {e}")
                raw_dur = float(timeline[idx].get('duration', 3.0))
                ordered_segments[idx] = ([], raw_dur)
            done += 1
            if done % 25 == 0 or done == len(timeline):
                print(f"  [RENDER] {done}/{len(timeline)} segments done")

    t1 = time.time()
    print(f"\n[PARALLEL] Phase 1 done in {t1-t0:.1f}s")

    # Flatten in order + collect actual durations for audio sync
    all_segments = []
    actual_durations = []  # one snapped duration per timeline entry
    for segs_and_dur in ordered_segments:
        seg_paths, snap_dur = segs_and_dur
        actual_durations.append(snap_dur)
        if seg_paths:
            all_segments.extend(seg_paths)

    if not all_segments:
        raise RuntimeError("No segments rendered!")

    # ── Phase 2: Concat (no re-encode) ────────────────────────────────────────
    silent_video = str(tmp / 'silent_concat.mp4')
    print(f"[PARALLEL] Phase 2: Concatenating {len(all_segments)} segments ...")
    _ffmpeg_concat(all_segments, silent_video)
    t2 = time.time()
    print(f"[PARALLEL] Concat done in {t2-t1:.1f}s")

    # ── Phase 3: Audio ────────────────────────────────────────────────────────
    print("[PARALLEL] Phase 3: Building audio track ...")

    default_sfx_path = resolve_sfx_path(DEFAULT_SFX, video_name)
    has_default_sfx  = default_sfx_path.exists()

    # Build global time_map from ACTUAL snapped durations (not raw timeline)
    # This guarantees audio timestamps match the real video frame positions.
    time_map, total_clock = {}, 0.0
    for i, entry in enumerate(timeline):
        snap_dur = actual_durations[i]
        # snap_dur already includes blink if present (from _render_one)
        # But time_map needs clip-only duration for PLAY span resolution,
        # so we extract the clip portion.
        has_blink = entry.get('blink', False)
        _, blink_snap = _snap(BLINK_DURATION)
        clip_dur = snap_dur - blink_snap if has_blink else snap_dur
        time_map[i + 1] = (total_clock, total_clock + clip_dur)
        total_clock += snap_dur  # advance by full amount (clip + blink)

    audio_clips = []
    current_ts = 0.0
    for i, entry in enumerate(timeline):
        snap_dur = actual_durations[i]
        has_blink = entry.get('blink', False)
        _, blink_snap = _snap(BLINK_DURATION)
        clip_dur = snap_dur - blink_snap if has_blink else snap_dur

        sfx_file = entry.get('sfx')
        has_zoom = any([entry.get('zoom'), entry.get('cut_zoom'),
                        entry.get('big_transition'), entry.get('small_transition')])
        fname = entry.get('filename', '')
        ftype = entry.get('frame_type', 'chat')
        img_path = resolve_image_path(entry.get('image_source', fname), video_name) if ftype == 'image' else (chat_dir_p / fname)
        if not img_path.exists():
            current_ts += snap_dur
            continue

        if ftype == 'typing':
            if not entry.get('no_sfx'):
                if sfx_file:
                    s_path = resolve_sfx_path(sfx_file, video_name)
                    if s_path.exists():
                        audio_clips.append(_load_sfx(s_path, clip_dur, current_ts))
                else:
                    audio_clips.append(_build_typing_sfx(clip_dur, current_ts, video_name))
        else:
            if not entry.get('no_sfx') and has_default_sfx:
                audio_clips.append(_load_sfx(default_sfx_path, clip_dur, current_ts))
            if sfx_file and not entry.get('no_sfx'):
                s_path = resolve_sfx_path(sfx_file, video_name)
                if s_path.exists() and s_path.resolve() != default_sfx_path.resolve():
                    audio_clips.append(_load_sfx(s_path, clip_dur, current_ts))
        current_ts += snap_dur

    # Collect loud SFX for ducking windows
    ducking_windows = []
    for a_clip in audio_clips:
        if hasattr(a_clip, 'start'):
            ducking_windows.append((a_clip.start, a_clip.start + a_clip.duration))

    # PLAY spans
    seen_spans = set()
    for entry in timeline:
        for span in (entry.get('play_spans') or []):
            key = (span['file'], span['from_ss'], span['to_ss'],
                   span.get('start_offset'), span.get('end_offset'))
            if key in seen_spans: continue
            seen_spans.add(key)
            if span['from_ss'] not in time_map:
                print(f"  [WARN] PLAY from_ss={span['from_ss']} out of range — skipping.")
                continue
            if span['to_ss'] not in time_map:
                clamped = max(k for k in time_map if k <= span['to_ss'])
                span = dict(span, to_ss=clamped)
            s_ts, _ = time_map[span['from_ss']]
            _, e_ts = time_map[span['to_ss']]
            span_dur = e_ts - s_ts
            s_path = resolve_sfx_path(span['file'], video_name)
            if s_path.exists() and span_dur > 0:
                audio = AudioFileClip(str(s_path))
                s_off = float(span.get('start_offset') or 0.0)
                e_off = span.get('end_offset')
                if e_off is not None: audio = audio.subclipped(s_off, min(audio.duration, float(e_off)))
                elif s_off > 0: audio = audio.subclipped(s_off)
                audio = audio.subclipped(0, min(audio.duration, span_dur))
                fl = max(0.3, min(1.5, audio.duration * 0.05)) if audio.duration > 1.5 else (0.1 if audio.duration > 0.5 else 0.0)
                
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
                
                audio = audio.with_effects([AudioFadeOut(fl)]).with_start(s_ts)
                if ducking_windows:
                    try:
                        audio = audio.fl(make_duck_filter(ducking_windows), keep_duration=True)
                    except AttributeError:
                        try:
                            audio = audio.transform(make_duck_filter(ducking_windows), apply_to=["audio"])
                        except Exception:
                            pass
                            
                audio_clips.append(audio)
                print(f'  [PLAY] "{span["file"]}" Start={s_ts:.1f}s Dur={span_dur:.1f}s')

    if audio_clips:
        audio_tmp = str(tmp / 'audio.wav')
        composite = CompositeAudioClip(audio_clips)
        composite.write_audiofile(audio_tmp, fps=44100, logger=None)
        _ffmpeg_mux(silent_video, audio_tmp, str(output_path))
    else:
        import shutil
        shutil.copy2(silent_video, str(output_path))

    t3 = time.time()
    print(f"[PARALLEL] Audio + mux done in {t3-t2:.1f}s")

    # Cleanup
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n[DONE] Video saved: {output_path.resolve()}")
    print(f"[DONE] Total time: {t3-t0:.1f}s")


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--timeline', default='data/output/timeline.json')
    p.add_argument('--output',   default='data/output/videos/final_video.mp4')
    p.add_argument('--chat_dir', default='data/output/frames')
    p.add_argument('--workers',  type=int, default=None)
    p.add_argument('--video',    type=str, default=None)
    a = p.parse_args()
    build_video_parallel(a.timeline, a.output, a.chat_dir, a.workers, a.video)
