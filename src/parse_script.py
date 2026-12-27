"""
parse_script.py
---------------
Parses the raw dialogue script, extracts custom tags, computes frame durations,
and writes timeline.json.

Supported tags (case-insensitive, all optional per line):
    [SFX: filename.mp3]                          - plays an audio file at this frame's timestamp
    [ZOOM: CharacterName]                        - applies a zoom-in effect on that character's avatar
    [IMAGE: filename.jpg]                        - inserts a standalone image clip (not a chat frame)
    [SHAKE: CharacterName]                       - applies a camera shake to this frame
    [CUT-ZOOM: word]                             - zooms precisely into the bounding region of a specific word
    [SMALL-TRANSITION]                           - subtle zoom-in that keeps the profile picture visible
    [BIG-TRANSITION]                             - full dramatic zoom transition (more aggressive than ZOOM)
    [BLINK]                                      - inserts a 0.75s blank black screen AFTER this frame
    [NO-SFX]                                     - suppresses the default Discord notification sound on this frame
    [PLAY: file FROM: ss# TO: ss#]               - plays audio spanning multiple screenshots (frames)
    [PLAY: file FROM: ss# TO: ss# START: t]      - same, but start reading from t seconds into the audio file
    [EFFECT: name]                               - overlays a visual effect on this frame (full duration)
    [EFFECT: name START: t]                      - same, but the effect kicks in t seconds into the frame
    [EFFECT: name START: t DURATION: d]          - effect starts at t seconds, lasts for d seconds
    [SLOW-ZOOM]                                  - smooth animated Ken Burns zoom over the frame duration
    [FADE-IN]                                    - frame fades in from black over 0.6s
    [FADE-OUT]                                   - frame fades to black over 0.6s at the end
    [HOLD: N]                                    - overrides auto-calculated duration to exactly N seconds

Script format example:
    Gojo: SMASH!!! 😍 [SFX: boom.mp3] [ZOOM: Gojo]
    Naruto: bro what 💀
    # This is a comment (ignored)
    [IMAGE: cactus.jpg]   <- standalone image insert (2 seconds by default)
    Beluga: whoa [CUT-ZOOM: whoa] [BLINK]
    Beluga: something subtle  [SMALL-TRANSITION]
    Pablo: GOODBYE  [BIG-TRANSITION]  [NO-SFX]
    [PLAY: epic_ost.mp3 FROM: ss3 TO: ss7]
    [PLAY: suspense.mp3 FROM: ss1 TO: ss4 START: 5.0]
    Hecker: I'm in.  [EFFECT: glitch]
    Naruto: BELIEVE IT  [EFFECT: fire START: 0.5 DURATION: 2.0]
    Itachi: Suffer.  [SLOW-ZOOM] [FADE-OUT]
    [IMAGE: reveal.jpg] [HOLD: 5] [FADE-IN]
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
from src.config import CONFIG


# ──────────────────────────── Data structures ────────────────────────────────

@dataclass
class ParsedLine:
    """Represents one parsed dialogue turn or image insert."""
    frame_type: str          # "chat" | "image" | "sfx_only" | "play_span"
    character: Optional[str] = None
    text: Optional[str] = None
    image_file: Optional[str] = None   # for IMAGE frames
    sfx: Optional[str] = None
    zoom: Optional[str] = None
    shake: Optional[str] = None
    cut_zoom: Optional[str] = None         # word to zoom into precisely
    small_transition: bool = False         # subtle zoom keeping avatar visible
    big_transition: bool = False           # full dramatic zoom
    blink: bool = False                    # insert 0.75s black frame after this one
    no_sfx: bool = False                   # suppress default Discord notification sound
    slow_zoom: bool = False                # smooth animated Ken Burns zoom over duration
    fade_in: bool = False                  # fade from black at start of frame
    fade_out: bool = False                 # fade to black at end of frame
    duration: float = 3.0
    # ── Spanned audio (PLAY tag) ───────────────────────────────────────────────
    play_file: Optional[str] = None        # audio filename, e.g. "epic_ost.mp3"
    play_from_ss: Optional[int] = None     # 1-based screenshot index (inclusive start)
    play_to_ss: Optional[int] = None       # 1-based screenshot index (inclusive end)
    play_for_count: Optional[int] = None   # number of frames to span (relative syntax)
    play_start: float = 0.0               # offset into the audio file in seconds
    play_end: Optional[float] = None      # audio clipping end-point
    # ── Visual effect overlay (EFFECT tag) ────────────────────────────────────
    effect: Optional[str] = None           # effect name, e.g. "fire", "glitch", "flash"
    effect_start: float = 0.0             # seconds into the frame when effect begins
    effect_duration: Optional[float] = None  # how long effect plays; None = rest of frame
    # ── Phase 1 UI Polish directives ──────────────────────────────────────────
    channel_name: Optional[str] = None     # [CHANNEL: #name] or [DM: Character]
    is_dm: bool = False
    role_char: Optional[str] = None        # [ROLE: Char | #HEX | BadgeText]
    role_color: Optional[str] = None
    role_badge: Optional[str] = None
    time_override: Optional[str] = None    # [TIME: 4:02 AM]
    # ── Phase 2 Discord UI comedy mechanics ───────────────────────────────────
    typing_char: Optional[str] = None      # [TYPING: Char FOR: N]
    typing_duration: float = 1.6
    edit_text: Optional[str] = None        # [EDIT: new text]
    is_delete: bool = False                # [DELETE]
    reply_char: Optional[str] = None       # [REPLY: Char | optional snippet]
    reply_snippet: Optional[str] = None
    reactions: Optional[list] = None       # [REACT: 💀=47, 🤡=129] -> [{"emoji": "💀", "count": "47"}]
    system_text: Optional[str] = None      # [SYSTEM: text]
    attach_file: Optional[str] = None      # [ATTACH: file_path]
    vc_members: Optional[list] = None      # [VC-JOIN: C1, C2 | SPEAKING: C1 | MUTED: C2]
    vc_speaking: Optional[list] = None
    vc_muted: Optional[list] = None


@dataclass
class TimelineEntry:
    filename: str
    duration: float
    sfx: Optional[str] = None
    zoom: Optional[str] = None
    shake: Optional[str] = None
    cut_zoom: Optional[str] = None
    small_transition: bool = False
    big_transition: bool = False
    blink: bool = False
    no_sfx: bool = False
    slow_zoom: bool = False
    fade_in: bool = False
    fade_out: bool = False
    frame_type: str = "chat"
    image_source: Optional[str] = None
    # Word coordinate map: {word: (x, y, w, h)} injected by generate_chat
    word_coords: Optional[dict] = None
    # Bounding box of newest message [x, y, w, h] in canvas_width space for smart zoom anchoring
    latest_msg_bbox: Optional[list[int]] = None
    # Original canvas width (px) the word_coords were measured in — used by
    # build_video to scale CUT-ZOOM coords into letterboxed clip space.
    canvas_width: int = 1777
    # ── Spanned audio (PLAY tag) ────────────────────────────────────────────────
    # Stored on EVERY entry in the span so build_video can resolve timestamps.
    # play_spans is a list of dicts: [{file, from_ss, to_ss, start_offset}]
    play_spans: Optional[list] = None
    # ── Visual effect overlay (EFFECT tag) ─────────────────────────────────────
    effect: Optional[str] = None           # effect name, e.g. "fire", "glitch"
    effect_start: float = 0.0             # seconds into the frame the effect begins
    effect_duration: Optional[float] = None  # seconds the effect plays; None = rest of frame
    # ── Phase 2 animation metadata ────────────────────────────────────────────
    typing_char: Optional[str] = None
    typing_bar_y: Optional[int] = None


# ──────────────────────────── Tag regex patterns ──────────────────────────────

_SFX_RE              = re.compile(r'\[SFX:\s*([^\]]+)\]',         re.IGNORECASE)
_ZOOM_RE             = re.compile(r'\[ZOOM:\s*([^\]]+)\]',        re.IGNORECASE)
_SHAKE_RE            = re.compile(r'\[SHAKE:\s*([^\]]+)\]',       re.IGNORECASE)
_IMAGE_RE            = re.compile(r'^\[IMAGE:\s*([^\]]+)\]',      re.IGNORECASE)
_CUT_ZOOM_RE         = re.compile(r'\[CUT-ZOOM:\s*([^\]]+)\]',    re.IGNORECASE)
_SMALL_TRANS_RE      = re.compile(r'\[SMALL-TRANSITION\]',        re.IGNORECASE)
_BIG_TRANS_RE        = re.compile(r'\[BIG-TRANSITION\]',          re.IGNORECASE)
_BLINK_RE            = re.compile(r'\[BLINK\]',                   re.IGNORECASE)
_NO_SFX_RE           = re.compile(r'\[NO-SFX\]',                  re.IGNORECASE)
_SLOW_ZOOM_RE        = re.compile(r'\[SLOW-ZOOM\]',               re.IGNORECASE)
_FADE_IN_RE          = re.compile(r'\[FADE-IN\]',                 re.IGNORECASE)
_FADE_OUT_RE         = re.compile(r'\[FADE-OUT\]',                re.IGNORECASE)
_HOLD_RE             = re.compile(r'\[HOLD:\s*([\d.]+)\]',         re.IGNORECASE)
_CHANNEL_RE          = re.compile(r'\[CHANNEL:\s*([^\]]+)\]',     re.IGNORECASE)
_DM_RE               = re.compile(r'\[DM:\s*([^\]]+)\]',          re.IGNORECASE)
_ROLE_RE             = re.compile(r'\[ROLE:\s*([^\]]+)\]',        re.IGNORECASE)
_TIME_RE             = re.compile(r'\[TIME:\s*([^\]]+)\]',        re.IGNORECASE)
_TYPING_RE           = re.compile(r'\[TYPING:\s*([^\]|]+?)(?:\s+FOR:\s*([\d.]+))?\]', re.IGNORECASE)
_EDIT_RE             = re.compile(r'\[EDIT:\s*([^\]]+)\]',        re.IGNORECASE)
_DELETE_RE           = re.compile(r'\[DELETE\]',                  re.IGNORECASE)
_REPLY_RE            = re.compile(r'\[REPLY:\s*([^\]]+)\]',       re.IGNORECASE)
_REACT_RE            = re.compile(r'\[REACT:\s*([^\]]+)\]',       re.IGNORECASE)
_SYSTEM_RE           = re.compile(r'\[SYSTEM:\s*([^\]]+)\]',      re.IGNORECASE)
_ATTACH_RE           = re.compile(r'\[ATTACH:\s*([^\]]+)\]',      re.IGNORECASE)
_VC_JOIN_RE          = re.compile(r'\[VC-JOIN:\s*([^\]]+)\]',     re.IGNORECASE)

# [EFFECT: name] or [EFFECT: name START: t] or [EFFECT: name START: t DURATION: d]
# name   : effect identifier (fire, glitch, flash, vignette, rain, or a .gif filename)
# START  : seconds into the frame before the effect begins (default 0)
# DURATION: how many seconds the effect plays (default = rest of frame from START)
_EFFECT_RE = re.compile(
    r'\[EFFECT:\s*([\w.\-]+)(?:\s+START:\s*([\d.]+))?(?:\s+DURATION:\s*([\d.]+))?\]',
    re.IGNORECASE,
)

# [PLAY: file ...] where ... can be FOR: N, START: T, END: T in any order
_PLAY_RE = re.compile(
    r'\[PLAY:\s*(?P<file>[^\]\s]+)(?P<mods>[^\]]*)\]',
    re.IGNORECASE,
)

# Individual modifiers (order-independent)
_MOD_FOR_RE   = re.compile(r'FOR:\s*(\d+)',       re.IGNORECASE)
_MOD_START_RE = re.compile(r'START:\s*([\d.]+)',   re.IGNORECASE)
_MOD_END_RE   = re.compile(r'END:\s*([\d.]+)',     re.IGNORECASE)
_MOD_FROM_RE  = re.compile(r'FROM:\s*ss(\d+)',    re.IGNORECASE)
_MOD_TO_RE    = re.compile(r'TO:\s*ss(\d+)',      re.IGNORECASE)

# A line that is ONLY a [PLAY: ...] tag — treated as a span directive with no chat frame
_PLAY_ONLY_RE = re.compile(
    r'^\s*\[PLAY:\s*[^\]]+\]\s*$',
    re.IGNORECASE,
)

# Matches a line that is ONLY tags (SFX, BLINK, etc.) with no character or text.
# e.g. "[SFX: windows-crash.mp3]" or "[SFX: boom.mp3] [BLINK]"
_TAG_ONLY_RE         = re.compile(
    r'^(\s*(\[SFX:[^\]]*\]|\[BLINK\]|\[NO-SFX\]|\[ZOOM:[^\]]*\]|\[SHAKE:[^\]]*\])\s*)+$',
    re.IGNORECASE
)


# ──────────────────────────── Core functions ─────────────────────────────────

def calc_duration(text: str, wps: float = None, minimum: float = None) -> float:
    """
    Dynamic duration based on word count.
    Default reading speed: 2.8 words/sec (natural chat-watching pace).
    """
    if wps is None:
        wps = CONFIG["words_per_second"]
    if minimum is None:
        minimum = CONFIG["min_duration"]
    words = len(text.split())
    return max(minimum, round(words / wps, 2))


def strip_tags(raw: str) -> tuple:
    """
    Removes all known tags from raw text.
    Returns:
        (clean_text, sfx|None, zoom|None, shake|None, cut_zoom|None,
         small_transition, big_transition, blink, no_sfx,
         slow_zoom, fade_in, fade_out, hold_duration|None,
         effect|None, effect_start, effect_duration|None)
    Note: PLAY tags are stripped but not returned here — they are handled
    separately in parse_line via _PLAY_RE.
    """
    sfx_match        = _SFX_RE.search(raw)
    zoom_match       = _ZOOM_RE.search(raw)
    shake_match      = _SHAKE_RE.search(raw)
    cut_zoom_match   = _CUT_ZOOM_RE.search(raw)
    effect_match     = _EFFECT_RE.search(raw)
    hold_match       = _HOLD_RE.search(raw)

    sfx      = sfx_match.group(1).strip()       if sfx_match      else None
    zoom     = zoom_match.group(1).strip()      if zoom_match     else None
    shake    = shake_match.group(1).strip()     if shake_match    else None
    cut_zoom = cut_zoom_match.group(1).strip()  if cut_zoom_match else None

    small_transition = bool(_SMALL_TRANS_RE.search(raw))
    big_transition   = bool(_BIG_TRANS_RE.search(raw))
    blink            = bool(_BLINK_RE.search(raw))
    no_sfx           = bool(_NO_SFX_RE.search(raw))
    slow_zoom        = bool(_SLOW_ZOOM_RE.search(raw))
    fade_in          = bool(_FADE_IN_RE.search(raw))
    fade_out         = bool(_FADE_OUT_RE.search(raw))
    hold_duration    = float(hold_match.group(1)) if hold_match else None

    # Effect parameters
    if effect_match:
        effect          = effect_match.group(1).strip().lower()
        effect_start    = float(effect_match.group(2)) if effect_match.group(2) else 0.0
        effect_duration = float(effect_match.group(3)) if effect_match.group(3) else None
    else:
        effect, effect_start, effect_duration = None, 0.0, None

    clean = _SFX_RE.sub('', raw)
    clean = _ZOOM_RE.sub('', clean)
    clean = _SHAKE_RE.sub('', clean)
    clean = _CUT_ZOOM_RE.sub('', clean)
    clean = _SMALL_TRANS_RE.sub('', clean)
    clean = _BIG_TRANS_RE.sub('', clean)
    clean = _BLINK_RE.sub('', clean)
    clean = _NO_SFX_RE.sub('', clean)
    clean = _SLOW_ZOOM_RE.sub('', clean)
    clean = _FADE_IN_RE.sub('', clean)
    clean = _FADE_OUT_RE.sub('', clean)
    clean = _HOLD_RE.sub('', clean)
    clean = _EFFECT_RE.sub('', clean)
    clean = _PLAY_RE.sub('', clean)      # strip any inline PLAY tags too
    clean = _TIME_RE.sub('', clean)
    clean = _CHANNEL_RE.sub('', clean)
    clean = _DM_RE.sub('', clean)
    clean = _ROLE_RE.sub('', clean)
    clean = _TYPING_RE.sub('', clean)
    clean = _EDIT_RE.sub('', clean)
    clean = _DELETE_RE.sub('', clean)
    clean = _REPLY_RE.sub('', clean)
    clean = _REACT_RE.sub('', clean)
    clean = _SYSTEM_RE.sub('', clean)
    clean = _ATTACH_RE.sub('', clean)
    clean = _VC_JOIN_RE.sub('', clean)
    return (clean.strip(), sfx, zoom, shake, cut_zoom,
            small_transition, big_transition, blink, no_sfx,
            slow_zoom, fade_in, fade_out, hold_duration,
            effect, effect_start, effect_duration)


def _parse_reactions(raw_react: str) -> list[dict]:
    """Parses '💀=47, 🤡=129' into [{'emoji': '💀', 'count': '47'}, ...]."""
    out = []
    for part in raw_react.split(','):
        part = part.strip()
        if not part:
            continue
        if '=' in part:
            em, cnt = part.split('=', 1)
            out.append({'emoji': em.strip(), 'count': cnt.strip() or '1'})
        else:
            out.append({'emoji': part, 'count': '1'})
    return out


def _parse_reply(raw_reply: str) -> tuple[str, Optional[str]]:
    """Parses 'Character | optional snippet' into (char, snippet|None)."""
    if '|' in raw_reply:
        ch, snip = raw_reply.split('|', 1)
        return ch.strip(), snip.strip() or None
    return raw_reply.strip(), None


def _parse_vc_join(raw_vc: str) -> tuple[list[str], list[str], list[str]]:
    """Parses 'Char1, Char2, Char3 | SPEAKING: Char1 | MUTED: Char3'."""
    parts = [p.strip() for p in raw_vc.split('|')]
    members: list[str] = []
    speaking: list[str] = []
    muted: list[str] = []
    if parts:
        members = [m.strip() for m in parts[0].split(',') if m.strip()]
    for p in parts[1:]:
        up = p.upper()
        if up.startswith('SPEAKING:'):
            speaking = [m.strip() for m in p[9:].split(',') if m.strip()]
        elif up.startswith('MUTED:'):
            muted = [m.strip() for m in p[6:].split(',') if m.strip()]
    return members, speaking, muted


def parse_line(raw_line: str) -> Optional[ParsedLine]:
    """
    Parses a single raw script line into a ParsedLine.
    Returns None for blank lines and comment lines.

    Lines that are ONLY tags (e.g. "[SFX: windows-crash.mp3] [BLINK]" with no character prefix)
    are returned as frame_type='sfx_only'. The frame generator attaches them to the
    previous frame instead of creating a bogus new chat frame.

    Lines that are ONLY a [PLAY: ...] tag are returned as frame_type='play_span'.
    The frame generator records them in a separate list and they do not produce
    a chat frame.
    """
    line = raw_line.strip()

    # Skip blanks and comments
    if not line or line.startswith('#'):
        return None

    # ── [CHANNEL: #name] / [DM: Character] / [ROLE: Char | #HEX | Badge] ─────
    ch_match = _CHANNEL_RE.match(line)
    if ch_match and line.strip() == ch_match.group(0):
        ch_name = ch_match.group(1).strip()
        if not ch_name.startswith('#'):
            ch_name = f'#{ch_name}'
        return ParsedLine(frame_type='channel', channel_name=ch_name, is_dm=False, duration=0.0)

    dm_match = _DM_RE.match(line)
    if dm_match and line.strip() == dm_match.group(0):
        dm_name = dm_match.group(1).strip().lstrip('@')
        return ParsedLine(frame_type='dm', channel_name=dm_name, is_dm=True, duration=0.0)

    role_match = _ROLE_RE.match(line)
    if role_match and line.strip() == role_match.group(0):
        parts = [p.strip() for p in role_match.group(1).split('|')]
        r_char = parts[0] if len(parts) >= 1 else ''
        r_color = parts[1] if len(parts) >= 2 and parts[1] else None
        r_badge = parts[2] if len(parts) >= 3 and parts[2] else None
        return ParsedLine(
            frame_type='role',
            role_char=r_char,
            role_color=r_color,
            role_badge=r_badge,
            duration=0.0,
        )

    # Extract optional inline [TIME: ...]
    time_match = _TIME_RE.search(line)
    time_override = time_match.group(1).strip() if time_match else None
    if time_match and line.strip() == time_match.group(0):
        return ParsedLine(frame_type='time_jump', time_override=time_override, duration=0.0)

    # ── Phase 2 standalone / inline comedy tags ───────────────────────────────
    typing_match = _TYPING_RE.search(line)
    typing_char = typing_match.group(1).strip() if typing_match else None
    typing_dur = float(typing_match.group(2)) if (typing_match and typing_match.group(2)) else 1.6

    edit_match = _EDIT_RE.search(line)
    edit_text = edit_match.group(1).strip() if edit_match else None
    is_delete = bool(_DELETE_RE.search(line))

    reply_match = _REPLY_RE.search(line)
    reply_char, reply_snippet = _parse_reply(reply_match.group(1)) if reply_match else (None, None)

    react_match = _REACT_RE.search(line)
    reactions = _parse_reactions(react_match.group(1)) if react_match else None

    attach_match = _ATTACH_RE.search(line)
    attach_file = attach_match.group(1).strip() if attach_match else None

    # Standalone [SYSTEM: text]
    sys_match = _SYSTEM_RE.search(line)
    if sys_match:
        (_, sfx, zoom, shake, cut_zoom, small_t, big_t, blink, no_sfx,
         slow_z, fade_i, fade_o, hold_dur,
         effect, effect_start, effect_dur) = strip_tags(line)
        sys_txt = sys_match.group(1).strip()
        return ParsedLine(
            frame_type='system',
            system_text=sys_txt,
            sfx=sfx,
            zoom=zoom,
            shake=shake,
            cut_zoom=cut_zoom,
            small_transition=small_t,
            big_transition=big_t,
            blink=blink,
            no_sfx=no_sfx,
            slow_zoom=slow_z,
            fade_in=fade_i,
            fade_out=fade_o,
            effect=effect,
            effect_start=effect_start,
            effect_duration=effect_dur,
            time_override=time_override,
            duration=hold_dur if hold_dur is not None else max(1.2, calc_duration(sys_txt)),
        )

    # Standalone [VC-JOIN: ...]
    vc_match = _VC_JOIN_RE.search(line)
    if vc_match:
        (_, sfx, zoom, shake, cut_zoom, small_t, big_t, blink, no_sfx,
         slow_z, fade_i, fade_o, hold_dur,
         effect, effect_start, effect_dur) = strip_tags(line)
        vc_members, vc_speaking, vc_muted = _parse_vc_join(vc_match.group(1))
        return ParsedLine(
            frame_type='vc_join',
            vc_members=vc_members,
            vc_speaking=vc_speaking,
            vc_muted=vc_muted,
            sfx=sfx,
            zoom=zoom,
            shake=shake,
            cut_zoom=cut_zoom,
            small_transition=small_t,
            big_transition=big_t,
            blink=blink,
            no_sfx=no_sfx,
            slow_zoom=slow_z,
            fade_in=fade_i,
            fade_out=fade_o,
            effect=effect,
            effect_start=effect_start,
            effect_duration=effect_dur,
            time_override=time_override,
            duration=hold_dur if hold_dur is not None else 2.2,
        )

    # ── [PLAY: file ...] standalone span directive ───────────────────────────
    play_match = _PLAY_RE.search(line)
    if play_match and _PLAY_ONLY_RE.match(line):
        play_file = play_match.group('file').strip()
        mods      = play_match.group('mods')

        m_from  = _MOD_FROM_RE.search(mods)
        m_to    = _MOD_TO_RE.search(mods)
        m_for   = _MOD_FOR_RE.search(mods)
        m_start = _MOD_START_RE.search(mods)
        m_end   = _MOD_END_RE.search(mods)

        from_ss   = int(m_from.group(1))   if m_from  else None
        to_ss     = int(m_to.group(1))     if m_to    else None
        for_count = int(m_for.group(1))    if m_for   else None
        start_off = float(m_start.group(1)) if m_start else 0.0
        end_off   = float(m_end.group(1))   if m_end   else None

        if from_ss is not None and to_ss is not None and from_ss > to_ss:
            print(f'  [WARN] PLAY tag has FROM > TO ({from_ss} > {to_ss}) — swapping.')
            from_ss, to_ss = to_ss, from_ss

        return ParsedLine(
            frame_type='play_span',
            play_file=play_file,
            play_from_ss=from_ss,
            play_to_ss=to_ss,
            play_for_count=for_count,
            play_start=start_off,
            play_end=end_off,
            duration=0.0,
        )

    # Standalone tag lines — no character, no message text
    (clean_all, sfx_all, zoom_all, shake_all, cut_zoom_all, small_t_all, big_t_all, blink_all, no_sfx_all,
     slow_z_all, fade_i_all, fade_o_all, hold_dur_all, effect_all, effect_start_all, effect_dur_all) = strip_tags(line)
    
    if not clean_all:
        if typing_char and not attach_file and not reactions:
            return ParsedLine(
                frame_type='typing',
                typing_char=typing_char,
                typing_duration=typing_dur,
                sfx=sfx_all,
                no_sfx=no_sfx_all,
                fade_in=fade_i_all,
                fade_out=fade_o_all,
                time_override=time_override,
                duration=hold_dur_all if hold_dur_all is not None else typing_dur,
            )
        if reactions and not attach_file:
            return ParsedLine(
                frame_type='react_only',
                reactions=reactions,
                sfx=sfx_all,
                zoom=zoom_all,
                shake=shake_all,
                cut_zoom=cut_zoom_all,
                small_transition=small_t_all,
                big_transition=big_t_all,
                blink=blink_all,
                no_sfx=no_sfx_all,
                slow_zoom=slow_z_all,
                fade_in=fade_i_all,
                fade_out=fade_o_all,
                effect=effect_all,
                effect_start=effect_start_all,
                effect_duration=effect_dur_all,
                duration=hold_dur_all if hold_dur_all is not None else 1.2,
            )
        if attach_file:
            return ParsedLine(
                frame_type='chat',
                character='Narrator',
                text='',
                attach_file=attach_file,
                sfx=sfx_all,
                zoom=zoom_all,
                shake=shake_all,
                cut_zoom=cut_zoom_all,
                small_transition=small_t_all,
                big_transition=big_t_all,
                blink=blink_all,
                no_sfx=no_sfx_all,
                slow_zoom=slow_z_all,
                fade_in=fade_i_all,
                fade_out=fade_o_all,
                effect=effect_all,
                effect_start=effect_start_all,
                effect_duration=effect_dur_all,
                reactions=reactions,
                time_override=time_override,
                duration=hold_dur_all if hold_dur_all is not None else 2.2,
            )
        return ParsedLine(
            frame_type='sfx_only',
            sfx=sfx_all,
            zoom=zoom_all,
            shake=shake_all,
            cut_zoom=cut_zoom_all,
            small_transition=small_t_all,
            big_transition=big_t_all,
            blink=blink_all,
            no_sfx=no_sfx_all,
            slow_zoom=slow_z_all,
            fade_in=fade_i_all,
            fade_out=fade_o_all,
            effect=effect_all,
            effect_start=effect_start_all,
            effect_duration=effect_dur_all,
            duration=0.0,
        )

    # Standalone image insert: [IMAGE: cactus.jpg]
    img_match = _IMAGE_RE.match(line)
    if img_match:
        image_file = img_match.group(1).strip()
        # Check for tags alongside an image line
        (_, sfx, zoom, shake, cut_zoom, small_t, big_t, blink, no_sfx,
         slow_z, fade_i, fade_o, hold_dur,
         effect, effect_start, effect_dur) = strip_tags(line[img_match.end():])
        return ParsedLine(
            frame_type='image',
            image_file=image_file,
            sfx=sfx,
            zoom=zoom,
            shake=shake,
            cut_zoom=cut_zoom,
            small_transition=small_t,
            big_transition=big_t,
            blink=blink,
            no_sfx=no_sfx,
            slow_zoom=slow_z,
            fade_in=fade_i,
            fade_out=fade_o,
            effect=effect,
            effect_start=effect_start,
            effect_duration=effect_dur,
            duration=hold_dur if hold_dur is not None else 3.0,
        )

    # Dialogue line: "Character: message text [tags]"
    if ':' not in line:
        # Treat as continuation / narrator text with no character
        (clean, sfx, zoom, shake, cut_zoom, small_t, big_t, blink, no_sfx,
         slow_z, fade_i, fade_o, hold_dur,
         effect, effect_start, effect_dur) = strip_tags(line)
        return ParsedLine(
            frame_type='chat',
            character='Narrator',
            text=clean,
            sfx=sfx,
            zoom=zoom,
            shake=shake,
            cut_zoom=cut_zoom,
            small_transition=small_t,
            big_transition=big_t,
            blink=blink,
            no_sfx=no_sfx,
            slow_zoom=slow_z,
            fade_in=fade_i,
            fade_out=fade_o,
            effect=effect,
            effect_start=effect_start,
            effect_duration=effect_dur,
            time_override=time_override,
            typing_char=typing_char,
            typing_duration=typing_dur,
            edit_text=edit_text,
            is_delete=is_delete,
            reply_char=reply_char,
            reply_snippet=reply_snippet,
            reactions=reactions,
            attach_file=attach_file,
            duration=hold_dur if hold_dur is not None else calc_duration(clean),
        )

    colon_idx = line.index(':')
    character = line[:colon_idx].strip()
    rest      = line[colon_idx + 1:].strip()
    (clean, sfx, zoom, shake, cut_zoom, small_t, big_t, blink, no_sfx,
     slow_z, fade_i, fade_o, hold_dur,
     effect, effect_start, effect_dur) = strip_tags(rest)

    # Support standalone [ATTACH: ...] after "Character:" (empty clean text)
    default_dur = 2.2 if (attach_file and not clean) else calc_duration(clean)

    return ParsedLine(
        frame_type='chat',
        character=character,
        text=clean,
        sfx=sfx,
        zoom=zoom,
        shake=shake,
        cut_zoom=cut_zoom,
        small_transition=small_t,
        big_transition=big_t,
        blink=blink,
        no_sfx=no_sfx,
        slow_zoom=slow_z,
        fade_in=fade_i,
        fade_out=fade_o,
        effect=effect,
        effect_start=effect_start,
        effect_duration=effect_dur,
        time_override=time_override,
        typing_char=typing_char,
        typing_duration=typing_dur,
        edit_text=edit_text,
        is_delete=is_delete,
        reply_char=reply_char,
        reply_snippet=reply_snippet,
        reactions=reactions,
        attach_file=attach_file,
        duration=hold_dur if hold_dur is not None else default_dur,
    )


def parse_script_metadata(script_path: str | Path) -> dict:
    """
    Parses top-level metadata comments from a script file.
    Supports:
        # TITLE: What if Sakura was an Uchiha?
        # DESC: Exploring an alternate timeline...
        # TAGS: naruto, anime, discord
        # THUMBNAIL: custom_thumb.png
        # THUMBNAIL_HOOK: GOJO LEAKED IT
        # SHORT_CLIP: 10-42
    """
    path = Path(script_path)
    meta = {
        'title': None,
        'desc': None,
        'tags': None,
        'thumbnail': None,
        'thumbnail_hook': None,
        'short_clip': None,
    }
    if not path.exists():
        return meta
    
    with open(path, encoding='utf-8') as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            if not stripped.startswith('#'):
                break  # Stop checking once dialogue begins
            
            upper = stripped.upper()
            if upper.startswith('# TITLE:'):
                meta['title'] = stripped[8:].strip()
            elif upper.startswith('# DESC:') or upper.startswith('# DESCRIPTION:'):
                idx = stripped.find(':')
                meta['desc'] = stripped[idx + 1:].strip()
            elif upper.startswith('# TAGS:'):
                raw_tags = stripped[7:].strip()
                meta['tags'] = [t.strip() for t in raw_tags.split(',') if t.strip()]
            elif upper.startswith('# THUMBNAIL:'):
                meta['thumbnail'] = stripped[12:].strip()
            elif upper.startswith('# THUMBNAIL_HOOK:'):
                meta['thumbnail_hook'] = stripped[17:].strip()
            elif upper.startswith('# SHORT_CLIP:'):
                meta['short_clip'] = stripped[13:].strip()
                
    return meta


def parse_script(script_path: str | Path) -> list[ParsedLine]:
    """Reads a script file and returns a list of ParsedLine objects."""
    path = Path(script_path)
    with open(path, encoding='utf-8') as f:
        raw_lines = f.readlines()

    parsed: list[ParsedLine] = []
    for raw in raw_lines:
        result = parse_line(raw)
        if result is not None:
            parsed.append(result)
    return parsed


# ──────────────────────────── Timeline logger ─────────────────────────────────

class TimelineLogger:
    """
    Accumulates timeline entries and writes/updates timeline.json.
    Uses append-and-rewrite strategy so partial progress is always on disk.
    """

    def __init__(self, output_path: str | Path = 'timeline.json'):
        self.path = Path(output_path)
        self.entries: list[TimelineEntry] = []

    def append(self, entry: TimelineEntry) -> None:
        self.entries.append(entry)
        self._flush()

    def _flush(self) -> None:
        data = [asdict(e) for e in self.entries]
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)

    @staticmethod
    def load(path: str | Path = 'timeline.json') -> list[dict]:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
