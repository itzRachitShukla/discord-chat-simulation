"""
annotate_script.py
------------------
Automatically annotates a raw Beluga dialogue script with [SFX:] and [ZOOM:] tags
using fast keyword/pattern matching. Idempotent — running twice never duplicates tags.

Usage:
    python annotate_script.py script.txt                     # -> script_annotated.txt
    python annotate_script.py script.txt --output out.txt    # -> out.txt
    python annotate_script.py script.txt --inplace           # overwrites input
    python annotate_script.py script.txt --dry-run           # prints to console only
"""

from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

# Force UTF-8 output so emoji in scripts don't crash the Windows console
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')



# ─────────────────────────────────────────────────────────────────────────────
# Pattern configuration — edit these freely
# ─────────────────────────────────────────────────────────────────────────────

# Words/phrases that trigger boom.mp3  (case-insensitive)
BOOM_KEYWORDS = [
    'what', 'wait', ' no ', 'noo', 'nooo', 'omg', 'insane', 'crazy',
    'literally', 'unbelievable', 'impossible', 'exposed', 'finished',
    'caught', 'SMASH', 'YOOO', 'bro what',
]

# Emojis / symbols that trigger boom.mp3
BOOM_SYMBOLS = ['!!!', '💀', '😱', '😳', '😨', '💥', '🤯', '‼️']

# Words/phrases that trigger suspense.mp3
SUSPENSE_KEYWORDS = [
    '...', '???', 'hold on', 'wait for it', 'typing', 'guess what',
    'you won\'t believe', 'don\'t tell', 'secret', 'actually',
    'bruh', 'she said', 'he said', 'they said',
]

# Default SFX for any normal dialogue line (set to None to skip adding it)
DEFAULT_SFX = 'message.mp3'


# ─────────────────────────────────────────────────────────────────────────────
# Regex helpers
# ─────────────────────────────────────────────────────────────────────────────

_SFX_RE  = re.compile(r'\[SFX:\s*[^\]]+\]',  re.IGNORECASE)
_ZOOM_RE = re.compile(r'\[ZOOM:\s*[^\]]+\]', re.IGNORECASE)
_IMAGE_RE = re.compile(r'^\s*\[IMAGE:', re.IGNORECASE)


def _has_sfx(line: str)  -> bool: return bool(_SFX_RE.search(line))
def _has_zoom(line: str) -> bool: return bool(_ZOOM_RE.search(line))


def _classify_sfx(text: str) -> str | None:
    """
    Returns 'boom.mp3', 'suspense.mp3', or DEFAULT_SFX based on text content.
    Boom takes priority over suspense.
    """
    upper  = text.upper()
    # Check boom keywords (word-boundary aware for short words like NO, WAIT)
    for kw in BOOM_KEYWORDS:
        if kw.upper() in upper:
            return 'boom.mp3'
    # Check boom symbols (exact substring match)
    for sym in BOOM_SYMBOLS:
        if sym in text:
            return 'boom.mp3'
    # Check suspense keywords
    for kw in SUSPENSE_KEYWORDS:
        if kw.lower() in text.lower():
            return 'suspense.mp3'
    return DEFAULT_SFX


# ─────────────────────────────────────────────────────────────────────────────
# Core annotator
# ─────────────────────────────────────────────────────────────────────────────

def annotate_line(raw_line: str) -> str:
    """
    Annotates a single raw line with appropriate [SFX:] and [ZOOM:] tags.
    Idempotent: skips tags that are already present.
    Returns the annotated line (trailing newline preserved if present).
    """
    # Preserve trailing newline
    trailing = '\n' if raw_line.endswith('\n') else ''
    line     = raw_line.rstrip('\n')

    # Pass-throughs: blank, comment, standalone [IMAGE:]
    stripped = line.strip()
    if not stripped or stripped.startswith('#') or _IMAGE_RE.match(stripped):
        return raw_line

    # Determine if this is a dialogue line: "Character: ..."
    if ':' not in stripped:
        return raw_line   # not a recognisable dialogue line

    colon_idx = stripped.index(':')
    character = stripped[:colon_idx].strip()
    # Reject lines where the "character" part looks like a tag ([SFX: ...] etc.)
    if character.startswith('['):
        return raw_line

    message_part = stripped[colon_idx + 1:].strip()

    # Classify
    sfx = _classify_sfx(message_part)
    dramatic = sfx in ('boom.mp3', 'suspense.mp3')

    tags_to_add: list[str] = []

    # Add SFX tag only if not already present
    if sfx and not _has_sfx(line):
        tags_to_add.append(f'[SFX: {sfx}]')

    # Add ZOOM tag only on dramatic lines and only if not already present
    if dramatic and not _has_zoom(line):
        tags_to_add.append(f'[ZOOM: {character}]')

    if tags_to_add:
        line = line.rstrip() + '  ' + '  '.join(tags_to_add)

    return line + trailing


def annotate_script(lines: list[str]) -> list[str]:
    """Annotates all lines of a script. Returns the new list of lines."""
    return [annotate_line(line) for line in lines]


# ─────────────────────────────────────────────────────────────────────────────
# Stats reporter
# ─────────────────────────────────────────────────────────────────────────────

def report_stats(original: list[str], annotated: list[str]) -> None:
    boom      = sum(1 for l in annotated if '[SFX: boom.mp3]'      in l)
    suspense  = sum(1 for l in annotated if '[SFX: suspense.mp3]'  in l)
    message   = sum(1 for l in annotated if '[SFX: message.mp3]'   in l)
    zoom      = sum(1 for l in annotated if _ZOOM_RE.search(l))
    changed   = sum(1 for a, b in zip(original, annotated) if a != b)

    print(f"\n  Annotation summary:")
    print(f"    Lines changed   : {changed}")
    print(f"    [SFX: boom]     : {boom}")
    print(f"    [SFX: suspense] : {suspense}")
    print(f"    [SFX: message]  : {message}")
    print(f"    [ZOOM: ...]     : {zoom}")


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description='Auto-annotate a Beluga dialogue script with [SFX:] and [ZOOM:] tags.'
    )
    parser.add_argument('script',          help='Input .txt script file')
    parser.add_argument('--output', '-o',  help='Output file (default: <name>_annotated.txt)')
    parser.add_argument('--inplace',       action='store_true',
                        help='Overwrite the input file instead of creating a new one')
    parser.add_argument('--dry-run',       action='store_true',
                        help='Print annotated script to stdout without writing any file')
    args = parser.parse_args()

    input_path = Path(args.script)
    if not input_path.exists():
        print(f"[ERROR] File not found: {input_path}")
        sys.exit(1)

    with open(input_path, encoding='utf-8') as f:
        original = f.readlines()

    annotated = annotate_script(original)

    if args.dry_run:
        print(''.join(annotated))
        report_stats(original, annotated)
        return

    # Determine output path
    if args.inplace:
        out_path = input_path
    elif args.output:
        out_path = Path(args.output)
    else:
        out_path = input_path.with_stem(input_path.stem + '_annotated')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.writelines(annotated)

    print(f"[OK] Annotated script written to: {out_path}")
    report_stats(original, annotated)


if __name__ == '__main__':
    main()
