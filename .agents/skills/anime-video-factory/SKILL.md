---
name: anime-video-factory
description: Produces lore-accurate, high-retention anime Discord skit videos and YouTube Shorts using deterministic local rendering, script linting, Nano Banana Pro thumbnail artwork, and native scheduled YouTube publishing. Use when creating a new daily anime Discord video, running automated production cycles, or turning a fresh anime theory or plot hole into a scheduled YouTube upload + Short.
---

# Anime Video Factory (v2.0)

Execute the 8-step production protocol below for every video. Never call external LLM APIs from Python; Antigravity (Gemini 4 Hydrogen + Nano Banana Pro) handles all research, writing, self-critique, and base thumbnail artwork directly.

## Reference Files
- Tag reference & pacing rules: [tag-syntax.md](references/tag-syntax.md)
- Comedy engines & voice rules: [comedy-engines.md](references/comedy-engines.md)

---

## 8-Step Production Protocol

### Step 1 — Load Memory & Queue Status
Run both commands before choosing a topic:
```powershell
python main.py --playbook-summary
python src/queue_manager.py --status
```
Check:
- `recent_topics` (last 30 anime/premises/engines — **never** repeat a recent premise or consecutive anime/engine).
- `banned_cliches` (phrases you must never write).
- `learned_rules` and `golden_scripts` (voice and pacing lessons).
- Open daily slots (`12:00 UTC` / `18:00 UTC`) and next video project name (e.g., `Video 40`).

### Step 2 — Research Real Lore & Trending Theories
Use built-in web search (`search_web`) to pick a fresh anime topic from `config.json -> target_anime_pool` (e.g., Jujutsu Kaisen, One Piece, Demon Slayer, Naruto, Dragon Ball, Bleach, Attack on Titan, Chainsaw Man, Solo Leveling) NOT in `recent_topics`.
- Find an active fan theory, canon debate, or hilarious canon plot hole.
- Verify **exact canon facts** (ability names, alive/dead status, affiliations, character relationships) from wikis/discussions so nothing is hallucinated.

### Step 3 — Pick ONE Distinct Comedy Engine
Select **one** engine from [comedy-engines.md](references/comedy-engines.md):
- `WRONG_CHANNEL_LEAK`
- `CANON_COURTROOM`
- `ADMIN_POWER_TRIP`
- `DEADPAN_MODERN_DRAMA`
- `CROSSOVER_INTRUSION`
- `FAKE_THEORY_SPIRAL`

### Step 4 — Draft Pure Dialogue + Retention Beats
Write the raw conversation first (no visual spam yet):
- **0:00–0:06 Instant Hook**: Start mid-conflict on Line 1. Zero greetings (`hey guys`, `welcome to the server`).
- **Character Voice Distinctness**: Keep characters strictly in their canon personality (e.g., Byakuya formal & deadpan, Sukuna arrogant & ancient, Zoro genuinely lost, Gojo unserious). Zero generic Gen-Z slang filler.
- **Escalation Every 10–12s**: Escalate via `[DM:]`, `[VC-JOIN:]`, `[DELETE]`, `[EDIT:]`, `[REACT:]`, `[SYSTEM:]`, `[REPLY:]`, or a canon receipt.
- **Canon Payoff Twist + Snap Ending**: Reward real anime fans with a lore-accurate twist, then cut abruptly on the peak punchline.
- Target **45–75 seconds** total runtime (~22–34 beats at `3.9 words/sec`, `0.85s` min).

### Step 5 — Ruthless Self-Critique Pass
Score the draft `1–10` on five dimensions (either directly or via a `self` subagent review):
1. `lore_accuracy`
2. `character_voice_distinctness`
3. `hook_strength`
4. `comedy_and_twist`
5. `coherence`

**Gate:** If ANY dimension scores below **8.5**, rewrite the weak lines and re-score before proceeding.

### Step 6 — Director Pass & Lint
Layer in director tags per [tag-syntax.md](references/tag-syntax.md):
- Required metadata headers at top of file:
  - `# TITLE: ...`
  - `# DESC: ...`
  - `# TAGS: ...`
  - `# THUMBNAIL_HOOK: ...` (2–4 punchy uppercase words for 3D Impact header)
  - `# SHORT_CLIP: start-end` (best 25–35s window in seconds, e.g. `14-44`)
- Add `[ROLE: Char | #HEX | Badge]` at top for distinct server roles.
- Use `[HOLD: N]`, `[NO-SFX]` + `[TYPING: Char FOR: N]` before punchlines.
- Space zooms (`[ZOOM:]`, `[CUT-ZOOM:]`, `[BIG-TRANSITION]`, `[SMALL-TRANSITION]`) at least `4` beats apart (`max_zoom_cooldown_lines`). Never place `boom.mp3` on consecutive lines.
- Add `[PLAY: track.mp3 FROM: ss1 TO: ssN]` BGM spans.

Save to `Videos/<VideoName>/Assets/scripts/script.txt` and lint:
```powershell
python src/script_linter.py "Videos/<VideoName>/Assets/scripts/script.txt" --json
```
Fix every error until `"passed": true`.

### Step 7 — Generate Thumbnail Artwork with Nano Banana Pro
Invoke the `image-generator` subagent (Nano Banana Pro) to create a bold, high-contrast **1280×720** anime reaction background matching `# THUMBNAIL_HOOK:`:
- Dramatic anime lighting, expressive character reactions, vibrant contrast.
- **Leave clean negative space on the left-bottom/middle-left (`46%` width) and top center (`14%` height)** so `compose_thumbnail.py` can cleanly overlay the Discord chat snippet card and yellow 3D Impact header without covering faces.
- Save directly to `Videos/<VideoName>/Assets/thumbnails/base.png`.

### Step 8 — Render, Composite, Slice Short & Schedule
1. Render video, composite thumbnail, and export 9:16 Short:
   ```powershell
   python main.py "Videos/<VideoName>/Assets/scripts/script.txt" --video "<VideoName>" --fast --thumbnail --shorts
   ```
2. **Visual Inspection**: Read 2–3 key rendered PNG frames under `Videos/<VideoName>/frames/` plus `Videos/<VideoName>/thumbnail.png` with `read_file` to verify zero overlapping text, clean framing, and readable thumbnail contrast.
3. **Schedule & Notify** (use `--dry-run` during testing):
   ```powershell
   python src/queue_manager.py --schedule "<VideoName>"
   ```
4. **Record Topic in Playbook**:
   ```powershell
   python src/comedy_memory.py --record-topic "<VideoName>" "<Anime>" "<Short Premise>" "<COMEDY_ENGINE>"
   ```
