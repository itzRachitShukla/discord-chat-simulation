"""
generate_thumbnail.py — Renders multi-character Discord chat snippets for thumbnails.

Supports one or more "Character: message" lines rendered as a stacked conversation,
using the same 1777px-wide canvas as generate_chat.py for pixel-perfect consistency.

Examples:
    # Single character, single message
    python -m src.generate_thumbnail "Zoe: Moving on."

    # Dual-text (two messages, same or different characters)
    python -m src.generate_thumbnail "Zoe: Moving on." "Zoe: Johan Seong."

    # Multi-character conversation
    python -m src.generate_thumbnail "Zack: SMASH. SMASH. SMASH." "Mary: calm down zack."

    # With video profile pictures
    python -m src.generate_thumbnail --video "Video 06" "Zoe: Moving on." "Zoe: Johan Seong."
"""

import sys
import argparse
import json
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from PIL import Image, ImageDraw, ImageFont
from src.generate_chat import (
    CANVAS_WIDTH, AVATAR_SIZE, AVATAR_X, AVATAR_Y,
    NAME_X, NAME_Y, TIME_Y, NAME_TIME_SPACING,
    TEXT_X, TEXT_Y_START, LINE_HEIGHT, BASE_HEIGHT, HEIGHT_PER_EXTRA_LINE,
    NAME_FONT, TIME_FONT, MSG_FONT, JUMBO_FONT,
    BG_COLOR, NAME_COLOR, TIME_COLOR, MSG_COLOR,
    MAX_TEXT_WIDTH, JUMBO_LINE_HEIGHT,
    _name_to_color, _draw_avatar, _wrap_text, _is_emoji_only, _clean_message_text,
)

try:
    from pilmoji import Pilmoji
    from pilmoji.source import TwitterEmojiSource
    _PILMOJI_OK = True
except ImportError:
    _PILMOJI_OK = False

# ─── Spacing between message groups from different characters ─────────────────
GROUP_SPACING = 8   # vertical gap between separate chat blocks (tight, like Discord)


def _parse_line(line: str) -> tuple[str, str]:
    """Parse 'Character: message text' into (character, message)."""
    colon_idx = line.find(':')
    if colon_idx == -1:
        raise ValueError(f"Invalid format: '{line}'. Expected 'Character: message'")
    return line[:colon_idx].strip(), line[colon_idx + 1:].strip()


def _load_profile_pic(name: str, video_name: str | None = None) -> Image.Image | None:
    """Load profile picture for a character with smart alias lookup & API auto-fetch."""
    from src.sync_profiles import find_existing_avatar, fetch_character_avatar
    p = find_existing_avatar(name, video_name=video_name)
    if not p or not p.is_file():
        target_dir = (Path('Videos') / video_name / 'Assets' / 'profile_pictures') if video_name else Path('assets/profile_pictures/global')
        p = fetch_character_avatar(name, dest_dir=target_dir, verbose=False)
    if p and p.is_file():
        try:
            return Image.open(p).convert('RGBA')
        except Exception:
            pass
    return None


def render_thumbnail(
    lines: list[str],
    video_name: str | None = None,
    timestamp: str = "Today at 9:02 AM",
) -> Image.Image:
    """
    Render a multi-line Discord chat snippet as a single image.

    Each line is "Character: message text".
    Consecutive messages from the SAME character are grouped together
    (like Discord's message grouping). Different characters get their
    own avatar + header block.
    """
    # Parse all lines
    entries: list[tuple[str, str]] = [_parse_line(l) for l in lines]

    # Group consecutive messages from the same character
    groups: list[tuple[str, list[str]]] = []
    for char, msg in entries:
        if groups and groups[-1][0] == char:
            groups[-1][1].append(msg)
        else:
            groups.append((char, [msg]))

    # ── First pass: measure total height ──────────────────────────────────────
    total_h = 0
    group_layouts = []  # (char, wrapped_lines_per_msg, block_height, profpic)

    for i, (char, msgs) in enumerate(groups):
        profpic = _load_profile_pic(char, video_name)

        all_wrapped = []
        total_display_lines = 0
        for msg in msgs:
            wrapped = _wrap_text(msg, MSG_FONT, MAX_TEXT_WIDTH)
            all_wrapped.append((msg, wrapped))
            total_display_lines += len(wrapped)

        # Block height = header area + message lines
        # Use a tighter base height for thumbnails (BASE_HEIGHT=206 has extra padding for video frames)
        THUMBNAIL_BASE_HEIGHT = 165
        block_h = THUMBNAIL_BASE_HEIGHT + max(0, total_display_lines - 1) * HEIGHT_PER_EXTRA_LINE
        group_layouts.append((char, all_wrapped, block_h, profpic))
        total_h += block_h

        # Add spacing between groups
        if i < len(groups) - 1:
            total_h += GROUP_SPACING

    # ── Create canvas ─────────────────────────────────────────────────────────
    canvas = Image.new('RGBA', (CANVAS_WIDTH, total_h), BG_COLOR)
    draw = ImageDraw.Draw(canvas)

    # ── Second pass: render each group ────────────────────────────────────────
    y_offset = 0
    for i, (char, all_wrapped, block_h, profpic) in enumerate(group_layouts):
        # Create a sub-canvas for this group
        sub = Image.new('RGBA', (CANVAS_WIDTH, block_h), BG_COLOR)
        sub_draw = ImageDraw.Draw(sub)

        # Avatar
        _draw_avatar(sub, sub_draw, char, profpic)

        # Name
        sub_draw.text((NAME_X, NAME_Y), char, fill=NAME_COLOR, font=NAME_FONT)

        # Timestamp
        name_w = int(NAME_FONT.getlength(char))
        time_x = NAME_X + name_w + NAME_TIME_SPACING
        sub_draw.text((time_x, TIME_Y), timestamp, fill=TIME_COLOR, font=TIME_FONT)

        # Messages
        y_cursor = TEXT_Y_START
        for orig_msg, wrapped_lines in all_wrapped:
            jumbo = _is_emoji_only(orig_msg)
            font = JUMBO_FONT if jumbo else MSG_FONT
            lh = JUMBO_LINE_HEIGHT if jumbo else LINE_HEIGHT

            for line in wrapped_lines:
                clean_l = _clean_message_text(line)
                if _PILMOJI_OK:
                    try:
                        with Pilmoji(sub, source=TwitterEmojiSource) as pilmoji:
                            pilmoji.text((TEXT_X, y_cursor), clean_l, fill=MSG_COLOR, font=font, emoji_position_offset=(0, 2))
                    except Exception:
                        sub_draw.text((TEXT_X, y_cursor), clean_l, fill=MSG_COLOR, font=font)
                else:
                    sub_draw.text((TEXT_X, y_cursor), clean_l, fill=MSG_COLOR, font=font)
                y_cursor += lh

        # Paste sub-canvas onto main canvas
        canvas.paste(sub, (0, y_offset))
        y_offset += block_h

        # Spacing line between groups
        if i < len(group_layouts) - 1:
            y_offset += GROUP_SPACING

    return canvas


def main():
    parser = argparse.ArgumentParser(
        description="Generate a multi-character Discord chat screenshot for thumbnails.",
        epilog='Example: python -m src.generate_thumbnail "Zoe: Moving on." "Zoe: Johan Seong."',
    )
    parser.add_argument(
        'lines', nargs='+',
        help='One or more "Character: message" lines to render.',
    )
    parser.add_argument('--video', type=str, default=None, help='Video name for profile pictures (e.g. "Video 06")')
    parser.add_argument('--time', type=str, default='Today at 9:02 AM', help='Timestamp text')
    parser.add_argument('--output', type=str, default=None, help='Custom output path (default: data/thumbnails/<auto>.png)')

    args = parser.parse_args()

    canvas = render_thumbnail(args.lines, video_name=args.video, timestamp=args.time)

    # Save
    if args.video:
        out_dir = Path("Videos") / args.video / "Assets" / "thumbnails"
    else:
        out_dir = Path("data/thumbnails")
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.output:
        out_path = Path(args.output)
    else:
        # Auto-generate filename from first character
        first_char = args.lines[0].split(':')[0].strip()
        filename = f"{first_char}_snippet.png"
        out_path = out_dir / filename

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    print(f"\n[+] Thumbnail generated! ({canvas.width}x{canvas.height})")
    print(f"[+] Saved to: {out_path}")


if __name__ == "__main__":
    main()
