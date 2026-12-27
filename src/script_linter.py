"""
script_linter.py
----------------
Deterministic quality & syntax linter for Discord Chat Simulation v2.0 scripts.

Usage:
    python src/script_linter.py <script_path> [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from src.config import CONFIG
from src.comedy_memory import load_playbook
from src.parse_script import parse_line, parse_script_metadata

KNOWN_TAG_PREFIXES = {
    'SFX', 'ZOOM', 'SHAKE', 'IMAGE', 'CUT-ZOOM',
    'SMALL-TRANSITION', 'BIG-TRANSITION', 'BLINK', 'NO-SFX',
    'SLOW-ZOOM', 'FADE-IN', 'FADE-OUT', 'HOLD', 'EFFECT', 'PLAY',
    'CHANNEL', 'DM', 'ROLE', 'TIME',
    'TYPING', 'EDIT', 'DELETE', 'REPLY', 'REACT', 'SYSTEM', 'ATTACH', 'VC-JOIN',
}

_BRACKET_TAG_RE = re.compile(r'\[([^\[\]]+)\]')
_SHORT_CLIP_RE = re.compile(r'^\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*$')


def _check_brackets(line: str) -> list[str]:
    """Detects unclosed brackets and unknown [TAG...] names."""
    issues: list[str] = []
    if line.count('[') != line.count(']'):
        issues.append("Unbalanced square brackets '[' / ']'")
        return issues

    for m in _BRACKET_TAG_RE.finditer(line):
        inner = m.group(1).strip()
        key = inner.split(':', 1)[0].strip().upper()
        if key not in KNOWN_TAG_PREFIXES:
            issues.append(f"Unknown tag '[{key}]'")
        # Validate numeric arguments for HOLD and TYPING FOR
        if key == 'HOLD':
            val = inner.split(':', 1)[1].strip() if ':' in inner else ''
            try:
                if float(val) <= 0:
                    issues.append("[HOLD:] duration must be > 0")
            except ValueError:
                issues.append(f"Invalid [HOLD:] value '{val}'")
        if key == 'TYPING' and 'FOR:' in inner.upper():
            m_for = re.search(r'FOR:\s*([^\]]+)', inner, re.IGNORECASE)
            if m_for:
                try:
                    if float(m_for.group(1).strip()) <= 0:
                        issues.append("[TYPING ... FOR:] duration must be > 0")
                except ValueError:
                    issues.append(f"Invalid [TYPING ... FOR:] value '{m_for.group(1).strip()}'")
    return issues


def lint_script(script_path: str | Path) -> dict:
    """
    Runs all deterministic lint checks on a script file.
    Returns structured dict: {passed, errors, warnings, stats}.
    """
    path = Path(script_path)
    errors: list[str] = []
    warnings: list[str] = []

    if not path.exists():
        return {
            "passed": False,
            "errors": [f"Script file not found: {path}"],
            "warnings": [],
            "stats": {},
        }

    raw_lines = path.read_text(encoding='utf-8').splitlines()
    meta = parse_script_metadata(path)

    # 1. Required metadata headers
    required_headers = [
        ('title', '# TITLE:'),
        ('desc', '# DESC:'),
        ('tags', '# TAGS:'),
        ('thumbnail_hook', '# THUMBNAIL_HOOK:'),
        ('short_clip', '# SHORT_CLIP:'),
    ]
    for key, label in required_headers:
        if not meta.get(key):
            errors.append(f"Missing required metadata header: {label}")

    if meta.get('short_clip'):
        m_sc = _SHORT_CLIP_RE.match(meta['short_clip'])
        if not m_sc:
            errors.append(f"Invalid # SHORT_CLIP format '{meta['short_clip']}' (expected 'start-end', e.g. '12-45')")
        else:
            s_t, e_t = float(m_sc.group(1)), float(m_sc.group(2))
            if e_t <= s_t:
                errors.append(f"# SHORT_CLIP end ({e_t}) must be greater than start ({s_t})")

    # 2. Load comedy playbook for banned cliches
    playbook = load_playbook()
    banned_cliches = [c.lower() for c in playbook.get('banned_cliches', []) if c.strip()]
    max_zoom_cooldown = int(CONFIG.get('max_zoom_cooldown_lines', 4))

    last_zoom_visual_idx = None
    last_line_had_boom = False
    visual_idx = 0
    total_duration = 0.0
    zoom_count = 0
    boom_count = 0
    play_span_count = 0

    for lineno, raw in enumerate(raw_lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith('#'):
            continue

        # Bracket & tag syntax checks
        for issue in _check_brackets(stripped):
            errors.append(f"Line {lineno}: {issue}")

        pl = parse_line(stripped)
        if pl is None:
            continue

        if pl.frame_type == 'play_span':
            play_span_count += 1
            continue
        if pl.frame_type in ('channel', 'dm', 'role', 'time_jump'):
            continue

        # Check banned cliches against dialogue/system text
        haystack = " ".join(filter(None, [pl.text, pl.edit_text, pl.system_text])).lower()
        for cliche in banned_cliches:
            if cliche in haystack:
                errors.append(f"Line {lineno}: Contains banned cliché '{cliche}'")

        # Count visual beat & duration
        if pl.frame_type in ('chat', 'image', 'typing', 'system', 'vc_join', 'react_only'):
            visual_idx += 1
            total_duration += float(pl.duration or 0.0)
            if pl.typing_char and pl.frame_type == 'chat':
                total_duration += float(getattr(pl, 'typing_duration', 1.6))
            if pl.edit_text is not None:
                total_duration += 0.75
            if pl.is_delete:
                total_duration += 0.85
            if pl.blink:
                total_duration += 0.5

            # Zoom cooldown enforcement
            has_zoom = any([pl.zoom, pl.cut_zoom, pl.big_transition, pl.small_transition])
            if has_zoom:
                zoom_count += 1
                if last_zoom_visual_idx is not None:
                    gap = visual_idx - last_zoom_visual_idx
                    if gap < max_zoom_cooldown:
                        errors.append(
                            f"Line {lineno}: Zoom fatigue — only {gap} visual beat(s) since previous zoom "
                            f"(minimum cooldown is {max_zoom_cooldown})"
                        )
                last_zoom_visual_idx = visual_idx

            # Consecutive boom.mp3 prevention
            is_boom = bool(pl.sfx and Path(pl.sfx).stem.lower() in ('boom', 'vine_boom'))
            if is_boom:
                boom_count += 1
                if last_line_had_boom:
                    errors.append(f"Line {lineno}: Consecutive boom.mp3 SFX is forbidden")
            last_line_had_boom = is_boom

    if visual_idx == 0:
        errors.append("Script has 0 renderable frames.")

    if total_duration < 45.0:
        warnings.append(f"Estimated runtime {total_duration:.1f}s is under target range (45-75s)")
    elif total_duration > 75.0:
        warnings.append(f"Estimated runtime {total_duration:.1f}s exceeds target range (45-75s)")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "visual_beats": visual_idx,
            "estimated_duration_sec": round(total_duration, 2),
            "zoom_count": zoom_count,
            "boom_count": boom_count,
            "play_span_count": play_span_count,
            "metadata": meta,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Lint a Discord Chat Simulation v2.0 script")
    parser.add_argument("script", help="Path to script .txt file")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output JSON report")
    args = parser.parse_args()

    result = lint_script(args.script)
    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if result["passed"] else "FAIL"
        stats = result["stats"]
        print(f"[LINT {status}] {args.script} | beats={stats.get('visual_beats', 0)} | est={stats.get('estimated_duration_sec', 0)}s")
        for e in result["errors"]:
            print(f"  [ERROR] {e}")
        for w in result["warnings"]:
            print(f"  [WARN]  {w}")

    sys.exit(0 if result["passed"] else 1)


if __name__ == '__main__':
    main()
