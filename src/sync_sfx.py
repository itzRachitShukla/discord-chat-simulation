"""
sync_sfx.py — Sound effect management & automated Myinstants SFX API fetcher.
Enables the AI Assistant to use literally any meme/sound effect by name.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

SFX_ROOT   = Path('assets/sfx')
GLOBAL_SFX = SFX_ROOT / 'global'
VIDEO_ROOT = Path('Videos')


def clean_sfx_query(filename: str) -> str:
    """
    Cleans a sound filename into a searchable query string.
    e.g. 'metal_pipe.mp3' -> 'metal pipe'
         'anime-wow.wav'  -> 'anime wow'
    """
    stem = Path(filename).stem
    cleaned = re.sub(r'[_\-]+', ' ', stem).strip()
    return cleaned


def fetch_sfx(sfx_name: str, dest_dir: Path | str | None = None, verbose: bool = True) -> Path | None:
    """
    Searches Myinstants API for a sound effect and downloads the MP3 file.

    Args:
        sfx_name: Sound filename or search term (e.g. 'metal_pipe.mp3', 'anime_wow', 'slap').
        dest_dir: Target directory to save the audio file.
        verbose: Whether to log download events.

    Returns:
        Path to the downloaded sound file on disk, or None if not found.
    """
    clean_stem = Path(sfx_name).stem
    clean_filename = f"{clean_stem}.mp3"

    target_dir = Path(dest_dir) if dest_dir else GLOBAL_SFX
    target_path = target_dir / clean_filename

    if target_path.exists():
        return target_path

    query = clean_sfx_query(sfx_name)
    url = f"https://www.myinstants.com/api/v1/instants/?name={urllib.parse.quote(query)}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    )

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            results = data.get('results', [])
            if results:
                sound_url = results[0].get('sound')
                if sound_url:
                    target_dir.mkdir(parents=True, exist_ok=True)
                    audio_req = urllib.request.Request(
                        sound_url,
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                    )
                    with urllib.request.urlopen(audio_req, timeout=10) as a_resp:
                        target_path.write_bytes(a_resp.read())
                    if verbose:
                        print(f"  [AUTO-SFX] Downloaded '{query}' -> {target_path} ({target_path.stat().st_size:,} bytes)")
                    return target_path
    except Exception as e:
        if verbose:
            print(f"  [AUTO-SFX] Error downloading sound '{query}': {e}")
    return None


def auto_fetch_missing_sfx(
    sfx_names: list[str] | set[str],
    video_name: str | None = None,
    verbose: bool = True
) -> list[str]:
    """
    Checks all sound effects in a list. For any missing sounds, queries the SFX API
    and saves them directly into the video project's Assets/sfx/ folder.
    """
    if not sfx_names:
        return []

    target_dir = (VIDEO_ROOT / video_name / 'Assets' / 'sfx') if video_name else GLOBAL_SFX
    target_dir.mkdir(parents=True, exist_ok=True)

    downloaded = []
    for sfx in sorted(set(sfx_names)):
        if not sfx or not sfx.strip():
            continue
        clean_sfx = sfx.strip()

        # Check if already exists in local or global
        local_p = target_dir / clean_sfx
        global_p = GLOBAL_SFX / clean_sfx
        if local_p.exists() or global_p.exists():
            continue

        saved = fetch_sfx(clean_sfx, dest_dir=target_dir, verbose=verbose)
        if saved and saved.exists():
            downloaded.append(clean_sfx)

    return downloaded


SFX_ALIASES: dict[str, str] = {
    'discord_ping': 'message.mp3',
    'discord_ping.mp3': 'message.mp3',
    'discord_msg': 'message.mp3',
    'discord_msg.mp3': 'message.mp3',
    'ping': 'message.mp3',
    'ping.mp3': 'message.mp3',
    'notification': 'message.mp3',
    'notification.mp3': 'message.mp3',
    'vine_boom': 'boom.mp3',
    'vine_boom.mp3': 'boom.mp3',
    'error': 'windows-crash.mp3',
    'error.mp3': 'windows-crash.mp3',
    'crash': 'windows-crash.mp3',
    'crash.mp3': 'windows-crash.mp3',
    'jojo_menacing': 'menacing.mp3',
    'jojo_menacing.mp3': 'menacing.mp3',
    'rizz': 'the-weeknd-rizzz.mp3',
    'rizz.mp3': 'the-weeknd-rizzz.mp3',
    'the-weeknd-rizzz': 'the-weeknd-rizzz.mp3',
    'the-weeknd-rizzz.mp3': 'the-weeknd-rizzz.mp3',
}


def resolve_sfx_path(filename: str, video_name: str | None = None) -> Path:
    """
    Resolves the exact file path to a sound effect.
    Checks:
    1. Alias table resolution
    2. Video's local Assets/sfx/ folder
    3. Global assets/sfx/global/ folder
    4. Dynamic on-the-fly fetch from Myinstants API
    5. Guaranteed fallback to default Discord message ping (message.mp3)
    """
    if not filename:
        return GLOBAL_SFX / 'message.mp3'

    clean_name = filename.strip()
    target_name = SFX_ALIASES.get(clean_name.lower(), clean_name)
    if not target_name.endswith('.mp3') and not target_name.endswith('.wav'):
        target_name = f"{target_name}.mp3"

    # 1. Check local video folder
    if video_name:
        p_local = VIDEO_ROOT / video_name / 'Assets' / 'sfx' / target_name
        if p_local.exists():
            return p_local
        # also check raw filename
        p_local_raw = VIDEO_ROOT / video_name / 'Assets' / 'sfx' / clean_name
        if p_local_raw.exists():
            return p_local_raw

    # 2. Check global folder
    p_global = GLOBAL_SFX / target_name
    if p_global.exists():
        return p_global
    p_global_raw = GLOBAL_SFX / clean_name
    if p_global_raw.exists():
        return p_global_raw

    # 3. Dynamic fetch via API (with timeout guard)
    target_dir = (VIDEO_ROOT / video_name / 'Assets' / 'sfx') if video_name else GLOBAL_SFX
    try:
        fetched = fetch_sfx(clean_name, dest_dir=target_dir, verbose=False)
        if fetched and fetched.exists():
            return fetched
    except Exception:
        pass

    # 4. Fallback to default Discord message sound or boom
    default_ping = GLOBAL_SFX / 'message.mp3'
    if default_ping.exists():
        return default_ping

    return GLOBAL_SFX / 'message.mp3'
