# Script Tag & Pacing Reference (v2.0)

## Required Top-of-File Headers
```text
# TITLE: Gojo Got Muted For 7 Days In Shibuya #general
# DESC: Sukuna abuses Admin perms after Gojo leaks the domain expansion patch notes.
# TAGS: jujutsu kaisen, gojo, sukuna, anime discord, jjk memes
# THUMBNAIL_HOOK: ADMIN ABUSE 💀
# SHORT_CLIP: 12-44
```

## Channel, Roles & Time
- `[ROLE: Gojo | #00D2FF | Honored One]` — sets username hex color and pill badge.
- `[CHANNEL: #shibuya-incident]` — switches channel header & clears active chain.
- `[DM: Megumi]` — switches to `@Megumi` DM header & clears active chain.
- `[TIME: 4:02 AM]` — jumps displayed timestamp (great for "3 hours later" gags).

## Discord UI Comedy Mechanics
- `[TYPING: Character FOR: 1.8]` — standalone or inline animated 3-dot typing indicator (`1.6s` default).
- `[EDIT: new text]` — shows original text briefly, then swaps to `new text (edited)`.
- `[DELETE]` — displays message briefly (`0.65s` or `[HOLD: N]`), then deletes it.
- `[REPLY: Character | optional snippet]` — renders Discord curved reply bar + mini-avatar.
- `[REACT: 💀=47, 🤡=129]` — inline or next-line Discord reaction pills.
- `[SYSTEM: Sukuna timed out Gojo for 7 days.]` — grey Discord system event banner.
- `[ATTACH: filename.jpg]` — rounded image embedded inside the Discord message.
- `[VC-JOIN: Gojo, Sukuna, Yuji | SPEAKING: Sukuna | MUTED: Yuji]` — 16:9 Voice Channel tile screen.
- `@everyone`, `@here`, `@Character` — warm amber row tint + gold bar on `@everyone`/`@here`; blue mention pills for `@Character`.

## Camera, Timing, VFX & Audio
- `[HOLD: N]` — overrides `3.9 words/sec` (`0.85s` min) pacing to exact `N` seconds.
- `[ZOOM: Char]`, `[CUT-ZOOM: word]`, `[BIG-TRANSITION]`, `[SMALL-TRANSITION]` — **minimum 4 visual beats cooldown** between zooms.
- `[SLOW-ZOOM]` — smooth `1.00x -> 1.12x` eased push-in anchored on newest message.
- `[SHAKE: Char]`, `[BLINK]`, `[FADE-IN]`, `[FADE-OUT]`.
- `[EFFECT: flash|glitch|fire|vignette|rain|grayscale|redtint|blur|invert|speedlines START: t DURATION: d]`.
- `[SFX: boom.mp3]`, `[NO-SFX]` — **never** use `boom.mp3` on consecutive lines.
- `[PLAY: track.mp3 FROM: ss1 TO: ss12 START: 0.0]` or `[PLAY: track.mp3 FOR: 8]` — auto-ducked BGM span.
