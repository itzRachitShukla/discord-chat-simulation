# Architecture — Discord Chat Simulation (v2.0)

> **Guide for AI Code Reviewers (e.g., Gemini 4 Neon):** This document maps the **source code** of the repository and explicitly lists every asset, cache, generated media folder, and credential file to **ignore** so you only read the code that matters.

---

## 1. Reader Scope: What to Read vs. What to Ignore

### ✅ READ These Files (Complete Codebase Map)

| Category | Exact Paths | Size |
| :--- | :--- | :--- |
| **Root Orchestration & Config** | `main.py`, `server.py`, `config.json`, `requirements.txt`, `.env.example`, `.gitignore`, `auth_youtube.py`, `auth_server.py`, `run_creative.ps1`, `upload_batch.bat` | ~590 lines total |
| **Core Pipeline (`src/`)** | `config.py`, `video_manager.py`, `parse_script.py`, `generate_chat.py`, `build_video.py`, `build_video_parallel.py` | ~4,380 lines |
| **Asset Resolution (`src/`)** | `sync_profiles.py`, `sync_sfx.py` | ~824 lines |
| **Quality & Memory (`src/`)** | `script_linter.py`, `comedy_memory.py`, `annotate_script.py` | ~646 lines |
| **Thumbnails & Shorts (`src/`)** | `chat_snippet.py`, `generate_thumbnail.py`, `compose_thumbnail.py`, `shorts_exporter.py` | ~626 lines |
| **Publishing & Queue (`src/`)** | `youtube_uploader.py`, `queue_manager.py`, `upload_batch.py`, `capture_auth_and_upload.py` | ~966 lines |
| **Tests (`tests/`)** | `tests/test_pipeline.py` | 266 lines |
| **Web Playground (`Website View/`)** | `package.json`, `vite.config.ts`, `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`, `tailwind.config.js`, `postcss.config.js`, `index.html`, `src/App.tsx`, `src/main.tsx`, `src/index.css`, `src/App.css` | ~529 lines |
| **Agent Skill (`.agents/`)** | `.agents/skills/anime-video-factory/SKILL.md`, `.agents/skills/anime-video-factory/references/tag-syntax.md`, `.agents/skills/anime-video-factory/references/comedy-engines.md` | 164 lines |
| **State Schemas & Current Docs** | `data/comedy_playbook.json`, `data/queue_state.json`, `docs/AUTOMATION_SETUP.md` | ~60 lines |

### 🚫 IGNORE These Files & Directories (Assets, Media, Caches, Secrets, Legacy)

| Path | Contents | Scale on Disk | Why Ignore |
| :--- | :--- | :--- | :--- |
| `assets/images/` | Insert images (`global/`, `videos/`) | 44 files (4.7 MB) | Binary image assets |
| `assets/profile_pictures/` | Character avatars (`global/`, `global_dict.json`) | 421 files (50.8 MB) | Binary avatar pool + generated index |
| `assets/sfx/` | Sound effects & BGM (`global/`, `videos/`) | 48 files (3.5 MB) | Binary audio assets |
| `assets/fonts/` | `whitneybook.otf`, `whitneymedium.otf` | 2 files (0.1 MB) | Binary font files |
| `assets/effects/`, `assets/scripts/` | Custom overlay / script slots | 0 files | Empty asset drop folders |
| `assets/client_secret.json`, `assets/youtube_token.json`, `assets/auth_url.txt`, `.env` | OAuth2 secrets, tokens, webhook URL | ~1.7 KB | **Secrets / credentials** — never read or expose |
| `data/output/` | `cache/` (MD5 PNG/JSON + emojis), `frames/`, `videos/`, test outputs, `timeline*.json` | 8,094 files (221.5 MB) | Generated render artifacts & caches |
| `data/input/`, `data/thumbnails/`, `data/topics_tracker.txt` | Sample scripts, generated snippets, topic log | ~31 KB | Content data, not source code |
| `Videos/` | Per-project output workspaces (`--video "<Name>"`) | 0 entries (populated at runtime) | Generated video projects & media |
| `Video 11/`, `Video 12/`, `Video 13/`, `sakura_uchiha_script_video11.md` | Legacy standalone script files | 4 files | Historical scripts, not code |
| `Website View/node_modules/`, `Website View/dist/`, `Website View/package-lock.json`, `Website View/public/`, `Website View/src/assets/` | NPM packages, lockfile, SVG/PNG starter assets | ~72 KB+ lockfile + deps | Third-party / static frontend assets |
| `tests/testing.ipynb` | Exploratory notebook | 83 KB | Scratch notebook (non-canonical) |
| `scratch/`, `__pycache__/` | Temp test files & Python bytecode | 3+ files | Scratch / build artifacts |
| `docs/Junk/`, `docs/PROJECT_ARCHITECTURE.md`, `docs/AI_SCRIPT_GENERATOR_PROMPT.md`, `docs/AUTOMATED_VIDEO_MAKER_INSTRUCTIONS.md`, `docs/THUMBNAIL_FORMULA_GUIDE.md` | Superseded v1 docs & prompt templates | ~1,400 lines | Outdated v1 documentation (this file replaces `docs/PROJECT_ARCHITECTURE.md`) |

### Copy-Paste Ignore Pattern Block

```gitignore
# Binary assets & media
assets/**
!assets/.gitkeep
Videos/**
Video 11/
Video 12/
Video 13/
scratch/
data/output/**
data/input/**
data/thumbnails/**
data/topics_tracker.txt
*.png
*.jpg
*.jpeg
*.jfif
*.webp
*.gif
*.bmp
*.svg
*.mp3
*.wav
*.mp4
*.webm
*.otf
*.ttf

# Secrets & local state
.env
assets/client_secret.json
assets/youtube_token.json
assets/auth_url.txt

# Generated / third-party / legacy
__pycache__/
*.py[cod]
Website View/node_modules/
Website View/dist/
Website View/package-lock.json
Website View/public/
Website View/src/assets/
tests/testing.ipynb
docs/Junk/
docs/PROJECT_ARCHITECTURE.md
sakura_uchiha_script_video11.md
```

---

## 2. System Overview & Design Constraints

**Discord Chat Simulation v2.0** is a deterministic Python video-production engine paired with a React playground and an Antigravity Agent Skill. It turns plain-text Discord skit scripts into:
- **1280×720 @ 24fps MP4** videos (Discord dark theme, role badges, replies, edits, deletes, animated typing indicators, reactions, inline attachments, `@everyone` highlights, Voice Channel call grids, camera punch/ease zooms, procedural NumPy VFX, auto-ducked BGM).
- **1280×720 PNG** thumbnails (composited chat snippet + 3D Impact header over optional `base.png`).
- **1080×1920 @ 24fps MP4** YouTube Shorts sliced from `# SHORT_CLIP: start-end`.
- **Scheduled YouTube uploads** (`privacyStatus="private"` + `publishAt` RFC 3339 UTC) on a rolling 3-day buffer (6 videos = 2/day).

### Strict Architectural Constraints
1. **Zero external LLM API calls in Python** — No `google-genai` / `OPENAI_API_KEY` / `GEMINI_API_KEY`. Python stays 100% deterministic and local. Creative writing, lore research, self-critique, and base thumbnail artwork are executed by **Antigravity** via `.agents/skills/anime-video-factory/SKILL.md`.
2. **Zero YouTube Analytics API** — Only `youtube.upload` and `youtube.force-ssl` scopes are used. Feedback loops run locally via `data/comedy_playbook.json` (`--playbook-summary` / `--rate`).
3. **Backward compatibility** — Existing v1 scripts and `Website View/` continue to work unchanged.

---

## 3. High-Level Pipeline & Data Flow

```mermaid
flowchart TD
    subgraph Entry["Entry Points"]
        CLI["main.py (CLI)"]
        WebUI["Website View/src/App.tsx\n(React/Vite Playground)"]
        Bridge["server.py (HTTPServer :8000)"]
        Skill[".agents/skills/anime-video-factory/\nSKILL.md (Creative Brain)"]
    end

    WebUI -->|"POST /api/render"| Bridge
    Bridge -->|"writes playground_script.txt"| CLI
    Skill -->|"1. --playbook-summary / --status"| Playbook["src/comedy_memory.py\n(data/comedy_playbook.json)"]
    Skill -->|"2. script_linter.py --json"| Linter["src/script_linter.py"]
    Skill -->|"3. CLI invoke"| CLI

    CLI -->|"--video <Name>"| Proj["src/video_manager.py\n(Videos/<Name>/)"]
    CLI -->|"Step 1"| Parse["src/parse_script.py\n(ParsedLine[] + metadata)"]
    Config["config.json + src/config.py"] --> Parse
    Config --> Gen["src/generate_chat.py\n(PIL + Pilmoji + MD5 cache)"]
    Config --> Par["src/build_video_parallel.py\n(Default: FFmpeg + ThreadPool)"]
    Config --> Seq["src/build_video.py\n(Shared renderer + --sequential)"]

    Parse --> Prof["src/sync_profiles.py\n(local -> global -> AniList/Jikan)"]
    Parse --> Sfx["src/sync_sfx.py\n(aliases -> local -> global -> Myinstants)"]
    Parse --> Gen
    Prof --> Gen
    Gen -->|"PNG frames + word_coords + latest_msg_bbox"| TL["timeline.json\n(TimelineLogger)"]

    TL -->|"Default"| Par
    TL -->|"--sequential"| Seq
    Sfx --> Par
    Sfx --> Seq
    Seq -.->|"shared render_clip_from_entry()"| Par

    Par --> MP4["Main MP4 (1280x720 @ 24fps)"]
    Seq --> MP4

    CLI -->|"--thumbnail"| Snip["src/chat_snippet.py"] --> Comp["src/compose_thumbnail.py"] --> Thumb["thumbnail.png"]
    CLI -->|"--shorts"| Short["src/shorts_exporter.py"] --> ShortMP4["short.mp4 (1080x1920 @ 24fps)"]

    MP4 --> Queue["src/queue_manager.py\n(data/queue_state.json)"]
    ShortMP4 --> Queue
    Thumb --> Queue
    Queue -->|"publishAt RFC 3339 UTC"| YT["src/youtube_uploader.py\n(YouTube Data API v3)"]
    Queue -->|"Preview card"| Webhook["Discord Review Webhook (.env)"]
```

---

## 4. Module Dependency Graph (Verified from AST Imports)

```mermaid
flowchart LR
    main["main.py"] --> config["src/config.py"]
    main --> vm["src/video_manager.py"]
    main --> parse["src/parse_script.py"]
    main --> gen["src/generate_chat.py"]
    main --> bvp["src/build_video_parallel.py"]
    main --> bv["src/build_video.py"]
    main --> sp["src/sync_profiles.py"]
    main --> ss["src/sync_sfx.py"]
    main --> cs["src/chat_snippet.py"]
    main --> ct["src/compose_thumbnail.py"]
    main --> se["src/shorts_exporter.py"]
    main --> cm["src/comedy_memory.py"]
    main --> yt["src/youtube_uploader.py"]

    parse --> config
    gen --> config
    gen --> parse
    gen --> sp
    gen --> bv
    bv --> config
    bv --> ss
    bvp --> config
    bvp --> bv
    sp --> parse
    cs --> gen
    cs --> sp
    gt["src/generate_thumbnail.py"] --> cs
    se --> config
    se --> parse
    se --> bv
    sl["src/script_linter.py"] --> config
    sl --> parse
    sl --> cm
    qm["src/queue_manager.py"] --> config
    qm --> parse
    qm --> yt
    yt --> parse
    ub["src/upload_batch.py"] --> yt
    cau["src/capture_auth_and_upload.py"] --> ub
    asrv["auth_server.py"] --> yt
```

Standalone modules (zero internal `src.*` imports): `src/config.py`, `src/video_manager.py`, `src/sync_sfx.py`, `src/comedy_memory.py`, `src/compose_thumbnail.py`, `src/annotate_script.py`, `server.py`, `auth_youtube.py`.

---

## 5. Source Code Inventory

### Root Entry Points
| File | Lines | Purpose |
| :--- | ---: | :--- |
| `main.py` | 307 | Primary CLI orchestrator. Supports `--video`, `--fast`/`--parallel` (default), `--sequential`, `--workers`, `--no-video`, `--thumbnail`, `--shorts`, `--upload-yt` (+ `--yt-*`), `--playbook-summary`, and `--rate`/`--score`/`--note`/`--ban`. |
| `server.py` | 104 | `HTTPServer` on port `8000` with wildcard CORS. `POST /api/render` writes `data/input/playground_script.txt` and synchronously invokes `main.py` via `subprocess.run`. |
| `config.json` | 28 | User-editable runtime defaults merged over `DEFAULT_CONFIG`. |
| `auth_youtube.py` | 32 | Standard `InstalledAppFlow.run_local_server(port=0)` helper writing `assets/youtube_token.json`. |
| `auth_server.py` | 78 | Fixed-port (`localhost:8080`) OAuth2 callback server storing `assets/auth_url.txt` and exchanging token into `assets/youtube_token.json`. |
| `run_creative.ps1` | 27 | PowerShell 1-click wrapper running `python main.py data/input/creative_script.txt --video "$VideoName"`. |
| `upload_batch.bat` | 4 | Batch wrapper invoking `python -u -m src.upload_batch`. |

### `src/` Python Modules
| File | Lines | Key Symbols | Responsibility |
| :--- | ---: | :--- | :--- |
| `src/config.py` | 43 | `DEFAULT_CONFIG`, `load_config()`, `CONFIG` | Loads `config.json` over defaults at import time. |
| `src/video_manager.py` | 155 | `VideoProject`, `list_video_projects()`, `get_or_create_project()` | Creates/manages `Videos/<name>/` (`Assets/*`, `frames/`, `timeline.json`, `runs.json`, timestamped `.mp4`). |
| `src/parse_script.py` | 769 | `ParsedLine`, `TimelineEntry`, `strip_tags()`, `calc_duration()`, `parse_line()`, `parse_script_metadata()`, `parse_script()`, `TimelineLogger` | Regex lexer/parser for all v1 + v2 script tags and `#` metadata headers; JSON append-and-flush timeline logger. |
| `src/generate_chat.py` | 1,463 | `render_frame()`, `render_system_frame()`, `render_vc_frame()`, `generate_frames()` | Renders Discord frames at `1777px` width with Whitney font, Pilmoji cached emojis, role badges, replies, edits, deletes, reactions, `@mention` pills, `@everyone` amber bars, inline rounded attachments, typing footers, VC grids, MD5 frame caching, `latest_msg_bbox`, and `[PLAY:]` span injection. |
| `src/build_video.py` | 897 | `resolve_image_path()`, `resolve_sfx_path()`, `_load_sfx()`, `_build_typing_sfx()`, `_prepare_highres_canvas()`, `_resolve_zoom_target()`, `_crop_highres_frame()`, `render_clip_from_entry()`, `_BUILTIN_EFFECTS`, `_apply_effect()`, `build_video()` | Shared high-res zoom/typing/VFX clip renderer + sequential MoviePy assembler with audio ducking (`make_duck_filter`) and `.with_audio(CompositeAudioClip(all_audio))`. |
| `src/build_video_parallel.py` | 370 | `_snap()`, `_is_simple()`, `_ffmpeg_simple()`, `_ffmpeg_blink()`, `_ffmpeg_concat()`, `_ffmpeg_mux()`, `_moviepy_complex()`, `_render_one()`, `build_video_parallel()` | Default 3-phase builder: `ThreadPoolExecutor` (`min(cpu_count, 8)`) renders static clips via FFmpeg and complex/typing clips via `render_clip_from_entry()`, losslessly concats with FFmpeg, builds MoviePy composite audio (`44.1 kHz` WAV), and muxes to AAC 192k. |
| `src/sync_profiles.py` | 635 | `find_existing_avatar()`, `fetch_character_avatar()`, `auto_fetch_missing_characters()`, `sync_video()`, `sync_all()` | Resolves avatars across video-local folder, local dict, global dict, global pool (`<video>__<file>`), then AniList GraphQL -> Jikan v4 REST API. |
| `src/sync_sfx.py` | 189 | `SFX_ALIASES`, `resolve_sfx_path()`, `fetch_sfx()`, `auto_fetch_missing_sfx()` | Alias lookup -> local `Assets/sfx/` -> global `assets/sfx/global/` -> Myinstants API fetch -> fallback `message.mp3`. |
| `src/chat_snippet.py` | 213 | `render_thumbnail()`, `main()` | Stacked multi-character Discord chat snippet generator reusing `generate_chat.py` geometry/helpers. |
| `src/generate_thumbnail.py` | 7 | Re-exports `render_thumbnail`, `main` | Backward-compatibility wrapper for `src.chat_snippet`. |
| `src/compose_thumbnail.py` | 123 | `_fit_impact_font()`, `_render_fallback_base()`, `make_thumbnail()` | Composites `base.png` (or dark-Discord gradient fallback) + glowing cyan snippet card + auto-fitted 3D yellow `Impact` header (`1280×720` RGB). |
| `src/shorts_exporter.py` | 283 | `parse_short_clip_range()`, `_compose_vertical_frame()`, `export_short()` | Slices `# SHORT_CLIP: start-end` into a `1080×1920` @ 24fps vertical MP4 with animated typing dots, optional top hook banner, SFX, and overlapping `[PLAY:]` BGM. |
| `src/script_linter.py` | 225 | `KNOWN_TAG_PREFIXES`, `_check_brackets()`, `lint_script()` | CLI linter (`--json`) checking metadata headers, tag syntax, numeric args, `banned_cliches`, `max_zoom_cooldown_lines`, consecutive `boom.mp3`, and 45–75s runtime warnings. |
| `src/comedy_memory.py` | 212 | `DEFAULT_PLAYBOOK`, `load_playbook()`, `record_topic()`, `rate_video()`, `get_playbook_summary()` | Manages `data/comedy_playbook.json` (`recent_topics` cap 30, `golden_scripts` cap 15 promoted at score ≥ 8.0, `banned_cliches`, `learned_rules`). |
| `src/annotate_script.py` | 209 | `annotate_line()`, `annotate_script()`, `report_stats()` | Standalone idempotent keyword/emoji auto-tagger appending `[SFX:]` and `[ZOOM:]`. |
| `src/youtube_uploader.py` | 496 | `build_full_description()`, `build_seo_tags()`, `get_authenticated_service()`, `post_first_comment()`, `upload_to_youtube()`, `upload_video_project()` | YouTube Data API v3 resumable chunk uploader (2 MB chunks, 5 retries), 34 fixed hashtags, ≤350-char SEO tag builder, thumbnail upload, first comment, and `publish_at_iso` scheduling (`privacyStatus="private"` + `publishAt`). |
| `src/queue_manager.py` | 312 | `get_next_open_slot()`, `get_queue_status()`, `send_discord_preview()`, `schedule_video()` | Rolling 3-day buffer (`BUFFER_TARGET = 6`) tracked in `data/queue_state.json`; allocates UTC slots, schedules main MP4 + Short (+1h offset), and posts preview cards to `DISCORD_REVIEW_WEBHOOK_URL`. |
| `src/upload_batch.py` | 63 | `main()` | Hardcoded sequential uploader for legacy `"Video 37"`, `"Video 38"`, `"Video 39"`. |
| `src/capture_auth_and_upload.py` | 95 | `OAuthCaptureServer`, `exchange_and_save()`, `main()` | Listens on `localhost:8080` for OAuth code, saves token, and immediately runs `src.upload_batch`. |

### Frontend (`Website View/`), Tests & Skill
| File | Lines | Purpose |
| :--- | ---: | :--- |
| `Website View/src/App.tsx` | 226 | React 19 + TypeScript + Tailwind v4 playground. Client-side `parsePlaygroundScript()` previews `[TYPING]`, `[EDIT:]`, `[DELETE]`, `[ZOOM:]` in-browser and sends raw script text to `http://localhost:8000/api/render` (`fast: true`). |
| `tests/test_pipeline.py` | 266 | 5-stage integration test suite: `test_parser`, `test_generator`, `test_timeline`, `test_build` (parallel MP4), `test_linter`. |
| `.agents/skills/anime-video-factory/SKILL.md` | 100 | 8-step native Antigravity production protocol (memory -> web lore research -> comedy engine -> draft -> ≥8.5 critique -> director pass + lint -> Nano Banana Pro `base.png` -> render/inspect/schedule/record). |
| `.agents/skills/anime-video-factory/references/tag-syntax.md` | 36 | Concise directive syntax reference for the skill. |
| `.agents/skills/anime-video-factory/references/comedy-engines.md` | 28 | Definitions of the 6 comedy engines (`WRONG_CHANNEL_LEAK`, `CANON_COURTROOM`, `ADMIN_POWER_TRIP`, `DEADPAN_MODERN_DRAMA`, `CROSSOVER_INTRUSION`, `FAKE_THEORY_SPIRAL`). |

---

## 6. Configuration & State Schemas

### `config.json` / `src/config.py`
| Key | Default | Used By | Purpose |
| :--- | :--- | :--- | :--- |
| `words_per_second` | `3.9` | `parse_script.py` | Reading-speed pacing for auto frame duration |
| `min_duration` | `0.85` | `parse_script.py` | Floor duration (seconds) for short punchlines |
| `zoom_scale` | `1.35` | `build_video.py` | Scale factor for `[ZOOM:]` |
| `big_transition_scale` | `1.55` | `build_video.py` | Scale factor for `[BIG-TRANSITION]` |
| `small_transition_scale` | `1.08` | `build_video.py` | Scale factor for `[SMALL-TRANSITION]` |
| `default_ping_sound` | `"message.mp3"` | `config.py` | Config key (note: `build_video.py` currently hardcodes `DEFAULT_SFX = 'message.mp3'`) |
| `canvas_width` | `1777` | `generate_chat.py`, `build_video.py` | Native horizontal PNG canvas resolution (px) |
| `audio_ducking_volume` | `0.6` | `build_video.py`, `build_video_parallel.py`, `shorts_exporter.py` | BGM volume multiplier during SFX windows |
| `default_builder` | `"parallel"` | `main.py` | `"parallel"` (default) vs `"sequential"` |
| `zoom_mode` | `"punch"` | `build_video.py` | `"punch"` (instant frame-0 slam) vs `"ease"` (0.16s cubic ease-out) |
| `max_zoom_cooldown_lines` | `4` | `script_linter.py` | Minimum visual beats between zooms |
| `target_anime_pool` | 9 franchises | Skill / planning | Jujutsu Kaisen, One Piece, Demon Slayer, Naruto, Dragon Ball, Bleach, Attack on Titan, Chainsaw Man, Solo Leveling |
| `daily_publish_slots_utc` | `["12:00", "18:00"]` | `queue_manager.py` | Daily RFC 3339 UTC publish targets (17:30 & 23:30 IST) |

### Persistent JSON State Files
- **`data/comedy_playbook.json`**: `{ recent_topics: [{video_name, anime, premise, comedy_engine, score, date, note?}], golden_scripts: [{video_name, score, note, script_path, excerpt}], banned_cliches: string[], learned_rules: string[] }`
- **`data/queue_state.json`**: `{ buffer_target: 6, scheduled: [{video_name, title, youtube_id, short_youtube_id, publish_at_utc, scheduled_created_at}] }`

---

## 7. Script Directives & Pipeline Mechanics (v2.0)

### Top-of-File Metadata Headers (`parse_script_metadata()`)
`# TITLE:`, `# DESC:` / `# DESCRIPTION:`, `# TAGS:`, `# THUMBNAIL:`, `# THUMBNAIL_HOOK:`, `# SHORT_CLIP:` (`start-end` seconds).

### Supported Script Directives
| Directive | `frame_type` / Behavior |
| :--- | :--- |
| `Character: message` | `chat` (lines without `:` default to `Narrator`; consecutive same-character lines chain) |
| `[CHANNEL: #name]` / `[DM: Char]` | `channel` / `dm` — updates top header bar & resets chain |
| `[ROLE: Char \| #HEX \| Badge]` | `role` — sets per-character hex name color & opaque-blended pill badge |
| `[TIME: 4:02 AM]` | `time_jump` (standalone) or inline override on a line |
| `[TYPING: Char FOR: N]` | `typing` (standalone or inline prefix, default `1.6s`) — animates 3 bouncing dots @ 24fps + `typing.mp3` or synthesized clicks (`_build_typing_sfx`) |
| `[EDIT: new text]` | Emits Frame A (original briefly) then Frame B (`new text` + muted `(edited)`) |
| `[DELETE]` | Emits Frame A (`0.65s` or `[HOLD: N]`) then Frame B (popped or `(Message deleted)` placeholder); combines with `[EDIT:]` for A -> B -> deleted |
| `[REPLY: Char \| snippet]` | Resets chain and renders curved grey reply spine + mini-avatar + `@Char` snippet |
| `[REACT: 💀=47, 🤡=129]` | Inline or standalone (`react_only`) reaction pills beneath active message |
| `[SYSTEM: text]` | `system` — grey Discord system banner with green arrow icon |
| `[ATTACH: file]` | Rounded inline image embedded below message text (max `820×440`) |
| `[VC-JOIN: C1, C2 \| SPEAKING: C1 \| MUTED: C2]` | `vc_join` — `1777×1000` dark grid with green glowing rings & red muted-mic badges |
| `@everyone`, `@here`, `@Char` | Warm amber row tint + gold bar for `@everyone`/`@here`; blue mention pills for `@Char` |
| `[IMAGE: file]` | `image` — standalone fit-letterboxed slide (default `3.0s`) |
| `[HOLD: N]` | Overrides `max(min_duration, round(words / wps, 2))` |
| `[ZOOM:]`, `[CUT-ZOOM: word]`, `[SMALL-TRANSITION]`, `[BIG-TRANSITION]`, `[SLOW-ZOOM]` | High-res crop on `1777px` source **before** single LANCZOS downscale to `1280×720`, anchored to `latest_msg_bbox` (or word bbox for `CUT-ZOOM`), strictly clamped to prevent black borders |
| `[SHAKE:]`, `[BLINK]`, `[FADE-IN]`, `[FADE-OUT]` | `±11px` seeded shake, `0.5s` black clip, `0.6s` (max `0.4×dur`) alpha fade |
| `[EFFECT: name START: t DURATION: d]` | 10 NumPy VFX (`flash`, `glitch`, `fire`, `vignette`, `rain`, `grayscale`, `redtint`, `blur`, `invert`, `speedlines`) or `.gif`/`.mp4`/`.webm` overlay |
| `[SFX: file]`, `[NO-SFX]` | Explicit SFX (skips `0.026s` LAME delay, snapped to `24fps` frame boundary) or silence |
| `[PLAY: file FROM: ss# TO: ss#]` / `FOR: N` `START: t` `END: t` | Deduplicated BGM span auto-ducked around SFX windows (`0.2s` ramp down/up) |
| Tag-only line | `sfx_only` — merges tags onto preceding rendered frame |

### Frame Rendering & Caching (`src/generate_chat.py`)
- Plain chat frames (no reply, edit, reaction, attachment, or delete placeholder) are cached in `data/output/cache/` under `MD5("v2_1_<channel>_<is_dm>_<char>_<role_color>_<role_badge>_<texts>_<ts>")` as `.png` + `.json` (`{word_coords, latest_msg_bbox}`).
- `EmojiCDNSource.get_emoji` is monkey-patched with an MD5 disk cache in `data/output/cache/emojis/`.
- Note: `current_chain` is re-rendered growing downward; on tall chains, both `_ffmpeg_simple` and `_resolve_zoom_target` pin the default unzoomed `16:9` viewport to the bottom so the newest message stays visible.

### Builder Comparison
| Aspect | `src/build_video_parallel.py` (Default) | `src/build_video.py` (`--sequential`) |
| :--- | :--- | :--- |
| Static clips | FFmpeg `-loop 1 -tune stillimage` | MoviePy `ImageClip` |
| Complex / typing clips | Short MoviePy render via shared `render_clip_from_entry()` | Inline MoviePy via `render_clip_from_entry()` |
| Blink clips | FFmpeg `lavfi color=c=black` | MoviePy `ColorClip` |
| Frame sync | Exact integer `_snap(dur, fps)` shared by segments & audio `time_map` | Float clock + `_snap_to_frame()` |
| Audio + output | FFmpeg lossless concat + MoviePy `44.1 kHz` WAV + FFmpeg AAC `192k` mux | Single MoviePy `write_videofile()` with `.with_audio(CompositeAudioClip(all_audio))` |

---

## 8. Dependencies & External Interfaces

- **AST-verified third-party Python packages**: `PIL` (Pillow), `pilmoji`, `moviepy`, `numpy`, `requests`, `google` (`google-auth`, `google-auth-httplib2`), `google_auth_oauthlib`, `googleapiclient` (`google-api-python-client`).
- **System binaries required on `PATH`**: `ffmpeg` and `ffprobe` (used by `build_video_parallel.py` and verification).
- **OS-specific font path**: `src/compose_thumbnail.py` references `C:/Windows/Fonts/impact.ttf` (falls back to `ImageFont.load_default()` if missing).
- **External HTTP APIs** (no LLM APIs):
  - AniList GraphQL (`https://graphql.anilist.co`) & Jikan v4 (`https://api.jikan.moe/v4/characters`) — avatar auto-fetch.
  - Myinstants API (`https://www.myinstants.com/api/v1/instants/`) — SFX auto-fetch.
  - Twitter Emoji CDN via `pilmoji` — emoji PNGs (cached locally).
  - YouTube Data API v3 — upload, thumbnail, comment insert, `publishAt` scheduling.
  - Optional Discord Webhook (`DISCORD_REVIEW_WEBHOOK_URL` from `.env`).

---

## 9. Known Quirks & Refactor Opportunities (For Code Review)

1. **`requirements.txt` is incomplete**: Only lists `Pillow`, `pilmoji`, `moviepy`, and `requests`; omits `numpy` (direct import), `google-api-python-client`, `google-auth-oauthlib`, and `google-auth-httplib2`.
2. **`src/build_video.py` retains unused v1 helpers**: `_letterbox`, `_letterbox_fit`, `_apply_zoom`, `_apply_small_transition`, `_apply_big_transition`, `_motion_blur_transition`, `_apply_cut_zoom`, and `_apply_shake` remain defined/imported even though `render_clip_from_entry()` replaced them in both builders.
3. **`src/build_video.py` ignores `CONFIG["default_ping_sound"]`**: Uses hardcoded `DEFAULT_SFX = 'message.mp3'`.
4. **`src/video_manager.py` stale docstring**: Comments reference `data/videos/Video XX/`, whereas `VIDEOS_ROOT = Path('Videos')`.
5. **Dual-style `make_duck_filter` & MoviePy v2 fallback**: `make_duck_filter()` is duplicated identically in `build_video.py` and `build_video_parallel.py` and wraps `audio.fl(...)` / `audio.transform(...)` inside `try/except Exception: pass` — worth verifying MoviePy v2 ducking executes rather than silently passing.
6. **Cache key omits avatar mtime & `reply_info`**: In `generate_chat.py`, replacing a character's avatar file with the same name/text/timestamp hits the old MD5 frame cache unless cache files are cleared (version prefix is currently `v2_1_`).
7. **Coupled import direction**: `src/generate_chat.py` imports `resolve_image_path` from `src.build_video`; extracting path resolution into a tiny `src/paths.py` would decouple PIL rendering from MoviePy.
8. **Legacy `server.py` behavior**: `POST /api/render` blocks synchronously, uses wildcard CORS, always renders in legacy (no `--video`) mode, and overwrites a single `data/input/playground_script.txt` file; `Website View` tags `[TYPING:]`/`[EDIT:]`/`[DELETE]` are now supported in Python, though `App.tsx` still uses a simplified client-side parser.
9. **OAuth2 duplication**: `auth_youtube.py`, `auth_server.py`, `src/capture_auth_and_upload.py`, and `src/youtube_uploader.py` each implement separate OAuth2 local-server flows.
10. **`src/script_linter.py` vs. runtime parity**: `src/parse_script.py` accepts `[EFFECT:]` and `[PLAY:]` modifiers, while `script_linter.py` validates bracket balance, prefix allowlist, `HOLD`/`TYPING FOR` numbers, metadata headers, cliches, zoom cooldown, and consecutive `boom.mp3` — it does not yet verify that referenced `[SFX:]`/`[ATTACH:]`/`[IMAGE:]` files exist or validate `[VC-JOIN:]` sub-clauses.
