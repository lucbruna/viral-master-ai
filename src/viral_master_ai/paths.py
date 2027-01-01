"""Application data paths."""

from __future__ import annotations

import os
from pathlib import Path


APP_DIR_NAME = "ViralMasterAI"


def get_data_dir() -> Path:
    """Return the per-user writable data directory."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_DIR_NAME


def ensure_app_dirs(root: Path | None = None) -> dict[str, Path]:
    """Create and return the application's writable directories."""
    base = root or get_data_dir()
    paths = {
        "root": base,
        "database": base / "database",
        "projects": base / "projects",
        "logs": base / "logs",
        "cache": base / "cache",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths
