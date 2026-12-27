"""
sync_profiles.py — Profile picture management for the video pipeline.

Directory layout
----------------
assets/profile_pictures/
    videos/
        <video_name>/          ← Drop your images here per video
            Zenitsu.jfif
            Rengoku.jfif
        another_video/
            Naruto.png
    global/                    ← Auto-managed. DO NOT edit manually.
        demon_slayer__Zenitsu.jfif
        demon_slayer__Rengoku.jfif
        another_video__Naruto.png
    global_dict.json           ← Auto-managed. Maps video_name -> {char: filename}

Usage
-----
    python -m src.sync_profiles              # sync all video folders
    python -m src.sync_profiles --list       # list registered videos
    python -m src.sync_profiles demon_slayer # sync only one video

This script is called automatically by the pipeline (main.py) before rendering.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import urllib.parse
import urllib.request
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
PROFILE_ROOT  = Path('assets/profile_pictures')
VIDEO_ROOT    = Path('Videos')
GLOBAL_DIR    = PROFILE_ROOT / 'global'
GLOBAL_DICT   = PROFILE_ROOT / 'global_dict.json'

# Separator used to build global filenames: <video_name>__<original_name>
SEP = '__'

# Supported image extensions
IMAGE_EXTS = {'.jpg', '.jpeg', '.jfif', '.png', '.webp', '.gif', '.bmp'}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load_global_dict() -> dict[str, dict[str, str]]:
    """
    Loads global_dict.json.
    Structure: { "video_name": { "CharacterName": "global_filename.jfif" } }
    """
    if GLOBAL_DICT.exists():
        with open(GLOBAL_DICT, encoding='utf-8') as f:
            return json.load(f)
    return {}


def _save_global_dict(d: dict[str, dict[str, str]]) -> None:
    GLOBAL_DICT.parent.mkdir(parents=True, exist_ok=True)
    with open(GLOBAL_DICT, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=2, ensure_ascii=False)


def _character_name(filename: str) -> str:
    """
    Derives the character name from a filename.
    e.g. 'Zenitsu.jfif' -> 'Zenitsu'
         'tanjiro_v2.png' -> 'tanjiro_v2'
    """
    return Path(filename).stem


def global_filename(video_name: str, original: str) -> str:
    """
    Builds the collision-free global filename.
    e.g. ('demon_slayer', 'Zenitsu.jfif') -> 'demon_slayer__Zenitsu.jfif'
    """
    return f"{video_name}{SEP}{original}"


# ── Anime Avatar API Fetchers ──────────────────────────────────────────────────

def _fetch_from_anilist(character_name: str, timeout: int = 8) -> tuple[str, str] | None:
    """
    Queries AniList GraphQL API for a character.
    Returns (image_url, full_name) or None.
    """
    url = "https://graphql.anilist.co"
    query = """
    query ($name: String) {
      Character (search: $name) {
        id
        name {
          full
          userPreferred
        }
        image {
          large
          medium
        }
      }
    }
    """
    payload = json.dumps({
        "query": query,
        "variables": {"name": character_name}
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            char = data.get("data", {}).get("Character")
            if char and char.get("image", {}).get("large"):
                img_url = char["image"]["large"]
                full_name = char.get("name", {}).get("full") or character_name
                return img_url, full_name
    except Exception:
        pass
    return None


def _fetch_from_jikan(character_name: str, timeout: int = 8) -> tuple[str, str] | None:
    """
    Fallback query using Jikan API (MyAnimeList v4 REST API).
    Returns (image_url, full_name) or None.
    """
    quoted = urllib.parse.quote(character_name)
    url = f"https://api.jikan.moe/v4/characters?q={quoted}&limit=1"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            results = data.get("data", [])
            if results:
                char = results[0]
                img_url = char.get("images", {}).get("jpg", {}).get("image_url")
                full_name = char.get("name") or character_name
                if img_url:
                    return img_url, full_name
    except Exception:
        pass
    return None


def fetch_character_avatar(
    character_name: str,
    dest_dir: Path | str | None = None,
    save_path: Path | str | None = None,
    overwrite: bool = False,
    verbose: bool = True
) -> Path | None:
    """
    Searches for an anime character by name and downloads their official avatar image.
    Uses AniList GraphQL API with Jikan API fallback.

    Args:
        character_name: Name of the anime character (e.g. 'Kakashi', 'Zenitsu', 'Sakura').
        dest_dir: Target directory to save the image (e.g. 'Videos/Video 11/Assets/profile_pictures').
        save_path: Exact file path to save the image to (overrides dest_dir).
        overwrite: Whether to overwrite existing image file if present.
        verbose: Print download status messages.

    Returns:
        Path to the downloaded image file, or None if not found/failed.
    """
    clean_name = character_name.strip()
    if not clean_name:
        return None

    # Determine destination filepath
    if save_path is not None:
        target_path = Path(save_path)
    elif dest_dir is not None:
        safe_stem = re.sub(r'[<>:"/\\|?*]', '_', clean_name).strip()
        target_path = Path(dest_dir) / f"{safe_stem}.png"
    else:
        safe_stem = re.sub(r'[<>:"/\\|?*]', '_', clean_name).strip()
        target_path = GLOBAL_DIR / f"{safe_stem}.png"

    if target_path.exists() and not overwrite:
        return target_path

    # Query APIs
    res = _fetch_from_anilist(clean_name)
    if not res:
        res = _fetch_from_jikan(clean_name)

    if not res:
        if verbose:
            print(f"  [API] Could not find anime avatar for '{clean_name}'.")
        return None

    img_url, full_name = res

    # Download image bytes
    try:
        req = urllib.request.Request(
            img_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            img_bytes = resp.read()

        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, 'wb') as f:
            f.write(img_bytes)

        if verbose:
            print(f"  [AUTO-AVATAR] Downloaded '{full_name}' -> {target_path} ({len(img_bytes):,} bytes)")
        return target_path
    except Exception as e:
        if verbose:
            print(f"  [AUTO-AVATAR] Error saving '{clean_name}' from {img_url}: {e}")
        return None


def _clean_name(s: str) -> str:
    """Removes special characters/emojis and returns lowercase alphanumeric string."""
    return re.sub(r'[^a-zA-Z0-9\s]', '', s).strip().lower()


def match_character_name(query: str, candidate: str) -> bool:
    """
    Matches character names taking case-insensitivity, emojis, and aliases into account.
    e.g. 'Gojo' matches 'Gojo Satoru💖', 'Yuji' matches 'yuji', 'Sukuna' matches 'sukuna'.
    """
    q = _clean_name(query)
    c = _clean_name(candidate)
    if not q or not c:
        return False
    if q == c:
        return True
    # Word subset match: e.g. "gojo" matches "gojo satoru" or "johan" matches "johan seong lookism"
    q_words = set(q.split())
    c_words = set(c.split())
    if q_words and c_words:
        if q_words.issubset(c_words) or c_words.issubset(q_words):
            return True
    return False


def find_existing_avatar(character_name: str, video_name: str | None = None) -> Path | None:
    """
    Finds an existing avatar image file for a character across:
    1. Video's local Assets/profile_pictures/ folder
    2. Video's local profile_pic_dict.json
    3. Global pool dictionary (global_dict.json) across all registered videos
    4. Global profile_pictures/global/ folder directly on disk

    Performs case-insensitive and emoji/alias tolerant matching.
    Returns Path to existing image file on disk, or None.
    """
    clean_query = character_name.strip()
    if not clean_query:
        return None

    # 1. Check local video directory if video_name given
    if video_name:
        video_dir = VIDEO_ROOT / video_name / 'Assets' / 'profile_pictures'
        if video_dir.is_dir():
            # Exact stem match
            for ext in IMAGE_EXTS:
                exact_p = video_dir / f"{clean_query}{ext}"
                if exact_p.is_file():
                    return exact_p
            # Case-insensitive / fuzzy match
            for p in video_dir.iterdir():
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    if match_character_name(clean_query, p.stem):
                        return p

        # Check local profile_pic_dict.json
        local_dict = video_dir / 'profile_pic_dict.json'
        if local_dict.exists():
            try:
                with open(local_dict, encoding='utf-8') as f:
                    lmap = json.load(f)
                for char_k, target_file in lmap.items():
                    if match_character_name(clean_query, char_k):
                        if target_file.startswith('global/') or target_file.startswith('global\\'):
                            p = PROFILE_ROOT / target_file
                        else:
                            p = video_dir / target_file
                        if p.is_file():
                            return p
            except Exception:
                pass

    # 2. Check global dictionary across all registered videos
    gd = _load_global_dict()
    if video_name and video_name in gd:
        for char_k, filename in gd[video_name].items():
            if match_character_name(clean_query, char_k):
                p = GLOBAL_DIR / filename
                if p.is_file():
                    return p

    for vname, mapping in gd.items():
        if vname == video_name:
            continue
        for char_k, filename in mapping.items():
            if match_character_name(clean_query, char_k):
                p = GLOBAL_DIR / filename
                if p.is_file():
                    return p

    # 3. Direct scan of global folder files
    if GLOBAL_DIR.is_dir():
        for p in GLOBAL_DIR.iterdir():
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                stem = p.stem
                if SEP in stem:
                    stem = stem.split(SEP, 1)[1]
                if match_character_name(clean_query, stem):
                    return p

    return None


def auto_fetch_missing_characters(
    characters: list[str] | set[str],
    video_name: str | None = None,
    dest_dir: Path | str | None = None,
    verbose: bool = True
) -> list[str]:
    """
    Checks if characters have profile pictures. For any missing characters,
    queries the anime character API, downloads their avatar, and syncs the video folder.

    Args:
        characters: Collection of character names.
        video_name: Optional video project name (e.g. 'Video 11').
        dest_dir: Optional custom destination directory for images.
        verbose: Print status logs.

    Returns:
        List of character names whose avatars were newly downloaded.
    """
    if not characters:
        return []

    # Determine destination folder
    if dest_dir is not None:
        target_dir = Path(dest_dir)
    elif video_name:
        target_dir = VIDEO_ROOT / video_name / 'Assets' / 'profile_pictures'
    else:
        target_dir = GLOBAL_DIR

    target_dir.mkdir(parents=True, exist_ok=True)
    newly_fetched: list[str] = []

    for char_name in sorted(set(characters)):
        clean_name = char_name.strip()
        if not clean_name:
            continue
        # Skip special tags / placeholders
        if clean_name.lower() in {'narrator', 'system', 'unknown'}:
            continue

        # Check if already exists anywhere (local or global pool)
        existing = find_existing_avatar(clean_name, video_name=video_name)
        if existing and existing.is_file():
            continue

        # Character is missing avatar -> fetch via API
        if verbose:
            print(f"  [AUTO-AVATAR] Fetching avatar for '{clean_name}'...")
        saved_file = fetch_character_avatar(clean_name, dest_dir=target_dir, verbose=verbose)
        if saved_file and saved_file.is_file():
            newly_fetched.append(clean_name)

    # If new avatars were fetched and video_name is specified, sync the video
    if newly_fetched and video_name:
        gd = _load_global_dict()
        sync_video(video_name, gd, verbose=False)
        _save_global_dict(gd)

    return newly_fetched


# ── Core sync logic ────────────────────────────────────────────────────────────

def sync_video(
    video_name: str,
    global_dict: dict[str, dict[str, str]],
    *,
    verbose: bool = True,
    auto_fetch_chars: list[str] | set[str] | None = None
) -> int:
    """
    Syncs a single video folder into the global pool.
    Returns the number of images copied/updated.
    """
    video_dir = VIDEO_ROOT / video_name / 'Assets' / 'profile_pictures'
    video_dir.mkdir(parents=True, exist_ok=True)

    # Optional pre-fetch for missing characters
    if auto_fetch_chars:
        auto_fetch_missing_characters(auto_fetch_chars, video_name=video_name, verbose=verbose)

    GLOBAL_DIR.mkdir(parents=True, exist_ok=True)

    # Build the mapping for this video
    video_mapping: dict[str, str] = {}   # char_name -> global_filename

    local_dict_path = video_dir / 'profile_pic_dict.json'
    local_mapping: dict[str, str] = {}
    if local_dict_path.exists():
        try:
            with open(local_dict_path, encoding='utf-8') as f:
                local_mapping = json.load(f)
        except Exception:
            local_mapping = {}

    copied = 0

    for img_path in sorted(video_dir.iterdir()):
        if img_path.suffix.lower() not in IMAGE_EXTS:
            continue

        dest_name = global_filename(video_name, img_path.name)
        dest_path = GLOBAL_DIR / dest_name
        char_name = _character_name(img_path.name)

        # Copy only if source is newer or dest doesn't exist
        needs_copy = (
            not dest_path.exists()
            or img_path.stat().st_mtime > dest_path.stat().st_mtime
        )
        if needs_copy:
            shutil.copy2(img_path, dest_path)
            if verbose:
                print(f'  [SYNC] {img_path.name}  ->  global/{dest_name}')
            copied += 1
        else:
            if verbose:
                print(f'  [OK]   {img_path.name}  (up to date)')

        video_mapping[char_name] = dest_name
        if char_name not in local_mapping:
            local_mapping[char_name] = img_path.name

    global_dict[video_name] = video_mapping

    # Save local dictionary
    with open(local_dict_path, 'w', encoding='utf-8') as f:
        json.dump(local_mapping, f, indent=2, ensure_ascii=False)

    if verbose:
        print(f'  [{video_name}] {len(video_mapping)} character(s) registered (local map saved).')
    return copied


def sync_all(*, verbose: bool = True) -> dict[str, dict[str, str]]:
    """Syncs every video folder found under VIDEO_ROOT."""
    if not VIDEO_ROOT.is_dir():
        print(f'[INFO] No video folders yet. Create subfolders under: {VIDEO_ROOT}')
        VIDEO_ROOT.mkdir(parents=True, exist_ok=True)
        return {}

    global_dict = _load_global_dict()
    total_copied = 0

    video_names = sorted(d.name for d in VIDEO_ROOT.iterdir() if d.is_dir())
    if not video_names:
        print('[INFO] No video subfolders found.')
        return global_dict

    print(f'\n[SYNC] Found {len(video_names)} video folder(s): {", ".join(video_names)}\n')
    for vname in video_names:
        total_copied += sync_video(vname, global_dict, verbose=verbose)

    _save_global_dict(global_dict)
    print(f'\n[SYNC] Done. {total_copied} file(s) updated. global_dict.json saved.')
    _check_collisions(global_dict)
    return global_dict


def _check_collisions(global_dict: dict[str, dict[str, str]]) -> None:
    """Warns if the same character name appears in multiple videos."""
    char_to_videos: dict[str, list[str]] = {}
    for vname, mapping in global_dict.items():
        for char in mapping:
            char_to_videos.setdefault(char, []).append(vname)

    collisions = {c: vs for c, vs in char_to_videos.items() if len(vs) > 1}
    if collisions:
        print('\n[WARN] Character name collisions detected (same name in multiple videos):')
        for char, videos in collisions.items():
            print(f'  "{char}" appears in: {", ".join(videos)}')
        print('  -> This is fine! Each video uses its own scoped images.\n')
    else:
        print('[OK] No character name collisions across videos.\n')


# ── Per-video dict helper (used by generate_chat.py) ──────────────────────────

def get_video_pic_dict(video_name: str) -> dict[str, str]:
    """
    Returns { character_name: global_filename } for a specific video.
    This is what generate_chat.py uses to look up profile pictures.

    If video_name is None or not found, returns an empty dict (fallback avatars).
    """
    if not video_name:
        return {}
    global_dict = _load_global_dict()
    return global_dict.get(video_name, {})


def get_global_pic_path(global_filename_: str) -> Path:
    """Returns the absolute Path to a file in the global pool."""
    return GLOBAL_DIR / global_filename_


# ── Migration helper ───────────────────────────────────────────────────────────

def migrate_flat_folder(video_name: str) -> None:
    """
    One-time migration: moves images from the old flat profile_pictures/ root
    into a video subfolder so they participate in the new system.

    Usage:
        python -m src.sync_profiles --migrate <video_name>
    """
    dest_dir = VIDEO_ROOT / video_name / 'Assets' / 'profile_pictures'
    dest_dir.mkdir(parents=True, exist_ok=True)

    moved = 0
    for img_path in sorted(PROFILE_ROOT.iterdir()):
        if img_path.is_file() and img_path.suffix.lower() in IMAGE_EXTS:
            dest = dest_dir / img_path.name
            if not dest.exists():
                shutil.move(str(img_path), str(dest))
                print(f'  [MIGRATE] {img_path.name}  ->  videos/{video_name}/{img_path.name}')
                moved += 1
            else:
                print(f'  [SKIP] {img_path.name} already exists in target.')

    print(f'\n[MIGRATE] {moved} file(s) moved to videos/{video_name}/.')
    print(f'Now run: python -m src.sync_profiles {video_name}')


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description='Profile picture sync & auto-fetch tool for the video pipeline.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.sync_profiles                     Sync ALL video folders
  python -m src.sync_profiles "Video 11"          Sync only "Video 11"
  python -m src.sync_profiles --fetch "Gojo" --video "Video 11"
                                                  Download Gojo's avatar into Video 11
  python -m src.sync_profiles --fetch-script script.txt --video "Video 11"
                                                  Auto-fetch all missing characters in script
  python -m src.sync_profiles --list              List registered videos + characters
        """
    )
    parser.add_argument('video_pos', nargs='?', help='Video folder name to sync (positional)')
    parser.add_argument('--video', metavar='VIDEO_NAME', help='Video folder name to target')
    parser.add_argument('--list',    action='store_true', help='List all registered videos and characters')
    parser.add_argument('--migrate', metavar='VIDEO_NAME', help='Migrate old flat profile_pictures/ into a video folder')
    parser.add_argument('--fetch', metavar='CHARACTER_NAME', help='Search and download an anime character avatar by name')
    parser.add_argument('--fetch-script', metavar='SCRIPT_FILE', help='Extract characters from a script file and auto-fetch their avatars')
    args = parser.parse_args()

    target_video = args.video or args.video_pos

    if args.list:
        gd = _load_global_dict()
        if not gd:
            print('No videos registered yet. Run sync first.')
            return
        for vname, mapping in sorted(gd.items()):
            chars = ', '.join(sorted(mapping.keys()))
            print(f'  [{vname}]  {len(mapping)} chars: {chars}')
        return

    if args.migrate:
        migrate_flat_folder(args.migrate)
        return

    if args.fetch:
        dest = (VIDEO_ROOT / target_video / 'Assets' / 'profile_pictures') if target_video else GLOBAL_DIR
        print(f"Fetching avatar for '{args.fetch}'...")
        saved = fetch_character_avatar(args.fetch, dest_dir=dest, verbose=True)
        if saved and target_video:
            gd = _load_global_dict()
            sync_video(target_video, gd)
            _save_global_dict(gd)
        return

    if args.fetch_script:
        from src.parse_script import parse_script
        parsed = parse_script(Path(args.fetch_script))
        chars = {p.character for p in parsed if p.character}
        print(f"Found {len(chars)} character(s) in script: {', '.join(sorted(chars))}")
        newly = auto_fetch_missing_characters(chars, video_name=target_video, verbose=True)
        print(f"Auto-fetch complete. {len(newly)} new avatar(s) downloaded.")
        return

    if target_video:
        gd = _load_global_dict()
        sync_video(target_video, gd)
        _save_global_dict(gd)
        _check_collisions(gd)
    else:
        sync_all()


if __name__ == '__main__':
    main()
