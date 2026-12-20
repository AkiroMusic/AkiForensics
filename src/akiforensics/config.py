"""Load thresholds.toml (explicit override → repo config → packaged copy)."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_CONFIG = _REPO_ROOT / "config" / "thresholds.toml"
PACKAGED_CONFIG = Path(__file__).resolve().parent / "config" / "thresholds.toml"


def default_config_path() -> Path:
    env = os.environ.get("AKIFORENSICS_CONFIG")
    if env:
        return Path(env)
    if REPO_CONFIG.is_file():
        return REPO_CONFIG
    return PACKAGED_CONFIG


def load(path: str | Path | None = None) -> dict:
    p = Path(path) if path else default_config_path()
    with open(p, "rb") as f:
        cfg = tomllib.load(f)
    return cfg
