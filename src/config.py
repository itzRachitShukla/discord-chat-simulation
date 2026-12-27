import json
from pathlib import Path

DEFAULT_CONFIG = {
    "words_per_second": 3.9,
    "min_duration": 0.85,
    "zoom_scale": 1.35,
    "big_transition_scale": 1.55,
    "small_transition_scale": 1.08,
    "default_ping_sound": "message.mp3",
    "canvas_width": 1777,
    "audio_ducking_volume": 0.6,
    "default_builder": "parallel",
    "zoom_mode": "punch",
    "max_zoom_cooldown_lines": 4,
    "target_anime_pool": [
        "Jujutsu Kaisen",
        "One Piece",
        "Demon Slayer",
        "Naruto",
        "Dragon Ball",
        "Bleach",
        "Attack on Titan",
        "Chainsaw Man",
        "Solo Leveling",
    ],
    "daily_publish_slots_utc": ["12:00", "18:00"],
}

def load_config(config_path="config.json"):
    path = Path(config_path)
    config = DEFAULT_CONFIG.copy()
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                user_config = json.load(f)
                config.update(user_config)
        except Exception as e:
            print(f"[WARN] Failed to load {config_path}: {e}")
    return config

# Global config instance loaded at startup
CONFIG = load_config()
