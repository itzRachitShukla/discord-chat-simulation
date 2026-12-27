"""
video_manager.py
----------------
Manages per-video folder structure for the Discord Chat Simulation pipeline.

Each video gets its own folder under `data/videos/Video XX/` containing:
    script.txt              ← copy of the creative script used
    frames/                 ← rendered PNG chat frames
    timeline.json           ← the timeline for this video
    output/                 ← final rendered MP4(s)

The profile pictures are already managed per-video under:
    assets/profile_pictures/videos/Video XX/

Usage:
    from src.video_manager import VideoProject

    project = VideoProject("Video 06")
    # project.script_path     → Videos/Video 06/script.txt
    # project.frames_dir      → Videos/Video 06/frames
    # project.timeline_path   → Videos/Video 06/timeline.json
    # project.output_dir      → Videos/Video 06
    # project.profile_dir     → Videos/Video 06/Assets/profile_pictures
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from datetime import datetime


# ─────────────────────────── Constants ────────────────────────────────────────

VIDEOS_ROOT     = Path('Videos')
PROFILES_ROOT   = Path('assets/profile_pictures/videos') # Deprecated, use local Assets


# ─────────────────────────── VideoProject ─────────────────────────────────────

class VideoProject:
    """Encapsulates the folder structure for a single video production."""

    def __init__(self, video_name: str) -> None:
        self.video_name = video_name
        self.root       = VIDEOS_ROOT / video_name

        self.assets_dir     = self.root / 'Assets'
        self.profile_dir    = self.assets_dir / 'profile_pictures'

        # Core paths
        self.script_path    = self.assets_dir / 'scripts' / 'script.txt'
        self.frames_dir     = self.root / 'frames'
        self.timeline_path  = self.root / 'timeline.json'
        self.output_dir     = self.root

    # ── Setup ──

    def init(self, source_script: str | Path | None = None) -> 'VideoProject':
        """
        Create the folder structure. If source_script is given, copy it in.
        Safe to call multiple times (idempotent).
        """
        self.root.mkdir(parents=True, exist_ok=True)
        self.frames_dir.mkdir(exist_ok=True)
        self.output_dir.mkdir(exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        
        for asset_type in ['effects', 'fonts', 'images', 'profile_pictures', 'scripts', 'sfx', 'thumbnails']:
            (self.assets_dir / asset_type).mkdir(exist_ok=True)

        if source_script is not None:
            src = Path(source_script).resolve()
            dst = self.script_path.resolve()
            if src.exists():
                if src != dst:
                    shutil.copy2(src, self.script_path)
                    print(f'  [PROJECT] Copied script -> {self.script_path}')
            else:
                print(f'  [PROJECT] Warning: source script not found: {src}')

        print(f'  [PROJECT] Initialized "{self.video_name}" at {self.root}')
        return self

    # ── Output naming ──

    def get_output_path(self, suffix: str | None = None) -> Path:
        """
        Returns a timestamped output MP4 path, e.g.:
            Videos/Video 06/25 April 1.30 PM.mp4
        """
        now = datetime.now()
        ts  = now.strftime("%#d %B %#I.%M %p")
        name = f"{ts}.mp4" if suffix is None else f"{ts} {suffix}.mp4"
        return self.output_dir / name

    # ── Metadata ──

    def save_run_metadata(self, meta: dict) -> None:
        """Append a run record to runs.json inside the project folder."""
        runs_path = self.root / 'runs.json'
        runs = []
        if runs_path.exists():
            with open(runs_path, encoding='utf-8') as f:
                runs = json.load(f)
        runs.append({
            'timestamp': datetime.now().isoformat(),
            **meta,
        })
        with open(runs_path, 'w', encoding='utf-8') as f:
            json.dump(runs, f, indent=2, ensure_ascii=False)

    # ── Convenience ──

    def summary(self) -> str:
        """Return a human-readable summary of the project state."""
        parts = [f'Video Project: {self.video_name}']
        parts.append(f'  Root:     {self.root}')
        parts.append(f'  Script:   {"[OK]" if self.script_path.exists() else "[--]"} {self.script_path}')

        n_frames = len(list(self.frames_dir.glob('*.png'))) if self.frames_dir.exists() else 0
        parts.append(f'  Frames:   {n_frames} PNG(s) in {self.frames_dir}')
        parts.append(f'  Timeline: {"[OK]" if self.timeline_path.exists() else "[--]"} {self.timeline_path}')

        n_vids = len(list(self.output_dir.glob('*.mp4'))) if self.output_dir.exists() else 0
        parts.append(f'  Outputs:  {n_vids} MP4(s) in {self.output_dir}')

        n_pics = len(list(self.profile_dir.glob('*'))) if self.profile_dir.exists() else 0
        parts.append(f'  Profiles: {n_pics} file(s) in {self.profile_dir}')

        return '\n'.join(parts)

    def __repr__(self) -> str:
        return f'VideoProject("{self.video_name}")'


# ─────────────────────────── Utilities ────────────────────────────────────────

def list_video_projects() -> list[VideoProject]:
    """Returns all existing video projects, sorted by name."""
    if not VIDEOS_ROOT.exists():
        return []
    return sorted(
        [VideoProject(p.name) for p in VIDEOS_ROOT.iterdir() if p.is_dir()],
        key=lambda vp: vp.video_name,
    )


def get_or_create_project(video_name: str, source_script: str | Path | None = None) -> VideoProject:
    """Get an existing project or create a new one."""
    project = VideoProject(video_name)
    if not project.root.exists():
        project.init(source_script)
    return project
