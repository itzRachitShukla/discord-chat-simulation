"""
generate_chat.py — Renders Discord-style chat frames as PNG images.

Pipeline flow:
  parse_script.py -> generate_chat.py -> build_video.py

Each frame is a 1777-wide dynamic-height PNG, letterboxed into 1280×720 by build_video.py.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from src.config import CONFIG
from src.build_video import resolve_image_path

try:
    from pilmoji import Pilmoji
    from pilmoji.source import TwitterEmojiSource, HTTPBasedSource, EmojiCDNSource
    _PILMOJI_OK = True
    HTTPBasedSource.REQUEST_KWARGS['timeout'] = 2.0

    _orig_get_emoji = EmojiCDNSource.get_emoji
    _EMOJI_CACHE_DIR = Path('data/output/cache/emojis')
    _EMOJI_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _cached_get_emoji(self, emoji: str, /):
        key = hashlib.md5(f"{emoji}_{self.STYLE}".encode('utf-8')).hexdigest()
        cache_file = _EMOJI_CACHE_DIR / f"{key}.png"
        if cache_file.exists():
            from io import BytesIO
            return BytesIO(cache_file.read_bytes())
        try:
            res = _orig_get_emoji(self, emoji)
            if res is not None:
                cache_file.write_bytes(res.getvalue())
            return res
        except Exception:
            return None

    EmojiCDNSource.get_emoji = _cached_get_emoji
except ImportError:
    _PILMOJI_OK = False


# Layout constants
CANVAS_WIDTH          = CONFIG["canvas_width"]
HEADER_HEIGHT         = 64
REPLY_HEIGHT          = 46
TYPING_BAR_HEIGHT     = 58
REACT_ROW_HEIGHT      = 58

# Avatar (original PROFPIC_WIDTH / PROFPIC_POSITION)
AVATAR_SIZE           = 120
AVATAR_X              = 36
AVATAR_Y              = 45

# Header text (original NAME_POSITION / TIME_POSITION_Y)
NAME_X                = 190
NAME_Y                = 53
TIME_Y                = 67        # y-position of the timestamp text
NAME_TIME_SPACING     = 25        # px gap between end of name and start of timestamp

# Message body (original MESSAGE_X / MESSAGE_Y_INIT / MESSAGE_DY)
TEXT_X                = 190
TEXT_Y_START          = 109       # first message line (tight below name row)
LINE_HEIGHT           = 60        # per display line (wrapped or chained)

# Dynamic canvas height: BASE_HEIGHT + (extra_lines × HEIGHT_PER_LINE)
BASE_HEIGHT           = 206       # for exactly 1 display line
HEIGHT_PER_EXTRA_LINE = 60        # grows with each additional wrapped/chained line

# Font sizes
NAME_FONT_SIZE        = 50
TIME_FONT_SIZE        = 36        # bumped up so timestamp is clearly readable
MSG_FONT_SIZE         = 50
CHANNEL_FONT_SIZE     = 34
BADGE_FONT_SIZE       = 26

# Colors (original WORLD_COLOR / NAME_FONT_COLOR / TIME_FONT_COLOR / MESSAGE_FONT_COLOR)
BG_COLOR              = (54, 57, 63, 255)
HEADER_BG_COLOR       = (49, 51, 56, 255)
HEADER_BORDER_COLOR   = (30, 31, 34, 255)
NAME_COLOR            = (255, 255, 255)
TIME_COLOR            = (148, 155, 164)
MSG_COLOR             = (220, 220, 220)

# Jumbo emoji — Discord renders emoji-only messages at ~2.6× the normal size
JUMBO_FONT_SIZE   = 130
JUMBO_LINE_HEIGHT = 150         # taller line slot for the large glyphs

# Fonts
FONT_DIR    = Path('assets/fonts')
NAME_FONT   = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), NAME_FONT_SIZE)
TIME_FONT   = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), TIME_FONT_SIZE)
MSG_FONT    = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), MSG_FONT_SIZE)
MSG_FONT_BOLD = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), MSG_FONT_SIZE)
JUMBO_FONT  = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), JUMBO_FONT_SIZE)
CHANNEL_FONT = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), CHANNEL_FONT_SIZE)
BADGE_FONT   = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), BADGE_FONT_SIZE)

# Maximum pixel width of a text line before wrapping
MAX_TEXT_WIDTH = CANVAS_WIDTH - TEXT_X - 80


# ──────────────────────────── Helpers ─────────────────────────────────────────

import re as _re
_EMOJI_ONLY_RE = _re.compile(
    r'^[\s'
    r'\U0001F000-\U0001FFFF'   # Mahjong tiles -> flags
    r'\U00002600-\U000027BF'   # Misc symbols, dingbats
    r'\U0000FE00-\U0000FEFF'   # Variation selectors
    r'\U0001FA00-\U0001FFFF'   # Supplemental symbols
    r'\u200d'                  # ZWJ
    r'\ufe0f'                  # Variation selector-16
    r'\u20e3'                  # Combining enclosing keycap
    r'#\*0-9'                  # Keycap base chars
    r']+$'
)

def _is_emoji_only(text: str) -> bool:
    """Returns True if the message contains only emoji characters (and whitespace)."""
    stripped = text.strip()
    return bool(stripped) and bool(_EMOJI_ONLY_RE.match(stripped))


def _clean_message_text(text: str) -> str:
    """Cleans accidental nested markdown asterisks and unclosed quote leaks."""
    cleaned = text.strip()
    # Normalize *"quote"* and *"quote" into standard clean text
    cleaned = _re.sub(r'^\*\"|\"\*$', '"', cleaned)
    # Remove leaked triple/double asterisks or strikethroughs
    cleaned = cleaned.replace('***', '').replace('**', '').replace('~~', '')
    return cleaned


def _draw_styled_line(canvas, draw, text: str, x: int, y: int, font, fill, jumbo: bool = False) -> None:
    """Draws a line of text with pixel-perfect emoji baseline alignment and @mention pills."""
    clean_text = _clean_message_text(text)

    # Highlight @everyone, @here, @Character mentions with Discord mention pills
    if not jumbo and '@' in clean_text and _re.search(r'@[A-Za-z0-9_]+', clean_text):
        cursor_x = x
        words = clean_text.split(' ')
        for w_idx, token in enumerate(words):
            is_mention = bool(_re.match(r'^@[A-Za-z0-9_]+[.,!?;:]*$', token))
            if is_mention:
                m = _re.match(r'^(@[A-Za-z0-9_]+)(.*)$', token)
                m_core, m_trail = m.group(1), m.group(2)
                core_w = int(font.getlength(m_core))
                is_mass = m_core.lower() in ('@everyone', '@here')
                pill_bg = (74, 63, 43, 255) if is_mass else (60, 66, 112, 255)
                pill_fg = (252, 217, 155) if is_mass else (201, 205, 251)
                draw.rounded_rectangle(
                    [cursor_x - 4, y + 2, cursor_x + core_w + 4, y + LINE_HEIGHT - 6],
                    radius=8,
                    fill=pill_bg,
                )
                draw.text((cursor_x, y), m_core, fill=pill_fg, font=font)
                if m_trail:
                    draw.text((cursor_x + core_w + 2, y), m_trail, fill=fill, font=font)
            else:
                if _PILMOJI_OK:
                    try:
                        with Pilmoji(canvas, source=TwitterEmojiSource) as pilmoji:
                            pilmoji.text((cursor_x, y), token, fill=fill, font=font, emoji_position_offset=(0, 2))
                    except Exception:
                        draw.text((cursor_x, y), token, fill=fill, font=font)
                else:
                    draw.text((cursor_x, y), token, fill=fill, font=font)
            cursor_x += int(font.getlength(token + (' ' if w_idx < len(words) - 1 else '')))
        return

    if _PILMOJI_OK and not jumbo:
        try:
            with Pilmoji(canvas, source=TwitterEmojiSource) as pilmoji:
                pilmoji.text((x, y), clean_text, fill=fill, font=font, emoji_position_offset=(0, 2))
            return
        except Exception:
            pass
    
    draw.text((x, y), clean_text, fill=fill, font=font)


def _name_to_color(name: str) -> tuple[int, int, int]:
    """Deterministic vivid color from character name (Discord-like palette)."""
    h = int(hashlib.md5(name.encode()).hexdigest(), 16)
    import colorsys
    hue = h % 360
    r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.65, 0.85)
    return int(r * 255), int(g * 255), int(b * 255)


def _canvas_height(total_display_lines: int, include_header: bool = True) -> int:
    """Dynamic canvas height based on total wrapped/chained display lines."""
    h = BASE_HEIGHT + max(0, total_display_lines - 1) * HEIGHT_PER_EXTRA_LINE
    return h + (HEADER_HEIGHT if include_header else 0)


def _parse_hex_color(hex_str: Optional[str]) -> Optional[tuple[int, int, int]]:
    """Parses '#RRGGBB' or 'RRGGBB' into an (R, G, B) tuple."""
    if not hex_str:
        return None
    s = hex_str.strip().lstrip('#')
    if len(s) != 6:
        return None
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return None


def _draw_channel_header(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    channel_name: str,
    is_dm: bool = False,
) -> None:
    """Draws Discord's top channel/DM header bar (0..HEADER_HEIGHT)."""
    draw.rectangle([0, 0, CANVAS_WIDTH, HEADER_HEIGHT - 2], fill=HEADER_BG_COLOR)
    draw.rectangle([0, HEADER_HEIGHT - 2, CANVAS_WIDTH, HEADER_HEIGHT], fill=HEADER_BORDER_COLOR)

    prefix = '@' if is_dm else '#'
    clean_label = channel_name.lstrip('#@').strip() or 'general'

    icon_color = (148, 155, 164)
    draw.text((36, 13), prefix, fill=icon_color, font=CHANNEL_FONT)
    prefix_w = int(CHANNEL_FONT.getlength(prefix))
    draw.text((36 + prefix_w + 14, 13), clean_label, fill=(242, 243, 245), font=CHANNEL_FONT)


def _draw_avatar(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    name: str,
    profpic: Optional[Image.Image],
    y_offset: int = 0,
) -> None:
    """Draws a circular avatar — real profile pic or a colored initial fallback."""
    x, y = AVATAR_X, AVATAR_Y + y_offset

    if profpic is not None:
        pic  = profpic.copy().convert('RGBA')
        pic  = pic.resize((AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
        mask = Image.new('L', (AVATAR_SIZE, AVATAR_SIZE), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, AVATAR_SIZE - 1, AVATAR_SIZE - 1], fill=255)
        canvas.paste(pic, (x, y), mask)
        return

    color = _name_to_color(name)
    draw.ellipse([x, y, x + AVATAR_SIZE - 1, y + AVATAR_SIZE - 1], fill=color)
    initial = name[0].upper()
    try:
        ifont = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), int(AVATAR_SIZE * 0.45))
    except Exception:
        ifont = ImageFont.load_default()
    bbox = ifont.getbbox(initial)
    iw, ih = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(
        (x + (AVATAR_SIZE - iw) // 2, y + (AVATAR_SIZE - ih) // 2 - int(AVATAR_SIZE * 0.05)),
        initial, fill=(255, 255, 255), font=ifont,
    )


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """
    Wraps text to fit within max_width pixels.
    Word-level first; character-level fallback for very long words.
    """
    words = text.split()
    if not words:
        return ['']

    lines: list[str] = []
    current = ''

    for word in words:
        candidate = (current + ' ' + word).strip()
        if font.getlength(candidate) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            if font.getlength(word) > max_width:
                partial = ''
                for ch in word:
                    if font.getlength(partial + ch) <= max_width:
                        partial += ch
                    else:
                        lines.append(partial)
                        partial = ch
                current = partial
            else:
                current = word

    if current:
        lines.append(current)

    return lines if lines else ['']


def _measure_word_positions(
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    x_start: int,
    y_start: int,
    line_height: int,
) -> dict[str, tuple[int, int, int, int]]:
    """
    Returns {word_lowercase: (x, y, width, height)} for each unique word.
    Coordinates are in the raw 1777px canvas space.
    """
    coords: dict[str, tuple[int, int, int, int]] = {}
    y = y_start
    for line in lines:
        x = x_start
        for word in line.split():
            bbox = font.getbbox(word)
            w_px = bbox[2] - bbox[0]
            h_px = bbox[3] - bbox[1]
            key  = word.lower().strip('.,!?;:\'"')
            if key and key not in coords:
                coords[key] = (x, y, w_px, h_px)
            x += int(font.getlength(word + ' '))
        y += line_height
    return coords


def _normalize_msg_item(item) -> dict:
    """Normalizes a str or dict message item into a uniform dict."""
    if isinstance(item, dict):
        return item
    return {
        'text': str(item),
        'edited': False,
        'reactions': None,
        'attach_path': None,
        'is_system': False,
    }


def _has_mass_mention(text: str) -> bool:
    return bool(_re.search(r'@(?:everyone|here)\b', text, _re.IGNORECASE))


def _load_rounded_attachment(path_str: Optional[str]) -> Optional[Image.Image]:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.is_file():
        return None
    try:
        img = Image.open(p).convert('RGBA')
        max_w = min(820, MAX_TEXT_WIDTH)
        max_h = 440
        scale = min(max_w / img.width, max_h / img.height, 1.0)
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        if (nw, nh) != img.size:
            img = img.resize((nw, nh), Image.LANCZOS)
        mask = Image.new('L', (nw, nh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw - 1, nh - 1], radius=18, fill=255)
        out = Image.new('RGBA', (nw, nh), (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        return out
    except Exception:
        return None


def _draw_reactions_row(canvas: Image.Image, draw: ImageDraw.ImageDraw, reactions: list[dict], x_start: int, y_pos: int) -> None:
    """Draws Discord reaction pills beneath a message."""
    cx = x_start
    pill_h = 44
    for r in reactions:
        em = str(r.get('emoji', '👍'))
        cnt = str(r.get('count', '1'))
        cnt_w = int(BADGE_FONT.getlength(cnt))
        pill_w = 34 + 10 + cnt_w + 22
        if cx + pill_w > CANVAS_WIDTH - 40:
            break
        draw.rounded_rectangle(
            [cx, y_pos, cx + pill_w, y_pos + pill_h],
            radius=12,
            fill=(43, 45, 49, 255),
            outline=(63, 65, 71, 255),
            width=2,
        )
        label = f'{em} {cnt}'
        if _PILMOJI_OK:
            try:
                with Pilmoji(canvas, source=TwitterEmojiSource) as pilmoji:
                    pilmoji.text((cx + 14, y_pos + 6), label, fill=(219, 222, 225), font=BADGE_FONT, emoji_position_offset=(0, -3))
            except Exception:
                draw.text((cx + 14, y_pos + 6), label, fill=(219, 222, 225), font=BADGE_FONT)
        else:
            draw.text((cx + 14, y_pos + 6), label, fill=(219, 222, 225), font=BADGE_FONT)
        cx += pill_w + 12


def _draw_reply_bar(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    reply_info: dict,
    y_top: int,
) -> None:
    """Draws Discord's reply spine, mini-avatar, @author, and snippet preview."""
    r_char = reply_info.get('char', 'User')
    r_snip = (reply_info.get('snippet') or '').replace('\n', ' ').strip()
    if len(r_snip) > 68:
        r_snip = r_snip[:65].rstrip() + '...'
    r_pic = reply_info.get('profpic')
    r_color = _parse_hex_color(reply_info.get('role_color')) or (242, 243, 245)

    spine_x = AVATAR_X + AVATAR_SIZE // 2
    spine_y = y_top + 22
    draw.line([(spine_x, y_top + 44), (spine_x, spine_y), (TEXT_X - 16, spine_y)], fill=(78, 80, 88), width=4)

    mini_sz = 32
    mx, my = TEXT_X, y_top + 6
    if r_pic is not None:
        pic = r_pic.copy().convert('RGBA').resize((mini_sz, mini_sz), Image.LANCZOS)
        mask = Image.new('L', (mini_sz, mini_sz), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, mini_sz - 1, mini_sz - 1], fill=255)
        canvas.paste(pic, (mx, my), mask)
    else:
        draw.ellipse([mx, my, mx + mini_sz - 1, my + mini_sz - 1], fill=_name_to_color(r_char))

    tx = mx + mini_sz + 12
    mention = f'@{r_char}'
    draw.text((tx, my - 2), mention, fill=r_color, font=TIME_FONT)
    tx += int(TIME_FONT.getlength(mention)) + 12
    if r_snip:
        draw.text((tx, my - 2), r_snip, fill=(181, 186, 193), font=TIME_FONT)


def _draw_typing_footer(draw: ImageDraw.ImageDraw, typing_char: str, y_top: int) -> None:
    """Draws the bottom typing bar text; bouncing dots are animated in build_video."""
    draw.rectangle([0, y_top, CANVAS_WIDTH, y_top + TYPING_BAR_HEIGHT], fill=(49, 51, 56, 255))
    label = f'{typing_char} is typing...'
    draw.text((112, y_top + 10), label, fill=(219, 222, 225), font=TIME_FONT)


def render_system_frame(
    system_text: str,
    timestamp_str: str,
    *,
    channel_name: str = '# general',
    is_dm: bool = False,
    typing_char: Optional[str] = None,
) -> tuple[Image.Image, dict, list[int]]:
    """Renders a Discord system event banner frame."""
    wrapped = _wrap_text(system_text, MSG_FONT, MAX_TEXT_WIDTH - 40)
    extra_h = max(0, len(wrapped) - 1) * LINE_HEIGHT
    typing_h = TYPING_BAR_HEIGHT if typing_char else 0
    canvas_h = HEADER_HEIGHT + 170 + extra_h + typing_h
    canvas = Image.new('RGBA', (CANVAS_WIDTH, canvas_h), BG_COLOR)
    draw = ImageDraw.Draw(canvas)
    _draw_channel_header(canvas, draw, channel_name, is_dm=is_dm)

    icon_x, icon_y = 66, HEADER_HEIGHT + 58
    draw.line([(icon_x, icon_y + 18), (icon_x + 42, icon_y + 18)], fill=(35, 165, 90), width=6)
    draw.polygon([(icon_x + 30, icon_y + 4), (icon_x + 50, icon_y + 18), (icon_x + 30, icon_y + 32)], fill=(35, 165, 90))

    yc = HEADER_HEIGHT + 52
    for idx_l, line in enumerate(wrapped):
        _draw_styled_line(canvas, draw, line, TEXT_X, yc, MSG_FONT, (148, 155, 164))
        if idx_l == len(wrapped) - 1:
            lw = int(MSG_FONT.getlength(_clean_message_text(line)))
            draw.text((TEXT_X + lw + 20, yc + 10), timestamp_str, fill=TIME_COLOR, font=TIME_FONT)
        yc += LINE_HEIGHT

    if typing_char:
        _draw_typing_footer(draw, typing_char, canvas_h - TYPING_BAR_HEIGHT)

    bbox = [AVATAR_X, HEADER_HEIGHT + 30, min(CANVAS_WIDTH - AVATAR_X, 900), 100 + extra_h]
    return canvas, {}, bbox


def render_vc_frame(
    members: list[str],
    speaking: list[str],
    muted: list[str],
    profpic_loader,
    channel_name: str = 'General VC',
) -> tuple[Image.Image, dict, list[int]]:
    """
    Renders a 1777x1000 Discord Voice Channel participant grid with green speaking
    glow rings and red muted-mic badges.
    """
    w, h = CANVAS_WIDTH, 1000
    canvas = Image.new('RGBA', (w, h), (30, 31, 34, 255))
    draw = ImageDraw.Draw(canvas)

    # Top VC bar
    draw.rectangle([0, 0, w, HEADER_HEIGHT], fill=(35, 37, 41, 255))
    draw.text((36, 13), f'VC  |  {channel_name.lstrip("#@")}', fill=(242, 243, 245), font=CHANNEL_FONT)

    members = members or ['User']
    sp_set = {s.lower() for s in (speaking or [])}
    mu_set = {m.lower() for m in (muted or [])}

    n = len(members)
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = (n + cols - 1) // cols

    grid_top = HEADER_HEIGHT + 34
    grid_bot = h - 110
    avail_w = w - 120
    avail_h = grid_bot - grid_top
    gap = 28
    tile_w = min(540, (avail_w - (cols - 1) * gap) // cols)
    tile_h = min(380, (avail_h - (rows - 1) * gap) // rows)

    total_grid_w = cols * tile_w + (cols - 1) * gap
    total_grid_h = rows * tile_h + (rows - 1) * gap
    start_x = (w - total_grid_w) // 2
    start_y = grid_top + (avail_h - total_grid_h) // 2

    target_bbox = [start_x, start_y, total_grid_w, total_grid_h]

    for idx, member in enumerate(members):
        r = idx // cols
        c = idx % cols
        tx = start_x + c * (tile_w + gap)
        ty = start_y + r * (tile_h + gap)
        is_speaking = member.lower() in sp_set
        is_muted = member.lower() in mu_set

        if is_speaking:
            draw.rounded_rectangle(
                [tx - 5, ty - 5, tx + tile_w + 5, ty + tile_h + 5],
                radius=28,
                fill=(35, 165, 90, 60),
            )
            target_bbox = [tx, ty, tile_w, tile_h]

        draw.rounded_rectangle(
            [tx, ty, tx + tile_w, ty + tile_h],
            radius=24,
            fill=(43, 45, 49, 255),
            outline=(35, 165, 90, 255) if is_speaking else (58, 60, 66, 255),
            width=7 if is_speaking else 2,
        )

        av_sz = min(150, int(tile_h * 0.48))
        ax = tx + (tile_w - av_sz) // 2
        ay = ty + (tile_h - av_sz) // 2 - 14
        pic = profpic_loader(member) if profpic_loader else None
        if pic is not None:
            p_img = pic.copy().convert('RGBA').resize((av_sz, av_sz), Image.LANCZOS)
            mask = Image.new('L', (av_sz, av_sz), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, av_sz - 1, av_sz - 1], fill=255)
            canvas.paste(p_img, (ax, ay), mask)
        else:
            draw.ellipse([ax, ay, ax + av_sz - 1, ay + av_sz - 1], fill=_name_to_color(member))
            ini = member[0].upper()
            ifont = ImageFont.truetype(str(FONT_DIR / 'whitneymedium.otf'), int(av_sz * 0.45))
            bb = ifont.getbbox(ini)
            draw.text((ax + (av_sz - (bb[2] - bb[0])) // 2, ay + (av_sz - (bb[3] - bb[1])) // 2 - 4), ini, fill=(255, 255, 255), font=ifont)

        if is_speaking:
            draw.ellipse([ax - 6, ay - 6, ax + av_sz + 6, ay + av_sz + 6], outline=(35, 165, 90, 255), width=6)

        # Name tag bottom-left
        name_w = int(BADGE_FONT.getlength(member)) + 28
        draw.rounded_rectangle([tx + 18, ty + tile_h - 54, tx + 18 + name_w, ty + tile_h - 16], radius=10, fill=(20, 21, 24, 210))
        draw.text((tx + 32, ty + tile_h - 50), member, fill=(255, 255, 255), font=BADGE_FONT)

        # Muted mic badge bottom-right
        if is_muted:
            mx, my = tx + tile_w - 56, ty + tile_h - 56
            draw.ellipse([mx, my, mx + 40, my + 40], fill=(218, 55, 60, 255))
            draw.line([(mx + 10, my + 10), (mx + 30, my + 30)], fill=(255, 255, 255), width=4)

    # Bottom VC control bar
    bar_y = h - 86
    controls = [
        ((56, 58, 64, 255), 'MIC'),
        ((56, 58, 64, 255), 'CAM'),
        ((56, 58, 64, 255), 'SHARE'),
        ((218, 55, 60, 255), 'LEAVE'),
    ]
    total_cw = len(controls) * 110 + (len(controls) - 1) * 20
    cx = (w - total_cw) // 2
    for bg_c, lbl in controls:
        draw.rounded_rectangle([cx, bar_y, cx + 110, bar_y + 54], radius=27, fill=bg_c)
        lw = int(BADGE_FONT.getlength(lbl))
        draw.text((cx + (110 - lw) // 2, bar_y + 12), lbl, fill=(255, 255, 255), font=BADGE_FONT)
        cx += 130

    return canvas, {}, target_bbox


# ──────────────────────────── Main render function ────────────────────────────

def render_frame(
    character: str,
    messages: list,
    timestamp_str: str,
    profpic: Optional[Image.Image] = None,
    *,
    channel_name: str = '# general',
    is_dm: bool = False,
    role_color: Optional[str] = None,
    role_badge: Optional[str] = None,
    reply_info: Optional[dict] = None,
    typing_char: Optional[str] = None,
    return_bbox: bool = False,
):
    """
    Renders a Discord-style chat frame supporting role badges, replies,
    edits, reactions, @mentions, inline image attachments, and typing footer.
    """
    norm_msgs = [_normalize_msg_item(m) for m in messages]
    if not norm_msgs:
        norm_msgs = [_normalize_msg_item('')]

    # ── Wrap every message and load attachments ───────────────────────────────
    prepared: list[dict] = []
    extra_vertical_px = 0
    for item in norm_msgs:
        txt = item.get('text') or ''
        wrapped = _wrap_text(txt, MSG_FONT, MAX_TEXT_WIDTH) if txt else []
        jumbo = _is_emoji_only(txt) if txt else False
        lh = JUMBO_LINE_HEIGHT if jumbo else LINE_HEIGHT
        attach_img = _load_rounded_attachment(item.get('attach_path'))
        reactions = item.get('reactions') or []

        text_h = len(wrapped) * lh
        attach_h = (attach_img.height + 24) if attach_img is not None else 0
        react_h = REACT_ROW_HEIGHT if reactions else 0
        prepared.append({
            **item,
            'wrapped': wrapped,
            'jumbo': jumbo,
            'lh': lh,
            'text_h': text_h,
            'attach_img': attach_img,
            'attach_h': attach_h,
            'react_h': react_h,
        })
        extra_vertical_px += attach_h + react_h

    total_display_lines = max(1, sum(len(p['wrapped']) for p in prepared))
    reply_off = REPLY_HEIGHT if reply_info else 0
    typing_h = TYPING_BAR_HEIGHT if typing_char else 0

    # ── Dynamic canvas (includes Discord top header bar + optional reply/typing) ─
    y_off    = HEADER_HEIGHT + reply_off
    canvas_h = _canvas_height(total_display_lines, include_header=True) + reply_off + extra_vertical_px + typing_h
    canvas   = Image.new('RGBA', (CANVAS_WIDTH, canvas_h), BG_COLOR)
    draw     = ImageDraw.Draw(canvas)

    # ── Mass mention (@everyone / @here) warm amber highlight ─────────────────
    if any(_has_mass_mention(p.get('text') or '') for p in prepared):
        tint = Image.new('RGBA', (CANVAS_WIDTH, canvas_h - HEADER_HEIGHT - typing_h), (250, 166, 26, 28))
        canvas.alpha_composite(tint, (0, HEADER_HEIGHT))
        draw.rectangle([0, HEADER_HEIGHT, 8, canvas_h - typing_h], fill=(250, 166, 26, 255))

    # ── Top Channel / DM Header ───────────────────────────────────────────────
    _draw_channel_header(canvas, draw, channel_name, is_dm=is_dm)

    # ── Optional Reply Connector Bar ──────────────────────────────────────────
    if reply_info:
        _draw_reply_bar(canvas, draw, reply_info, HEADER_HEIGHT + 6)

    # ── Avatar ─────────────────────────────────────────────────────────────────
    _draw_avatar(canvas, draw, character, profpic, y_offset=y_off)

    # ── Name (with optional Role Color & Badge) ───────────────────────────────
    name_rgb = _parse_hex_color(role_color) or NAME_COLOR
    draw.text((NAME_X, NAME_Y + y_off), character, fill=name_rgb, font=NAME_FONT)

    cursor_x = NAME_X + int(NAME_FONT.getlength(character)) + 16
    if role_badge:
        badge_pad_x = 14
        badge_w = int(BADGE_FONT.getlength(role_badge)) + badge_pad_x * 2
        badge_h = 34
        badge_y = NAME_Y + y_off + 11
        has_custom_col = _parse_hex_color(role_color) is not None
        if has_custom_col:
            # Blend onto BG_COLOR as opaque RGBA so RGB conversion preserves translucent look
            badge_fill = (
                int(BG_COLOR[0] * 0.80 + name_rgb[0] * 0.20),
                int(BG_COLOR[1] * 0.80 + name_rgb[1] * 0.20),
                int(BG_COLOR[2] * 0.80 + name_rgb[2] * 0.20),
                255,
            )
            badge_outline = (*name_rgb, 255)
            badge_text_fill = name_rgb
        else:
            badge_fill = (88, 101, 242, 255)
            badge_outline = None
            badge_text_fill = (255, 255, 255)
        draw.rounded_rectangle(
            [cursor_x, badge_y, cursor_x + badge_w, badge_y + badge_h],
            radius=8,
            fill=badge_fill,
            outline=badge_outline,
            width=2 if badge_outline else 0,
        )
        draw.text((cursor_x + badge_pad_x, badge_y + 2), role_badge, fill=badge_text_fill, font=BADGE_FONT)
        cursor_x += badge_w + 18
    else:
        cursor_x = NAME_X + int(NAME_FONT.getlength(character)) + NAME_TIME_SPACING

    # ── Timestamp ─────────────────────────────────────────────────────────────
    draw.text((cursor_x, TIME_Y + y_off), timestamp_str, fill=TIME_COLOR, font=TIME_FONT)

    # ── Message lines + attachments + reactions ───────────────────────────────
    y_cursor = TEXT_Y_START + y_off
    flat_lines: list[str] = []
    last_msg_y_start = y_cursor
    last_msg_h = LINE_HEIGHT
    last_msg_max_w = 240

    for idx_m, item in enumerate(prepared):
        msg_y_begin = y_cursor
        jumbo = item['jumbo']
        font = JUMBO_FONT if jumbo else MSG_FONT
        lh = item['lh']
        msg_lines = item['wrapped']

        for l_idx, line in enumerate(msg_lines):
            flat_lines.append(line)
            is_muted_note = bool(item.get('is_deleted_placeholder'))
            text_fill = (148, 155, 164) if is_muted_note else MSG_COLOR
            _draw_styled_line(canvas, draw, line, TEXT_X, y_cursor, font, text_fill, jumbo=jumbo)
            if item.get('edited') and l_idx == len(msg_lines) - 1:
                lw = int(font.getlength(_clean_message_text(line)))
                draw.text((TEXT_X + lw + 14, y_cursor + 12), '(edited)', fill=(148, 155, 164), font=BADGE_FONT)
            y_cursor += lh

        if item['attach_img'] is not None:
            att = item['attach_img']
            canvas.paste(att, (TEXT_X, y_cursor + 8), att)
            y_cursor += att.height + 24

        if item.get('reactions'):
            _draw_reactions_row(canvas, draw, item['reactions'], TEXT_X, y_cursor + 6)
            y_cursor += REACT_ROW_HEIGHT

        if idx_m == len(prepared) - 1:
            last_msg_y_start = msg_y_begin
            last_msg_h = max(lh, y_cursor - msg_y_begin)
            text_w = max((int(font.getlength(_clean_message_text(l))) for l in msg_lines), default=0)
            att_w = item['attach_img'].width if item['attach_img'] is not None else 0
            last_msg_max_w = max(240, text_w, att_w)

    if typing_char:
        _draw_typing_footer(draw, typing_char, canvas_h - TYPING_BAR_HEIGHT)

    # ── Word coordinate map (for CUT-ZOOM) ────────────────────────────────────
    word_coords = _measure_word_positions(flat_lines, MSG_FONT, TEXT_X, TEXT_Y_START + y_off, LINE_HEIGHT)

    # ── Bounding box of newest message (for smart zoom anchoring) ─────────────
    if len(prepared) <= 1:
        bbox_y = max(HEADER_HEIGHT, NAME_Y + y_off - 8)
        bbox_h = max(last_msg_h + (TEXT_Y_START - NAME_Y) + 16, AVATAR_SIZE)
    else:
        bbox_y = max(HEADER_HEIGHT, last_msg_y_start - 12)
        bbox_h = last_msg_h + 24
    bbox_x = AVATAR_X
    bbox_w = min(CANVAS_WIDTH - AVATAR_X, max(360, (TEXT_X - AVATAR_X) + last_msg_max_w + 40))
    latest_msg_bbox = [int(bbox_x), int(bbox_y), int(bbox_w), int(bbox_h)]

    if return_bbox:
        return canvas, word_coords, latest_msg_bbox
    return canvas, word_coords


# ──────────────────────────── Frame generator ─────────────────────────────────

def generate_frames(
    parsed_lines: list,
    output_dir: str | Path = 'data/output/frames',
    init_hour: int = 9,
    init_minute: int = 0,
    time_step_seconds: int = 30,
    video_name: str | None = None,
) -> list[dict]:
    """
    Iterates over parsed script lines, renders PNG frames, and returns metadata
    list to be fed into TimelineLogger.

    Standalone SFX-only lines (e.g. '[SFX: windows-crash.mp3] [BLINK]' with no
    character prefix) are merged onto the PREVIOUS frame rather than creating a
    bogus 'Narrator' chat frame.

    Args:
        video_name: Name of the per-video subfolder under assets/profile_pictures/videos/.
                    If provided, profile pictures are resolved from the global pool
                    scoped to that video.  Pass None to fall back to colored initials.
    """
    from .sync_profiles import (
        get_video_pic_dict,
        get_global_pic_path,
        sync_video,
        auto_fetch_missing_characters,
        fetch_character_avatar,
        find_existing_avatar,
        _load_global_dict,
        _save_global_dict,
    )

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # ── Auto-fetch missing character avatars before rendering ──────────────────
    script_chars = set()
    for pl in parsed_lines:
        if pl.character:
            script_chars.add(pl.character)
        if getattr(pl, 'reply_char', None):
            script_chars.add(pl.reply_char)
        for vm in (getattr(pl, 'vc_members', None) or []):
            script_chars.add(vm)
    if script_chars:
        auto_fetch_missing_characters(script_chars, video_name=video_name, verbose=False)

    # ── Auto-sync the video folder before rendering ────────────────────────────
    if video_name:
        print(f'  [PROFILES] Syncing profile pictures for video: "{video_name}"')
        gd = _load_global_dict()
        sync_video(video_name, gd, verbose=False)
        _save_global_dict(gd)

    profpic_cache: dict[str, Optional[Image.Image]] = {}

    def load_pic(name: str) -> Optional[Image.Image]:
        if name in profpic_cache:
            return profpic_cache[name]

        # 1. Smart lookup across local video folder & global pool (case-insensitive + fuzzy)
        existing = find_existing_avatar(name, video_name=video_name)
        if existing and existing.is_file():
            try:
                img = Image.open(existing).convert('RGBA')
                profpic_cache[name] = img
                return img
            except Exception as e:
                print(f'  [PROFILES] Warning: Failed to open {existing}: {e}')

        # 2. Dynamic on-the-fly fetch fallback via Anime API
        target_dir = (Path('Videos') / video_name / 'Assets' / 'profile_pictures') if video_name else Path('assets/profile_pictures/global')
        fetched = fetch_character_avatar(name, dest_dir=target_dir, verbose=False)
        if fetched and fetched.is_file():
            try:
                img = Image.open(fetched).convert('RGBA')
                profpic_cache[name] = img
                print(f'  [PROFILES] Dynamically fetched avatar for "{name}"')
                return img
            except Exception as e:
                print(f'  [PROFILES] Warning: Failed to open fetched avatar {fetched}: {e}')

        profpic_cache[name] = None
        return None

    current_time      = datetime.datetime(2024, 1, 1, init_hour, init_minute, 0)
    msg_number        = 1
    frame_meta: list[dict] = []
    current_character: Optional[str] = None
    current_chain:     list[dict]    = []
    current_reply_info: Optional[dict] = None
    current_channel:   str           = '# general'
    current_is_dm:     bool          = False
    roles: dict[str, tuple[Optional[str], Optional[str]]] = {}
    last_msg_by_char: dict[str, str] = {}
    last_system_snapshot: Optional[dict] = None
    # Collect PLAY span directives as they appear; resolved after the full loop.
    play_span_directives: list[dict] = []

    from .parse_script import ParsedLine, calc_duration  # noqa: F401

    def _next_ts(time_override: Optional[str] = None) -> str:
        if time_override:
            return _apply_time_override(time_override)
        hour_12 = current_time.hour % 12 or 12
        ampm    = 'AM' if current_time.hour < 12 else 'PM'
        return f'Today at {hour_12}:{current_time.minute:02d} {ampm}'

    def _emit_typing_frame(typing_char: str, dur: float, sfx: Optional[str], no_sfx: bool, fade_in: bool = False, fade_out: bool = False) -> None:
        nonlocal msg_number, current_time
        ts = _next_ts()
        fname = f'{msg_number:03d}_typing.png'
        frame_path = out / fname
        if current_character and current_chain:
            r_col, r_bdg = roles.get(current_character.lower(), (None, None))
            canvas, wc, bbox = render_frame(
                current_character,
                list(current_chain),
                ts,
                load_pic(current_character),
                channel_name=current_channel,
                is_dm=current_is_dm,
                role_color=r_col,
                role_badge=r_bdg,
                reply_info=current_reply_info,
                typing_char=typing_char,
                return_bbox=True,
            )
        else:
            canvas, wc, bbox = render_system_frame(
                f'Connected to {current_channel}',
                ts,
                channel_name=current_channel,
                is_dm=current_is_dm,
                typing_char=typing_char,
            )
        canvas.save(frame_path)
        frame_meta.append({
            'filename': fname,
            'duration': dur,
            'sfx': sfx,
            'no_sfx': no_sfx,
            'fade_in': fade_in,
            'fade_out': fade_out,
            'frame_type': 'typing',
            'typing_char': typing_char,
            'typing_bar_y': canvas.height - TYPING_BAR_HEIGHT,
            'word_coords': wc,
            'latest_msg_bbox': bbox,
            'canvas_width': CANVAS_WIDTH,
            'play_spans': None,
        })
        print(f'  Saved {fname}  [TYPING: {typing_char} ({dur:.2f}s)]')
        msg_number += 1

    def _apply_time_override(time_str: str) -> str:
        nonlocal current_time
        clean_t = time_str.strip()
        m_12 = _re.match(r'^(\d{1,2}):(\d{2})\s*(AM|PM)$', clean_t, _re.IGNORECASE)
        m_24 = _re.match(r'^(\d{1,2}):(\d{2})$', clean_t)
        if m_12:
            hr = int(m_12.group(1)) % 12
            mn = int(m_12.group(2))
            if m_12.group(3).upper() == 'PM':
                hr += 12
            current_time = current_time.replace(hour=hr, minute=mn)
            return f'Today at {int(m_12.group(1))}:{mn:02d} {m_12.group(3).upper()}'
        if m_24:
            hr = int(m_24.group(1)) % 24
            mn = int(m_24.group(2))
            current_time = current_time.replace(hour=hr, minute=mn)
            h12 = hr % 12 or 12
            ap = 'AM' if hr < 12 else 'PM'
            return f'Today at {h12}:{mn:02d} {ap}'
        return clean_t

    for pl in parsed_lines:
        # ── Channel / DM / Role / Time directives ─────────────────────────────
        if pl.frame_type in ('channel', 'dm'):
            current_channel = pl.channel_name or '# general'
            current_is_dm = (pl.frame_type == 'dm')
            current_character = None
            current_chain = []
            current_reply_info = None
            continue

        if pl.frame_type == 'role':
            if pl.role_char:
                roles[pl.role_char.lower()] = (pl.role_color, pl.role_badge)
            continue

        if pl.frame_type == 'time_jump':
            if pl.time_override:
                _apply_time_override(pl.time_override)
            continue

        # ── Standalone [TYPING: Char FOR: N] ──────────────────────────────────
        if pl.frame_type == 'typing':
            _emit_typing_frame(
                pl.typing_char or 'User',
                pl.duration,
                pl.sfx,
                pl.no_sfx,
                fade_in=pl.fade_in,
                fade_out=pl.fade_out,
            )
            continue

        # ── Standalone [SYSTEM: text] ─────────────────────────────────────────
        if pl.frame_type == 'system':
            ts = _next_ts(getattr(pl, 'time_override', None))
            fname = f'{msg_number:03d}_sys.png'
            canvas, wc, bbox = render_system_frame(
                pl.system_text or '',
                ts,
                channel_name=current_channel,
                is_dm=current_is_dm,
            )
            canvas.save(out / fname)
            frame_meta.append({
                'filename': fname,
                'duration': pl.duration,
                'sfx': pl.sfx,
                'zoom': pl.zoom,
                'shake': pl.shake,
                'cut_zoom': pl.cut_zoom,
                'small_transition': pl.small_transition,
                'big_transition': pl.big_transition,
                'blink': pl.blink,
                'no_sfx': pl.no_sfx,
                'slow_zoom': pl.slow_zoom,
                'fade_in': pl.fade_in,
                'fade_out': pl.fade_out,
                'frame_type': 'system',
                'word_coords': wc,
                'latest_msg_bbox': bbox,
                'canvas_width': CANVAS_WIDTH,
                'play_spans': None,
                'effect': pl.effect,
                'effect_start': pl.effect_start,
                'effect_duration': pl.effect_duration,
            })
            print(f'  Saved {fname}  [SYSTEM] "{(pl.system_text or "")[:45]}"')
            current_time += datetime.timedelta(seconds=time_step_seconds)
            msg_number += 1
            current_character = None
            current_chain = []
            current_reply_info = None
            continue

        # ── Standalone [VC-JOIN: ...] ─────────────────────────────────────────
        if pl.frame_type == 'vc_join':
            fname = f'{msg_number:03d}_vc.png'
            canvas, wc, bbox = render_vc_frame(
                pl.vc_members or [],
                pl.vc_speaking or [],
                pl.vc_muted or [],
                load_pic,
                channel_name=current_channel if not current_is_dm else f'{current_channel} Call',
            )
            canvas.save(out / fname)
            frame_meta.append({
                'filename': fname,
                'duration': pl.duration,
                'sfx': pl.sfx,
                'zoom': pl.zoom,
                'shake': pl.shake,
                'cut_zoom': pl.cut_zoom,
                'small_transition': pl.small_transition,
                'big_transition': pl.big_transition,
                'blink': pl.blink,
                'no_sfx': pl.no_sfx,
                'slow_zoom': pl.slow_zoom,
                'fade_in': pl.fade_in,
                'fade_out': pl.fade_out,
                'frame_type': 'vc_join',
                'word_coords': wc,
                'latest_msg_bbox': bbox,
                'canvas_width': CANVAS_WIDTH,
                'play_spans': None,
                'effect': pl.effect,
                'effect_start': pl.effect_start,
                'effect_duration': pl.effect_duration,
            })
            print(f'  Saved {fname}  [VC-JOIN] {", ".join(pl.vc_members or [])}')
            msg_number += 1
            current_character = None
            current_chain = []
            current_reply_info = None
            continue

        # ── Standalone [REACT: ...] attaching reactions onto last message ─────
        if pl.frame_type == 'react_only':
            if current_character and current_chain:
                current_chain[-1]['reactions'] = pl.reactions
                ts = _next_ts()
                r_col, r_bdg = roles.get(current_character.lower(), (None, None))
                canvas, wc, bbox = render_frame(
                    current_character,
                    list(current_chain),
                    ts,
                    load_pic(current_character),
                    channel_name=current_channel,
                    is_dm=current_is_dm,
                    role_color=r_col,
                    role_badge=r_bdg,
                    reply_info=current_reply_info,
                    return_bbox=True,
                )
                fname = f'{msg_number:03d}_react.png'
                canvas.save(out / fname)
                frame_meta.append({
                    'filename': fname,
                    'duration': pl.duration,
                    'sfx': pl.sfx,
                    'zoom': pl.zoom,
                    'shake': pl.shake,
                    'cut_zoom': pl.cut_zoom,
                    'small_transition': pl.small_transition,
                    'big_transition': pl.big_transition,
                    'blink': pl.blink,
                    'no_sfx': pl.no_sfx,
                    'slow_zoom': pl.slow_zoom,
                    'fade_in': pl.fade_in,
                    'fade_out': pl.fade_out,
                    'frame_type': 'chat',
                    'word_coords': wc,
                    'latest_msg_bbox': bbox,
                    'canvas_width': CANVAS_WIDTH,
                    'play_spans': None,
                    'effect': pl.effect,
                    'effect_start': pl.effect_start,
                    'effect_duration': pl.effect_duration,
                })
                print(f'  Saved {fname}  [REACT] popped onto {current_character}')
                msg_number += 1
            continue
        # ── SFX-only line (e.g. standalone [SFX: windows-crash.mp3] [BLINK]) ──
        # Attach SFX/BLINK to the most recent real frame instead of creating
        # a bogus Narrator chat frame.
        if pl.frame_type == 'sfx_only':
            if frame_meta:
                last = frame_meta[-1]
                # Merge all truthy tags from the standalone line onto the previous frame
                if pl.sfx: last['sfx'] = pl.sfx
                if pl.zoom: last['zoom'] = pl.zoom
                if pl.shake: last['shake'] = pl.shake
                if pl.cut_zoom: last['cut_zoom'] = pl.cut_zoom
                if pl.small_transition: last['small_transition'] = True
                if pl.big_transition: last['big_transition'] = True
                if pl.blink: last['blink'] = True
                if pl.no_sfx: last['no_sfx'] = True
                if pl.slow_zoom: last['slow_zoom'] = True
                if pl.fade_in: last['fade_in'] = True
                if pl.fade_out: last['fade_out'] = True
                if pl.effect:
                    last['effect'] = pl.effect
                    last['effect_start'] = pl.effect_start
                    last['effect_duration'] = pl.effect_duration
                print(f'  [TAGS-ONLY] Merged standalone tags onto last frame ({last["filename"]})')
            else:
                print(f'  [WARN] SFX-only line at start of script — no previous frame to attach to')
            continue

        # ── PLAY span directive — collect for post-processing ─────────────────
        if pl.frame_type == 'play_span':
            # Resolve relative 'FOR' syntax into absolute 'ss' indices
            f_ss = pl.play_from_ss
            t_ss = pl.play_to_ss
            if pl.play_for_count is not None:
                f_ss = msg_number   # starts at the next available screenshot
                t_ss = msg_number + pl.play_for_count - 1
            
            play_span_directives.append({
                'file':         pl.play_file,
                'from_ss':      f_ss,
                'to_ss':        t_ss,
                'start_offset': pl.play_start,
                'end_offset':   pl.play_end,
            })
            end_str = f'{pl.play_end}s' if pl.play_end is not None else 'None'
            print(f'  [PLAY] Collected span: "{pl.play_file}" ss{f_ss}->ss{t_ss} '
                  f'start={pl.play_start}s end={end_str}')
            continue

        # ── Image insert ──────────────────────────────────────────────────────
        if pl.frame_type == 'image':
            filename = f'{msg_number:03d}_IMAGE_{pl.image_file}'
            frame_meta.append({
                'filename':         filename,
                'duration':         pl.duration,
                'sfx':              pl.sfx,
                'zoom':             pl.zoom,
                'cut_zoom':         pl.cut_zoom,
                'small_transition': pl.small_transition,
                'big_transition':   pl.big_transition,
                'blink':            pl.blink,
                'no_sfx':          pl.no_sfx,
                'slow_zoom':        pl.slow_zoom,
                'fade_in':          pl.fade_in,
                'fade_out':         pl.fade_out,
                'frame_type':       'image',
                'image_source':     pl.image_file,
                'word_coords':      {},
                'canvas_width':     CANVAS_WIDTH,
                'play_spans':       None,
                'effect':           pl.effect,
                'effect_start':     pl.effect_start,
                'effect_duration':  pl.effect_duration,
            })
            msg_number       += 1
            current_character = None
            current_chain     = []
            continue

        # ── Chat frame ────────────────────────────────────────────────────────
        assert pl.frame_type == 'chat'
        assert pl.character is not None

        # Inline [TYPING: Char FOR: N] emits typing clip right before message
        if getattr(pl, 'typing_char', None):
            _emit_typing_frame(pl.typing_char, getattr(pl, 'typing_duration', 1.6), None, pl.no_sfx)

        # Reply bar resets chain so connector sits above the speaker's avatar
        reply_info = None
        if getattr(pl, 'reply_char', None):
            r_char = pl.reply_char
            r_snip = getattr(pl, 'reply_snippet', None) or last_msg_by_char.get(r_char.lower(), '...')
            r_col, _ = roles.get(r_char.lower(), (None, None))
            reply_info = {
                'char': r_char,
                'snippet': r_snip,
                'profpic': load_pic(r_char),
                'role_color': r_col,
            }
            current_character = pl.character
            current_chain = []
            current_reply_info = reply_info
        elif pl.character != current_character:
            current_character = pl.character
            current_chain     = []
            current_reply_info = None

        attach_resolved = None
        if getattr(pl, 'attach_file', None):
            ap = resolve_image_path(pl.attach_file, video_name)
            if ap.exists():
                attach_resolved = str(ap)

        msg_text = pl.text or ''
        msg_item = {
            'text': msg_text,
            'edited': False,
            'reactions': getattr(pl, 'reactions', None),
            'attach_path': attach_resolved,
            'is_system': False,
        }
        current_chain.append(msg_item)
        if msg_text:
            last_msg_by_char[current_character.lower()] = msg_text

        ts = _next_ts(getattr(pl, 'time_override', None))
        role_color, role_badge = roles.get(current_character.lower(), (None, None))
        profpic = load_pic(current_character)

        def _render_and_record_chat(
            chain_snapshot: list[dict],
            dur: float,
            *,
            sfx_val: Optional[str],
            zoom_val: Optional[str],
            shake_val: Optional[str],
            cut_zoom_val: Optional[str],
            small_t: bool,
            big_t: bool,
            blink_val: bool,
            no_sfx_val: bool,
            slow_z: bool,
            fade_i: bool,
            fade_o: bool,
            eff: Optional[str],
            eff_start: float,
            eff_dur: Optional[float],
            preview_txt: str,
        ) -> None:
            nonlocal msg_number
            is_simple_plain = (
                not current_reply_info
                and all(
                    not it.get('edited') and not it.get('reactions')
                    and not it.get('attach_path') and not it.get('is_deleted_placeholder')
                    for it in chain_snapshot
                )
            )
            fname = f'{msg_number:03d}.png'
            frame_path = out / fname

            if is_simple_plain:
                cache_key_str = (
                    f"v2_1_{current_channel}_{current_is_dm}_{current_character}_"
                    f"{role_color}_{role_badge}_{json.dumps([it['text'] for it in chain_snapshot])}_{ts}"
                )
                cache_key = hashlib.md5(cache_key_str.encode('utf-8')).hexdigest()
                cache_dir = Path('data/output/cache')
                cache_dir.mkdir(parents=True, exist_ok=True)
                cached_file = cache_dir / f"{cache_key}.png"
                cached_word_coords_file = cache_dir / f"{cache_key}.json"
                if cached_file.exists() and cached_word_coords_file.exists():
                    import shutil
                    shutil.copy(cached_file, frame_path)
                    with open(cached_word_coords_file, 'r', encoding='utf-8') as f:
                        cached_meta = json.load(f)
                    word_coords = cached_meta['word_coords']
                    latest_msg_bbox = cached_meta.get('latest_msg_bbox')
                    preview = (preview_txt[:50] if preview_txt else '').encode('ascii', 'replace').decode()
                    print(f'  [CACHE HIT] Saved {fname}  [{current_character}] "{preview}..."')
                else:
                    frame, word_coords, latest_msg_bbox = render_frame(
                        current_character,
                        list(chain_snapshot),
                        ts,
                        profpic,
                        channel_name=current_channel,
                        is_dm=current_is_dm,
                        role_color=role_color,
                        role_badge=role_badge,
                        reply_info=current_reply_info,
                        return_bbox=True,
                    )
                    frame.save(frame_path)
                    frame.save(cached_file)
                    with open(cached_word_coords_file, 'w', encoding='utf-8') as f:
                        json.dump({'word_coords': word_coords, 'latest_msg_bbox': latest_msg_bbox}, f)
                    preview = (preview_txt[:50] if preview_txt else '').encode('ascii', 'replace').decode()
                    print(f'  Saved {fname}  [{current_character}] "{preview}..."')
            else:
                frame, word_coords, latest_msg_bbox = render_frame(
                    current_character,
                    list(chain_snapshot),
                    ts,
                    profpic,
                    channel_name=current_channel,
                    is_dm=current_is_dm,
                    role_color=role_color,
                    role_badge=role_badge,
                    reply_info=current_reply_info,
                    return_bbox=True,
                )
                frame.save(frame_path)
                preview = (preview_txt[:50] if preview_txt else '').encode('ascii', 'replace').decode()
                print(f'  Saved {fname}  [{current_character}] "{preview}..."')

            frame_meta.append({
                'filename':         fname,
                'duration':         dur,
                'sfx':              sfx_val,
                'zoom':             zoom_val,
                'shake':            shake_val,
                'cut_zoom':         cut_zoom_val,
                'small_transition': small_t,
                'big_transition':   big_t,
                'blink':            blink_val,
                'no_sfx':           no_sfx_val,
                'slow_zoom':        slow_z,
                'fade_in':          fade_i,
                'fade_out':         fade_o,
                'frame_type':       'chat',
                'word_coords':      word_coords,
                'latest_msg_bbox':  latest_msg_bbox,
                'canvas_width':     CANVAS_WIDTH,
                'play_spans':       None,
                'effect':           eff,
                'effect_start':     eff_start,
                'effect_duration':  eff_dur,
            })
            msg_number += 1

        if getattr(pl, 'edit_text', None) is not None:
            # Frame A: original message briefly, then Frame B: (edited) swap
            pre_dur = min(1.0, max(0.65, calc_duration(msg_text or 'edit') * 0.75))
            _render_and_record_chat(
                current_chain, pre_dur,
                sfx_val=None, zoom_val=None, shake_val=None, cut_zoom_val=None,
                small_t=False, big_t=False, blink_val=False, no_sfx_val=pl.no_sfx,
                slow_z=False, fade_i=pl.fade_in, fade_o=False,
                eff=None, eff_start=0.0, eff_dur=None, preview_txt=msg_text,
            )
            current_chain[-1] = {
                **current_chain[-1],
                'text': pl.edit_text,
                'edited': True,
            }
            last_msg_by_char[current_character.lower()] = pl.edit_text
            _render_and_record_chat(
                current_chain, pl.duration,
                sfx_val=pl.sfx, zoom_val=pl.zoom, shake_val=pl.shake, cut_zoom_val=pl.cut_zoom,
                small_t=pl.small_transition, big_t=pl.big_transition, blink_val=False if getattr(pl, 'is_delete', False) else pl.blink,
                no_sfx_val=pl.no_sfx, slow_z=pl.slow_zoom, fade_i=False, fade_o=False if getattr(pl, 'is_delete', False) else pl.fade_out,
                eff=pl.effect, eff_start=pl.effect_start, eff_dur=pl.effect_duration,
                preview_txt=f'{pl.edit_text} (edited)',
            )
            if getattr(pl, 'is_delete', False):
                current_chain.pop()
                if not current_chain:
                    current_chain.append({
                        'text': '(Message deleted)',
                        'edited': False,
                        'reactions': None,
                        'attach_path': None,
                        'is_deleted_placeholder': True,
                    })
                _render_and_record_chat(
                    current_chain, 0.85,
                    sfx_val=pl.sfx, zoom_val=None, shake_val=None, cut_zoom_val=None,
                    small_t=False, big_t=False, blink_val=pl.blink,
                    no_sfx_val=pl.no_sfx, slow_z=False, fade_i=False, fade_o=pl.fade_out,
                    eff=None, eff_start=0.0, eff_dur=None, preview_txt='[DELETED]',
                )
                if current_chain and current_chain[-1].get('is_deleted_placeholder'):
                    current_chain = []
                    current_character = None
        elif getattr(pl, 'is_delete', False):
            # Frame A: wild message briefly (0.65s or HOLD), then Frame B: deleted state
            pre_dur = pl.duration if pl.duration != calc_duration(msg_text) else 0.65
            _render_and_record_chat(
                current_chain, pre_dur,
                sfx_val=None, zoom_val=pl.zoom, shake_val=pl.shake, cut_zoom_val=pl.cut_zoom,
                small_t=pl.small_transition, big_t=pl.big_transition, blink_val=False,
                no_sfx_val=pl.no_sfx, slow_z=pl.slow_zoom, fade_i=pl.fade_in, fade_o=False,
                eff=pl.effect, eff_start=pl.effect_start, eff_dur=pl.effect_duration,
                preview_txt=msg_text,
            )
            current_chain.pop()
            if not current_chain:
                current_chain.append({
                    'text': '(Message deleted)',
                    'edited': False,
                    'reactions': None,
                    'attach_path': None,
                    'is_deleted_placeholder': True,
                })
            _render_and_record_chat(
                current_chain, 0.85,
                sfx_val=pl.sfx, zoom_val=None, shake_val=None, cut_zoom_val=None,
                small_t=False, big_t=False, blink_val=pl.blink,
                no_sfx_val=pl.no_sfx, slow_z=False, fade_i=False, fade_o=pl.fade_out,
                eff=None, eff_start=0.0, eff_dur=None, preview_txt='[DELETED]',
            )
            if current_chain and current_chain[-1].get('is_deleted_placeholder'):
                current_chain = []
                current_character = None
        else:
            _render_and_record_chat(
                current_chain, pl.duration,
                sfx_val=pl.sfx, zoom_val=pl.zoom, shake_val=pl.shake, cut_zoom_val=pl.cut_zoom,
                small_t=pl.small_transition, big_t=pl.big_transition, blink_val=pl.blink,
                no_sfx_val=pl.no_sfx, slow_z=pl.slow_zoom, fade_i=pl.fade_in, fade_o=pl.fade_out,
                eff=pl.effect, eff_start=pl.effect_start, eff_dur=pl.effect_duration,
                preview_txt=msg_text or f'[ATTACH: {pl.attach_file}]',
            )

        current_time += datetime.timedelta(seconds=time_step_seconds)

    # ── Post-process: inject play_spans into every relevant frame entry ────────
    # frame_meta is 0-indexed but PLAY uses 1-based ss numbers.
    # Each PLAY span is stamped onto every entry within [from_ss, to_ss] so
    # build_video knows the full span context for timestamp computation.
    if play_span_directives:
        n = len(frame_meta)
        for span in play_span_directives:
            lo = span['from_ss'] - 1        # convert to 0-based index
            hi = span['to_ss'] - 1
            if lo < 0 or hi >= n or lo > hi:
                print(f'  [WARN] PLAY span ss{span["from_ss"]}->ss{span["to_ss"]} is out of range. Clamping to [1, {n}].')
                lo = max(0, min(n - 1, lo))
                hi = max(0, min(n - 1, hi))
            for idx in range(lo, hi + 1):
                if frame_meta[idx]['play_spans'] is None:
                    frame_meta[idx]['play_spans'] = []
                frame_meta[idx]['play_spans'].append(span)
        print(f'  [PLAY] {len(play_span_directives)} span directive(s) injected into timeline.')

    return frame_meta