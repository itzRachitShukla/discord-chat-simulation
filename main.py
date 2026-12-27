"""
main.py
-------
1-click orchestrator for the Beluga-style video pipeline.
Reorganized structure with assets/ and data/ folders.

Usage:
    python main.py data/input/creative_script.txt --video "Video 06"

When --video is provided, everything (frames, timeline, output) is scoped
to the project folder under data/videos/<video_name>/.
"""

from __future__ import annotations

import argparse
import sys
import datetime
from pathlib import Path

# Add src to path if needed (though running from root should work)
from src.config import CONFIG
from src.parse_script import parse_script, TimelineLogger, TimelineEntry
from src.generate_chat import generate_frames


def get_ist_timestamp() -> str:
    """Returns current timestamp in YYYY-MM-DD_HH-MM-SS format (IST)."""
    # Assuming system time is IST as per user's metadata, 
    # but we can force it if we want to be robust.
    # For now, we use the current local time.
    now = datetime.datetime.now()
    # Note: Windows filenames cannot contain a colon ':', so we use '.' for time.
    return now.strftime("%#d %B %#I.%M %p")



def main() -> None:
    parser = argparse.ArgumentParser(
        description='Beluga-style video pipeline — 1-click runner'
    )
    parser.add_argument('script', nargs='?', default=None, help='Path to the dialogue script (.txt)')
    parser.add_argument('--playbook-summary', action='store_true', help='Print compact comedy_playbook.json summary and exit')
    parser.add_argument('--rate', default=None, metavar='VIDEO_NAME', help='Rate a rendered video in comedy_playbook.json (1-10)')
    parser.add_argument('--score', type=float, default=8.0, help='Score (1-10) for --rate')
    parser.add_argument('--note', default='', help='Feedback note for --rate')
    parser.add_argument('--ban', default=None, help='Optional cliché phrase to ban via --rate')
    parser.add_argument('--output',    default=None,                help='Output MP4 filename (auto-generated if empty)')
    parser.add_argument('--timeline',  default=None,                help='Timeline JSON path (auto if --video used)')
    parser.add_argument('--chat-dir',  default=None,                help='Directory for PNG frames (auto if --video used)')
    parser.add_argument('--no-video',  action='store_true',                   help='Skip video assembly (frames only)')
    parser.add_argument('--workers',   type=int, default=None,                 help='Number of parallel workers for video encoding (default: auto)')
    parser.add_argument('--fast', '--parallel', action='store_true', dest='fast', help='Use multi-threaded FFmpeg parallel builder (default)')
    parser.add_argument('--sequential', action='store_true', help='Use legacy single-threaded MoviePy builder instead of parallel FFmpeg')
    parser.add_argument('--thumbnail', action='store_true', help='Automatically render and composite thumbnail PNG')
    parser.add_argument('--shorts', action='store_true', help='Export 1080x1920 YouTube Short (short.mp4) using # SHORT_CLIP')
    parser.add_argument('--upload-yt', action='store_true', help='Automatically upload rendered video to YouTube')
    parser.add_argument('--yt-title', default=None, help='Custom YouTube video title')
    parser.add_argument('--yt-desc', default=None, help='Custom YouTube video description')
    parser.add_argument('--yt-thumbnail', default=None, help='Custom YouTube thumbnail image path')
    parser.add_argument('--yt-privacy', default='unlisted', choices=['public', 'unlisted', 'private'], help='YouTube privacy status (default: unlisted)')
    parser.add_argument('--yt-premiere', action='store_true', help='Set video as a YouTube Premiere')
    parser.add_argument('--yt-tags', default=None, help='Comma-separated YouTube tags')
    parser.add_argument('--yt-comment', default=None, help='Custom first comment to post on the video')
    parser.add_argument(
        '--video',
        default=None,
        metavar='VIDEO_NAME',
        help=(
            'Name of the video project (e.g. "Video 06"). '
            'When set, frames/timeline/output are scoped to data/videos/<name>/. '
            'Also used for per-video profile pictures under '
            'assets/profile_pictures/videos/<name>/.'
        ),
    )
    args = parser.parse_args()

    if args.playbook_summary:
        import json
        from src.comedy_memory import get_playbook_summary
        print(json.dumps(get_playbook_summary(), indent=2, ensure_ascii=False))
        return

    if args.rate:
        import json
        from src.comedy_memory import rate_video
        rate_video(args.rate, score=args.score, note=args.note, ban=args.ban)
        print(json.dumps({"status": "rated", "video": args.rate, "score": args.score}, indent=2))
        return

    if not args.script:
        parser.error("the following arguments are required: script (unless --playbook-summary or --rate is used)")

    script_path = Path(args.script)
    if not script_path.exists():
        print(f"[ERROR] Script file not found: {script_path}")
        sys.exit(1)

    # ── Project management ────────────────────────────────────────────────────
    project = None
    if args.video:
        from src.video_manager import VideoProject
        project = VideoProject(args.video)
        project.init(source_script=script_path)

        print(f"\n{'='*60}")
        print(f"[PROJECT] {project.video_name}")
        print(f"{'='*60}")
        print(project.summary())
        print()

    # Resolve paths: project-scoped if --video, legacy fallback otherwise
    if project:
        timeline_path = str(project.timeline_path) if args.timeline is None else args.timeline
        chat_dir      = str(project.frames_dir)    if args.chat_dir is None else args.chat_dir
        output_path   = str(project.get_output_path()) if args.output is None else args.output
    else:
        # Legacy mode (no --video flag)
        timeline_path = args.timeline or 'data/output/timeline.json'
        run_timestamp = get_ist_timestamp()

        if args.chat_dir is None:
            chat_dir = str(Path('data/output/frames') / run_timestamp)
        else:
            chat_dir = args.chat_dir

        if args.output is None:
            video_dir = Path('data/output/videos')
            video_dir.mkdir(parents=True, exist_ok=True)
            output_path = str(video_dir / f"{run_timestamp}.mp4")
        else:
            output_path = args.output

    # Ensure parent directories exist
    Path(timeline_path).parent.mkdir(parents=True, exist_ok=True)
    Path(chat_dir).mkdir(parents=True, exist_ok=True)

    # ── Step 1: Parse script ──────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"[1/3] Parsing script: {script_path}")
    print('='*60)
    parsed_lines = parse_script(script_path)
    print(f"  Found {len(parsed_lines)} dialogue/image entries.")

    # ── Auto-fetch missing character anime avatars ────────────────────────────
    script_chars = set()
    for pl in parsed_lines:
        if pl.character:
            script_chars.add(pl.character)
        if getattr(pl, 'reply_char', None):
            script_chars.add(pl.reply_char)
        for vm in (getattr(pl, 'vc_members', None) or []):
            script_chars.add(vm)
    if script_chars:
        from src.sync_profiles import auto_fetch_missing_characters
        fetched = auto_fetch_missing_characters(script_chars, video_name=args.video)
        if fetched:
            print(f"  [PROFILES] Auto-fetched {len(fetched)} missing character avatar(s): {', '.join(fetched)}")

    # ── Auto-fetch missing sound effects (SFX & BGM) ──────────────────────────
    script_sfx = {pl.sfx for pl in parsed_lines if pl.sfx} | {pl.play_file for pl in parsed_lines if pl.play_file}
    if script_sfx:
        from src.sync_sfx import auto_fetch_missing_sfx
        fetched_sfx = auto_fetch_missing_sfx(script_sfx, video_name=args.video)
        if fetched_sfx:
            print(f"  [SFX] Auto-fetched {len(fetched_sfx)} new sound effect(s): {', '.join(fetched_sfx)}")

    # ── Step 2: Generate frames & timeline ──────────────────────────────────
    print(f"\n{'='*60}")
    print(f"[2/3] Generating PNG frames -> {chat_dir}/")

    print('='*60)

    frame_meta = generate_frames(parsed_lines, output_dir=chat_dir, video_name=args.video)

    # Write timeline.json
    logger = TimelineLogger(timeline_path)
    for meta in frame_meta:
        logger.append(TimelineEntry(
            filename         = meta['filename'],
            duration         = meta['duration'],
            sfx              = meta.get('sfx'),
            zoom             = meta.get('zoom'),
            shake            = meta.get('shake'),
            cut_zoom         = meta.get('cut_zoom'),
            small_transition = meta.get('small_transition', False),
            big_transition   = meta.get('big_transition', False),
            blink            = meta.get('blink', False),
            no_sfx           = meta.get('no_sfx', False),
            slow_zoom        = meta.get('slow_zoom', False),
            fade_in          = meta.get('fade_in', False),
            fade_out         = meta.get('fade_out', False),
            frame_type       = meta.get('frame_type', 'chat'),
            image_source     = meta.get('image_source'),
            word_coords      = meta.get('word_coords'),
            latest_msg_bbox  = meta.get('latest_msg_bbox'),
            canvas_width     = meta.get('canvas_width', 1777),
            play_spans       = meta.get('play_spans'),
            effect           = meta.get('effect'),
            effect_start     = meta.get('effect_start', 0.0),
            effect_duration  = meta.get('effect_duration'),
            typing_char      = meta.get('typing_char'),
            typing_bar_y     = meta.get('typing_bar_y'),
        ))

    print(f"\n  [OK] {timeline_path} written with {len(frame_meta)} entries.")


    if args.no_video:
        print("\n[--no-video] Skipping video assembly. Done!")
        return

    # ── Step 3: Build video ──────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"[3/3] Assembling video -> {output_path}")
    print('='*60)

    use_parallel = not args.sequential and (args.fast or CONFIG.get('default_builder', 'parallel') == 'parallel')
    if use_parallel:
        print("  [PARALLEL MODE] Using multi-threaded FFmpeg parallel builder...")
        from src.build_video_parallel import build_video_parallel
        build_video_parallel(timeline_path, output_path, chat_dir, n_workers=args.workers, video_name=args.video)
    else:
        from src.build_video import build_video
        build_video(timeline_path, output_path, chat_dir, video_name=args.video)

    if args.thumbnail:
        print(f"\n[THUMBNAIL] Generating video thumbnail snippet...")
        from src.chat_snippet import render_thumbnail
        from src.compose_thumbnail import make_thumbnail
        from src.parse_script import parse_script_metadata

        script_meta = parse_script_metadata(script_path)
        thumb_lines = []
        for line in parsed_lines:
            if line.frame_type == 'chat' and line.character and line.text:
                thumb_lines.append(f"{line.character}: {line.text}")
                if len(thumb_lines) >= 2:
                    break
        if thumb_lines:
            thumb_img = render_thumbnail(thumb_lines, video_name=args.video)
            snippet_path = Path(output_path).parent / 'Assets' / 'thumbnails' / 'chat_snippet.png'
            snippet_path.parent.mkdir(parents=True, exist_ok=True)
            thumb_img.save(snippet_path)
            print(f"  [OK] Saved chat snippet -> {snippet_path}")

            main_thumb = Path(output_path).parent / 'thumbnail.png'
            base_art = Path(output_path).parent / 'Assets' / 'thumbnails' / 'base.png'
            hook_header = script_meta.get('thumbnail_hook') or script_meta.get('title') or 'EXPOSED!'
            if base_art.exists():
                make_thumbnail(base_art, snippet_path, main_thumb, hook_header)
            elif not main_thumb.exists():
                make_thumbnail(None, snippet_path, main_thumb, hook_header)

    if args.shorts:
        print(f"\n[SHORTS] Exporting 1080x1920 vertical YouTube Short...")
        from src.shorts_exporter import export_short
        short_out = Path(output_path).parent / 'short.mp4'
        export_short(
            timeline_path,
            chat_dir,
            short_out,
            script_path=script_path,
            video_name=args.video,
        )

    # ── Step 4: YouTube Upload (optional) ──────────────────────────────────────
    if args.upload_yt:
        from src.parse_script import parse_script_metadata
        from src.youtube_uploader import upload_to_youtube
        
        meta = parse_script_metadata(script_path)
        yt_title = args.yt_title or meta.get('title') or (project.video_name if project else script_path.stem)
        yt_desc = args.yt_desc or meta.get('desc') or "Generated by Discord Chat Simulation Pipeline."
        yt_tags = [t.strip() for t in args.yt_tags.split(',')] if args.yt_tags else (meta.get('tags') or ["discord", "animation"])
        yt_thumb = args.yt_thumbnail or meta.get('thumbnail')
        if not yt_thumb and (Path(output_path).parent / 'thumbnail.png').exists():
            yt_thumb = Path(output_path).parent / 'thumbnail.png'
            
        print(f"\n{'='*60}")
        print(f"[4/4] Uploading to YouTube...")
        print('='*60)
        upload_to_youtube(
            video_path=output_path,
            title=yt_title,
            description=yt_desc,
            tags=yt_tags,
            thumbnail_path=yt_thumb,
            privacy_status=args.yt_privacy,
            is_premiere=args.yt_premiere,
            first_comment=args.yt_comment
        )

    # ── Save run metadata if project mode ─────────────────────────────────────
    if project:
        project.save_run_metadata({
            'script':    str(script_path),
            'timeline':  timeline_path,
            'frames':    chat_dir,
            'output':    output_path,
            'n_frames':  len(frame_meta),
        })
        print(f"\n[PROJECT] Run metadata saved to {project.root / 'runs.json'}")


if __name__ == '__main__':
    main()
