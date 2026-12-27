"""
test_pipeline.py
----------------
Automated test suite for the Discord Chat Simulation v2.0 pipeline.

Run: python tests/test_pipeline.py
"""

from __future__ import annotations

import json
import shutil
import sys
import time as _time
from pathlib import Path

# Adjust paths so it can be run from project root
sys.path.append(str(Path(__file__).parent.parent))

from src.parse_script import parse_line, calc_duration, parse_script, TimelineLogger, TimelineEntry
from src.generate_chat import generate_frames
from src.build_video import build_video
from src.build_video_parallel import build_video_parallel
from src.script_linter import lint_script


def separator(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)


def _sample_v2_script_text() -> str:
    return """# TITLE: Gojo Leaks Sukuna's Browser History
# DESC: Gojo accidentally posts in general instead of DMs.
# TAGS: jjk, gojo, sukuna, anime discord
# THUMBNAIL_HOOK: GOJO LEAKED IT
# SHORT_CLIP: 0-25
[ROLE: Gojo | #00D2FF | Admin]
[ROLE: Sukuna | #FF3B30 | Muted 4x]
[CHANNEL: #general]
[SYSTEM: Gojo joined the server.]
Gojo: @everyone look at what @Sukuna just searched 💀 [SFX: boom.mp3]
[TYPING: Sukuna FOR: 1.0]
Sukuna: delete that right now [REPLY: Gojo | look at what @Sukuna just searched] [ZOOM: Sukuna]
Sukuna: i will end you [EDIT: i meant have a nice day] [REACT: 💀=47, 🤡=129]
Gojo: bro actually tried to gaslight the chat [ATTACH: amaterasu_flames.jpg]
Gojo: wait i leaked my own tab [DELETE]
[DM: Yuji]
Gojo: yuji help me [HOLD: 1.0]
[VC-JOIN: Gojo, Sukuna, Yuji | SPEAKING: Sukuna | MUTED: Yuji] [HOLD: 1.2]
"""


def _write_timeline(meta: list, tl_path: Path) -> None:
    tl = TimelineLogger(tl_path)
    valid_fields = set(TimelineEntry.__dataclass_fields__.keys())
    for m in meta:
        kwargs = {k: m.get(k) for k in valid_fields if k in m}
        kwargs.setdefault('filename', m['filename'])
        kwargs.setdefault('duration', m['duration'])
        tl.append(TimelineEntry(**kwargs))


# ─────────────────────────────────────────────────────────────────────────────
# TEST 1: Parser (v1 + all v2 tags)
# ─────────────────────────────────────────────────────────────────────────────
def test_parser() -> bool:
    separator("TEST 1: parse_script.py (v1 + v2 tags)")

    # Basic tag stripping
    raw = "Gojo: SMASH!!! [SFX: boom.mp3] [ZOOM: Gojo]"
    pl = parse_line(raw)
    assert pl is not None
    assert pl.character == 'Gojo'
    assert pl.sfx == 'boom.mp3'
    assert pl.zoom == 'Gojo'
    assert 'SFX' not in (pl.text or '')
    print("  [OK] Basic tag stripping")

    # Duration calculation (v2 snappier pacing)
    d_short = calc_duration("k")
    assert d_short == 0.85, f"Expected 0.85s min_duration, got {d_short}"
    d_long = calc_duration("hello world this is a test of snappier pacing")
    assert d_long > 0.85
    print(f"  [OK] Pacing calc: {d_short}s (1 word), {d_long}s (9 words)")

    # v2 UI tags
    p_typing = parse_line("[TYPING: Sukuna FOR: 2.5]")
    assert p_typing and p_typing.frame_type == 'typing' and p_typing.typing_char == 'Sukuna' and p_typing.duration == 2.5

    p_edit = parse_line("Gojo: oops [EDIT: totally planned]")
    assert p_edit and p_edit.edit_text == 'totally planned' and p_edit.text == 'oops'

    p_del = parse_line("Gojo: secret [DELETE]")
    assert p_del and p_del.is_delete is True

    p_rep = parse_line("Yuji: what [REPLY: Gojo | secret]")
    assert p_rep and p_rep.reply_char == 'Gojo' and p_rep.reply_snippet == 'secret'

    p_react = parse_line("Gojo: bruh [REACT: 💀=47, 🤡=129]")
    assert p_react and len(p_react.reactions or []) == 2

    p_sys = parse_line("[SYSTEM: Gojo timed out Megumi.]")
    assert p_sys and p_sys.frame_type == 'system' and 'Megumi' in (p_sys.system_text or '')

    p_att = parse_line("Gojo: look [ATTACH: amaterasu_flames.jpg]")
    assert p_att and p_att.attach_file == 'amaterasu_flames.jpg'

    p_vc = parse_line("[VC-JOIN: Gojo, Sukuna, Yuji | SPEAKING: Sukuna | MUTED: Yuji]")
    assert p_vc and p_vc.frame_type == 'vc_join'
    assert p_vc.vc_members == ['Gojo', 'Sukuna', 'Yuji']
    assert p_vc.vc_speaking == ['Sukuna']
    assert p_vc.vc_muted == ['Yuji']

    p_ch = parse_line("[CHANNEL: #shibuya]")
    assert p_ch and p_ch.frame_type == 'channel' and p_ch.channel_name == '#shibuya'

    p_dm = parse_line("[DM: Sukuna]")
    assert p_dm and p_dm.frame_type == 'dm' and p_dm.channel_name == 'Sukuna'

    assert parse_line("# comment") is None
    assert parse_line("") is None
    print("  [OK] All v2 UI tags parsed cleanly")

    print("\n  [PASS] Parser: ALL TESTS PASSED")
    return True


# ─────────────────────────────────────────────────────────────────────────────
# TEST 2: Frame Generator (all v2 mechanics)
# ─────────────────────────────────────────────────────────────────────────────
def test_generator() -> list:
    separator("TEST 2: generate_chat.py (v2 UI mechanics)")

    test_out = Path('data/output/chat_test')
    if test_out.exists():
        shutil.rmtree(test_out)
    test_out.mkdir(parents=True, exist_ok=True)

    script_path = test_out / 'v2_test_script.txt'
    script_path.write_text(_sample_v2_script_text(), encoding='utf-8')

    pl_list = parse_script(script_path)
    meta = generate_frames(pl_list, output_dir=test_out)

    saved = list(test_out.glob('*.png'))
    types_seen = {m['frame_type'] for m in meta}
    print(f"  PNG files saved:    {len(saved)}")
    print(f"  Frame types seen:   {sorted(types_seen)}")

    assert len(saved) >= 8, f"Expected >= 8 PNGs, got {len(saved)}"
    assert {'chat', 'typing', 'system', 'vc_join'}.issubset(types_seen), f"Missing frame types: {types_seen}"
    assert all(m.get('latest_msg_bbox') for m in meta), "Missing latest_msg_bbox"

    print("\n  [PASS] Generator: ALL TESTS PASSED")
    return meta


# ─────────────────────────────────────────────────────────────────────────────
# TEST 3: Timeline logger
# ─────────────────────────────────────────────────────────────────────────────
def test_timeline(meta: list) -> bool:
    separator("TEST 3: TimelineLogger + timeline.json")

    tl_path = Path('data/output/timeline_test.json')
    _write_timeline(meta, tl_path)

    assert tl_path.exists(), "timeline_test.json not created"
    data = json.loads(tl_path.read_text(encoding='utf-8'))
    assert len(data) == len(meta), f"Expected {len(meta)} entries, got {len(data)}"
    assert any(d.get('frame_type') == 'typing' and d.get('typing_bar_y') for d in data), "Missing typing metadata"

    print(f"  [OK] Entries logged: {len(data)}")
    print("\n  [PASS] Timeline: ALL TESTS PASSED")
    return True


# ─────────────────────────────────────────────────────────────────────────────
# TEST 4: Build video (parallel + sequential audio check)
# ─────────────────────────────────────────────────────────────────────────────
def test_build(meta: list) -> bool:
    separator("TEST 4: build_video_parallel.py (v2 MP4 assembly)")

    tl_path = Path('data/output/timeline_test_build.json')
    _write_timeline(meta, tl_path)

    out_path = Path(f'data/output/videos/test_v2_{int(_time.time())}.mp4')
    build_video_parallel(tl_path, str(out_path), chat_dir='data/output/chat_test', n_workers=2)

    assert out_path.exists(), f"Output video not created: {out_path}"
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"\n  [OK] Parallel MP4 created: {out_path} ({size_mb:.2f} MB)")
    print("\n  [PASS] Build: ALL TESTS PASSED")
    return True


def test_linter() -> bool:
    separator("TEST 5: script_linter.py (syntax & anti-fatigue rules)")

    lint_dir = Path('data/output/lint_test')
    lint_dir.mkdir(parents=True, exist_ok=True)

    bad = lint_dir / 'bad_test.txt'
    bad.write_text(
        "# TITLE: Bad\n"
        "Gojo: bro is cooked [ZOOM: Gojo] [SFX: boom.mp3]\n"
        "Sukuna: wait [ZOOM: Sukuna] [SFX: boom.mp3]\n",
        encoding='utf-8',
    )
    res_bad = lint_script(bad)
    assert not res_bad['passed'], "Expected bad script to fail linter"

    good = Path('data/output/chat_test/v2_test_script.txt')
    assert good.exists(), "Expected v2_test_script.txt from test_generator"
    res_good = lint_script(good)
    assert res_good['passed'], f"Expected v2_test_script.txt to pass linter: {res_good['errors']}"
    print(f"  [OK] Linter rejected invalid script & passed v2 script ({res_good['stats']['visual_beats']} beats)")
    print("\n  [PASS] Linter: ALL TESTS PASSED")
    return True


if __name__ == '__main__':
    passed = 0
    total = 5

    try:
        test_parser()
        passed += 1
    except Exception as e:
        print(f"\n  [FAIL] Parser test FAILED: {e}")
        import traceback; traceback.print_exc()

    meta = []
    try:
        meta = test_generator()
        passed += 1
    except Exception as e:
        print(f"\n  [FAIL] Generator test FAILED: {e}")
        import traceback; traceback.print_exc()

    try:
        test_timeline(meta)
        passed += 1
    except Exception as e:
        print(f"\n  [FAIL] Timeline test FAILED: {e}")
        import traceback; traceback.print_exc()

    try:
        test_build(meta)
        passed += 1
    except Exception as e:
        print(f"\n  [FAIL] Build test FAILED: {e}")
        import traceback; traceback.print_exc()

    try:
        test_linter()
        passed += 1
    except Exception as e:
        print(f"\n  [FAIL] Linter test FAILED: {e}")
        import traceback; traceback.print_exc()

    print(f"\n{'='*60}")
    print(f"  RESULTS: {passed}/{total} tests passed")
    print('='*60)
    sys.exit(0 if passed == total else 1)
