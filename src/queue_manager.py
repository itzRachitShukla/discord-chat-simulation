"""
queue_manager.py
----------------
Manages the rolling 3-day YouTube publishing buffer (6 videos = 2/day) in
data/queue_state.json, allocates daily UTC slots, invokes scheduled uploads,
and posts preview cards to DISCORD_REVIEW_WEBHOOK_URL.

Usage:
    python src/queue_manager.py --status
    python src/queue_manager.py --schedule "Video 40" [--dry-run]
    python src/queue_manager.py --notify "Video 40"
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

import requests

sys.path.append(str(Path(__file__).parent.parent))

from src.config import CONFIG
from src.parse_script import parse_script_metadata
from src.youtube_uploader import upload_to_youtube, upload_video_project

QUEUE_STATE_PATH = Path('data/queue_state.json')
BUFFER_TARGET = 6  # 3 days * 2 videos/day


def _load_env_var(name: str) -> Optional[str]:
    if os.environ.get(name):
        return os.environ[name].strip()
    env_p = Path('.env')
    if env_p.exists():
        for line in env_p.read_text(encoding='utf-8').splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('#') or '=' not in stripped:
                continue
            k, v = stripped.split('=', 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'")
    return None


def load_queue_state(path: Path = QUEUE_STATE_PATH) -> dict:
    if not path.exists():
        state = {"buffer_target": BUFFER_TARGET, "scheduled": []}
        save_queue_state(state, path)
        return state
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        data.setdefault("buffer_target", BUFFER_TARGET)
        data.setdefault("scheduled", [])
        return data
    except Exception:
        return {"buffer_target": BUFFER_TARGET, "scheduled": []}


def save_queue_state(state: dict, path: Path = QUEUE_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')


def _parse_iso_utc(ts: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone(datetime.timezone.utc)


def get_next_open_slot(state: dict, now_utc: Optional[datetime.datetime] = None) -> str:
    """
    Finds the earliest open slot from CONFIG['daily_publish_slots_utc'] at least
    15 minutes in the future that is not already reserved in state['scheduled'].
    Returns RFC 3339 UTC string (e.g. '2026-11-26T12:00:00Z').
    """
    if now_utc is None:
        now_utc = datetime.datetime.now(datetime.timezone.utc)
    min_allowed = now_utc + datetime.timedelta(minutes=15)

    slots = CONFIG.get('daily_publish_slots_utc', ['12:00', '18:00'])
    occupied = {
        item.get('publish_at_utc')
        for item in state.get('scheduled', [])
        if item.get('publish_at_utc')
    }

    for day_offset in range(0, 30):
        day = (now_utc + datetime.timedelta(days=day_offset)).date()
        for slot_hm in sorted(slots):
            hh, mm = [int(x) for x in slot_hm.split(':', 1)]
            candidate = datetime.datetime(day.year, day.month, day.day, hh, mm, 0, tzinfo=datetime.timezone.utc)
            if candidate < min_allowed:
                continue
            iso = candidate.strftime('%Y-%m-%dT%H:%M:%SZ')
            if iso not in occupied:
                return iso

    raise RuntimeError("No open scheduling slot found within 30 days.")


def _suggest_next_video_name() -> str:
    videos_dir = Path('Videos')
    max_num = 39
    if videos_dir.is_dir():
        for p in videos_dir.iterdir():
            if p.is_dir():
                m = re.match(r'^Video\s+(\d+)$', p.name, re.IGNORECASE)
                if m:
                    max_num = max(max_num, int(m.group(1)))
    return f"Video {max_num + 1}"


def get_queue_status(path: Path = QUEUE_STATE_PATH) -> dict:
    state = load_queue_state(path)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    upcoming = [
        item for item in state.get('scheduled', [])
        if item.get('publish_at_utc') and _parse_iso_utc(item['publish_at_utc']) > now_utc
    ]
    target = int(state.get('buffer_target', BUFFER_TARGET))
    needed = max(0, target - len(upcoming))
    return {
        "now_utc": now_utc.strftime('%Y-%m-%dT%H:%M:%SZ'),
        "buffer_target": target,
        "scheduled_upcoming": len(upcoming),
        "slots_needed": needed,
        "daily_publish_slots_utc": CONFIG.get('daily_publish_slots_utc', ['12:00', '18:00']),
        "next_open_slot_utc": get_next_open_slot(state, now_utc),
        "next_suggested_video_name": _suggest_next_video_name(),
        "upcoming": upcoming,
    }


def _find_project_assets(video_name: str) -> dict:
    proj = Path('Videos') / video_name
    mp4s = sorted(proj.glob('*.mp4'), key=lambda p: p.stat().st_mtime, reverse=True) if proj.is_dir() else []
    main_mp4 = next((p for p in mp4s if p.name.lower() != 'short.mp4'), None)
    short_mp4 = proj / 'short.mp4' if (proj / 'short.mp4').exists() else None

    thumb = proj / 'thumbnail.png'
    if not thumb.exists():
        alt = proj / 'Assets' / 'thumbnails' / 'thumbnail.png'
        thumb = alt if alt.exists() else None

    script_p = proj / 'Assets' / 'scripts' / 'script.txt'
    if not script_p.exists():
        alt_s = proj / 'script.txt'
        script_p = alt_s if alt_s.exists() else None

    meta = parse_script_metadata(script_p) if script_p else {}
    return {
        "project_dir": proj,
        "main_mp4": main_mp4,
        "short_mp4": short_mp4,
        "thumbnail": thumb,
        "script_path": script_p,
        "meta": meta,
    }


def send_discord_preview(
    video_name: str,
    *,
    publish_at_utc: Optional[str] = None,
    critic_scores: Optional[dict] = None,
) -> bool:
    """Posts Title, Critic Scores, Scheduled Time, and Thumbnail to DISCORD_REVIEW_WEBHOOK_URL."""
    webhook_url = _load_env_var('DISCORD_REVIEW_WEBHOOK_URL')
    assets = _find_project_assets(video_name)
    meta = assets['meta']
    title = meta.get('title') or video_name

    lines = [
        f"**Scheduled Video Preview — {video_name}**",
        f"**Title:** {title}",
        f"**Scheduled UTC:** `{publish_at_utc or 'Pending'}`",
    ]
    if critic_scores:
        scores_str = ", ".join(f"{k}: {v}/10" for k, v in critic_scores.items())
        lines.append(f"**Critic Scores:** {scores_str}")
    if assets['short_mp4']:
        lines.append(f"**Short Ready:** `{assets['short_mp4']}`")

    content = "\n".join(lines)

    if not webhook_url or 'your-webhook' in webhook_url.lower():
        print(f"[NOTIFY] DISCORD_REVIEW_WEBHOOK_URL not configured. Preview summary:\n{content}")
        return False

    try:
        thumb = assets['thumbnail']
        if thumb and thumb.exists():
            with open(thumb, 'rb') as f:
                resp = requests.post(
                    webhook_url,
                    data={"payload_json": json.dumps({"content": content})},
                    files={"file": (thumb.name, f, "image/png")},
                    timeout=15,
                )
        else:
            resp = requests.post(webhook_url, json={"content": content}, timeout=15)
        ok = 200 <= resp.status_code < 300
        print(f"[NOTIFY] Discord webhook status={resp.status_code}")
        return ok
    except Exception as e:
        print(f"[WARN] Discord webhook post failed: {e}")
        return False


def schedule_video(
    video_name: str,
    *,
    dry_run: bool = False,
    critic_scores: Optional[dict] = None,
    queue_path: Path = QUEUE_STATE_PATH,
) -> dict:
    assets = _find_project_assets(video_name)
    if not assets['project_dir'].is_dir():
        raise FileNotFoundError(f"Video project folder not found: {assets['project_dir']}")
    if not assets['main_mp4']:
        raise FileNotFoundError(f"No rendered main MP4 found in {assets['project_dir']}")

    state = load_queue_state(queue_path)
    slot_iso = get_next_open_slot(state)
    meta = assets['meta']
    title = meta.get('title') or video_name

    if dry_run:
        preview = {
            "dry_run": True,
            "video_name": video_name,
            "title": title,
            "publish_at_utc": slot_iso,
            "privacy_status": "private",
            "main_mp4": str(assets['main_mp4']),
            "short_mp4": str(assets['short_mp4']) if assets['short_mp4'] else None,
            "thumbnail": str(assets['thumbnail']) if assets['thumbnail'] else None,
            "tags_count": len(meta.get('tags') or []),
        }
        print(json.dumps(preview, indent=2, ensure_ascii=False))
        return preview

    video_id = upload_video_project(video_name, privacy_status="private", publish_at_iso=slot_iso)
    if not video_id:
        raise RuntimeError(f"YouTube upload failed for {video_name}")

    short_id = None
    if assets['short_mp4']:
        short_dt = _parse_iso_utc(slot_iso) + datetime.timedelta(hours=1)
        short_iso = short_dt.strftime('%Y-%m-%dT%H:%M:%SZ')
        short_id = upload_to_youtube(
            video_path=assets['short_mp4'],
            title=f"{title[:88]} #Shorts",
            description=meta.get('desc') or "",
            tags=(meta.get('tags') or []) + ["shorts"],
            privacy_status="private",
            publish_at_iso=short_iso,
        )

    record = {
        "video_name": video_name,
        "title": title,
        "youtube_id": video_id,
        "short_youtube_id": short_id,
        "publish_at_utc": slot_iso,
        "scheduled_created_at": datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    state['scheduled'] = [s for s in state['scheduled'] if s.get('video_name') != video_name]
    state['scheduled'].append(record)
    save_queue_state(state, queue_path)

    send_discord_preview(video_name, publish_at_utc=slot_iso, critic_scores=critic_scores)
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube 3-day buffer queue & Discord preview manager")
    parser.add_argument("--status", action="store_true", help="Print queue buffer status JSON")
    parser.add_argument("--schedule", metavar="VIDEO_NAME", help="Schedule a rendered video project to next open UTC slot")
    parser.add_argument("--dry-run", action="store_true", help="Validate & preview scheduling without uploading to YouTube")
    parser.add_argument("--notify", metavar="VIDEO_NAME", help="Send preview card to Discord webhook")
    parser.add_argument("--scores-json", default=None, help="Optional JSON dict of critic scores for Discord preview")
    args = parser.parse_args()

    scores = json.loads(args.scores_json) if args.scores_json else None

    if args.status:
        print(json.dumps(get_queue_status(), indent=2, ensure_ascii=False))
        return

    if args.schedule:
        res = schedule_video(args.schedule, dry_run=args.dry_run, critic_scores=scores)
        if not args.dry_run:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if args.notify:
        state = load_queue_state()
        matched = next((s for s in state['scheduled'] if s.get('video_name') == args.notify), {})
        send_discord_preview(args.notify, publish_at_utc=matched.get('publish_at_utc'), critic_scores=scores)
        return

    print(json.dumps(get_queue_status(), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
