"""
comedy_memory.py
----------------
Local self-improving comedy playbook stored at data/comedy_playbook.json.
Tracks recent topics, golden script references, banned cliches, and learned rules.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
from typing import Optional

PLAYBOOK_PATH = Path('data/comedy_playbook.json')
MAX_RECENT_TOPICS = 30
MAX_GOLDEN_SCRIPTS = 15

DEFAULT_PLAYBOOK = {
    "recent_topics": [],
    "golden_scripts": [],
    "banned_cliches": [
        "bro is cooked",
        "ain't no way",
        "aint no way",
        "welcome to the server",
        "hey guys",
        "i must admit",
        "little did they know",
        "let's just say",
        "allow me to explain",
        "to be honest with you",
    ],
    "learned_rules": [
        "Start mid-conflict on Line 1 with zero greetings.",
        "Preserve exact canon character voices instead of generic Gen-Z slang.",
        "Space zooms at least 4 lines apart and never stack boom.mp3 consecutively.",
        "Reward real fans with a lore-accurate twist before the snap ending.",
    ],
}


def load_playbook(path: Path = PLAYBOOK_PATH) -> dict:
    """Loads comedy_playbook.json, initializing defaults if missing."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        save_playbook(DEFAULT_PLAYBOOK, path)
        return json.loads(json.dumps(DEFAULT_PLAYBOOK))
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        data = json.loads(json.dumps(DEFAULT_PLAYBOOK))

    for key, val in DEFAULT_PLAYBOOK.items():
        if key not in data or not isinstance(data[key], list):
            data[key] = list(val)
    return data


def save_playbook(data: dict, path: Path = PLAYBOOK_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')


def record_topic(
    video_name: str,
    anime: str,
    premise: str,
    comedy_engine: str,
    path: Path = PLAYBOOK_PATH,
) -> dict:
    """Records a produced video topic into recent_topics (capped at 30)."""
    pb = load_playbook(path)
    entry = {
        "video_name": video_name,
        "anime": anime,
        "premise": premise,
        "comedy_engine": comedy_engine,
        "score": None,
        "date": datetime.date.today().isoformat(),
    }
    pb["recent_topics"] = [t for t in pb["recent_topics"] if t.get("video_name") != video_name]
    pb["recent_topics"].append(entry)
    pb["recent_topics"] = pb["recent_topics"][-MAX_RECENT_TOPICS:]
    save_playbook(pb, path)
    return entry


def rate_video(
    video_name: str,
    score: float,
    note: str = "",
    ban: Optional[str] = None,
    anime: Optional[str] = None,
    premise: Optional[str] = None,
    comedy_engine: Optional[str] = None,
    path: Path = PLAYBOOK_PATH,
) -> dict:
    """
    Rates a video (1-10), optionally bans a cliche, logs learned rules,
    and promotes >= 8.0 winners into golden_scripts.
    """
    pb = load_playbook(path)
    score_val = max(1.0, min(10.0, float(score)))

    matched = None
    for t in pb["recent_topics"]:
        if t.get("video_name", "").lower() == video_name.lower():
            matched = t
            break

    if matched is None:
        matched = {
            "video_name": video_name,
            "anime": anime or "Unknown",
            "premise": premise or video_name,
            "comedy_engine": comedy_engine or "UNKNOWN",
            "score": score_val,
            "date": datetime.date.today().isoformat(),
        }
        pb["recent_topics"].append(matched)
        pb["recent_topics"] = pb["recent_topics"][-MAX_RECENT_TOPICS:]
    else:
        matched["score"] = score_val
        if anime:
            matched["anime"] = anime
        if premise:
            matched["premise"] = premise
        if comedy_engine:
            matched["comedy_engine"] = comedy_engine

    if note and note.strip():
        matched["note"] = note.strip()
        if note.strip() not in pb["learned_rules"]:
            pb["learned_rules"].append(note.strip())

    if ban and ban.strip():
        ban_clean = ban.strip().lower()
        if ban_clean not in [b.lower() for b in pb["banned_cliches"]]:
            pb["banned_cliches"].append(ban_clean)

    # Promote top-rated videos into golden_scripts
    if score_val >= 8.0:
        script_path = Path('Videos') / video_name / 'Assets' / 'scripts' / 'script.txt'
        excerpt = ""
        if script_path.exists():
            lines = [ln.strip() for ln in script_path.read_text(encoding='utf-8').splitlines() if ln.strip() and not ln.strip().startswith('#')]
            excerpt = "\n".join(lines[:10])
        pb["golden_scripts"] = [g for g in pb["golden_scripts"] if g.get("video_name") != video_name]
        pb["golden_scripts"].append({
            "video_name": video_name,
            "score": score_val,
            "note": note.strip() if note else "",
            "script_path": str(script_path),
            "excerpt": excerpt,
        })
        pb["golden_scripts"] = sorted(
            pb["golden_scripts"], key=lambda x: x.get("score", 0), reverse=True
        )[:MAX_GOLDEN_SCRIPTS]

    save_playbook(pb, path)
    return pb


def get_playbook_summary(path: Path = PLAYBOOK_PATH) -> dict:
    """Returns a compact JSON-serializable summary for Antigravity to read."""
    pb = load_playbook(path)
    return {
        "recent_topics_count": len(pb["recent_topics"]),
        "recent_topics": pb["recent_topics"][-30:],
        "banned_cliches": pb["banned_cliches"],
        "learned_rules": pb["learned_rules"],
        "golden_scripts": [
            {
                "video_name": g.get("video_name"),
                "score": g.get("score"),
                "note": g.get("note"),
                "script_path": g.get("script_path"),
                "excerpt": g.get("excerpt", "")[:350],
            }
            for g in pb["golden_scripts"][:5]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Comedy Playbook memory manager")
    parser.add_argument("--summary", action="store_true", help="Print compact playbook JSON summary")
    parser.add_argument("--record-topic", nargs=4, metavar=("VIDEO", "ANIME", "PREMISE", "ENGINE"), help="Record a new video topic")
    parser.add_argument("--rate", metavar="VIDEO_NAME", help="Rate a video project (1-10)")
    parser.add_argument("--score", type=float, default=8.0, help="Rating score 1-10")
    parser.add_argument("--note", default="", help="What worked or flopped")
    parser.add_argument("--ban", default=None, help="Optional cliche phrase to ban")
    args = parser.parse_args()

    if args.record_topic:
        v, a, p, e = args.record_topic
        res = record_topic(v, a, p, e)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if args.rate:
        res = rate_video(args.rate, score=args.score, note=args.note, ban=args.ban)
        print(json.dumps({"status": "updated", "video": args.rate, "score": args.score, "recent_topics": len(res["recent_topics"])}, indent=2))
        return

    print(json.dumps(get_playbook_summary(), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
