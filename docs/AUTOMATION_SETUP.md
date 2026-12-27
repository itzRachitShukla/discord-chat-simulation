# Daily Automation Setup (`/automation` in Antigravity)

This repository uses **Antigravity's native `/automation` scheduler** (no external cron scripts or Python LLM API keys required) to keep a rolling **3-day YouTube buffer (6 scheduled videos = 2/day)** at `12:00 UTC` (17:30 IST) and `18:00 UTC` (23:30 IST).

## Prerequisites

1. **YouTube OAuth2 Token**: Ensure `assets/client_secret.json` and `assets/youtube_token.json` exist (`python auth_youtube.py`).
2. **Discord Review Webhook (Optional)**: Copy `.env.example` to `.env` and set `DISCORD_REVIEW_WEBHOOK_URL` so scheduled previews + thumbnails land on your phone for quick review before `publishAt` triggers.
3. **FFmpeg & Python Dependencies**: Verify `ffmpeg`, `ffprobe`, and `pip install -r requirements.txt` work in the workspace.

## Morning `/automation` Prompt

Open Antigravity in this workspace, run `/automation`, set it to run **once daily every morning** (e.g. `0 8 * * *` / 8:00 AM local), and paste this exact prompt:

> Check the YouTube queue buffer with `python src/queue_manager.py --status`. If `slots_needed > 0`, use the `anime-video-factory` skill to produce up to `min(2, slots_needed)` new videos for the next suggested `Video XX` names—performing real lore research, running the self-critique gate (>= 8.5), linting with `src/script_linter.py`, generating `base.png` via Nano Banana Pro, rendering with `--fast --thumbnail --shorts`, visually inspecting frames and `thumbnail.png`, and scheduling via `python src/queue_manager.py --schedule "<VideoName>"`. Record each completed topic in `data/comedy_playbook.json`.

## Manual Rating & Self-Improvement Loop

After watching a preview or published video, feed feedback back into the local playbook so future automated runs improve automatically:

```powershell
# Reward a banger (automatically promotes excerpt to golden_scripts)
python main.py --rate "Video 40" --score 9.5 --note "Deadpan courtroom cross-exam worked great"

# Penalize a miss and ban an overused phrase
python main.py --rate "Video 41" --score 5.5 --note "Twist came too late" --ban "wait what did you say"
```
