"""Shared configuration. One source of truth for paths and constants."""
from pathlib import Path

# Instagram session created by `instaloader --login=<username>`
SESSION_USERNAME = "jessiicazhan"

# Folder layout — all relative to this file
PROJECT_ROOT = Path(__file__).parent
DOWNLOADS_DIR = PROJECT_ROOT / "downloads"       # raw IG pulls (mp4, jpg, json.xz)
OUTPUT_DIR = PROJECT_ROOT / "output"             # final deliverables: CSV + HTML
CLAUDE_SCRATCH_DIR = PROJECT_ROOT / "claude_scratch"  # .md intermediate (paste to Claude, paste back)

