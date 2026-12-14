"""Pengaturan user disimpan di %APPDATA%\\LogCheck\\config.json (tidak ikut tertimpa saat update)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import APP_NAME


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_PATH = app_data_dir() / "config.json"
DEFAULTS = {"api_key": "", "ai_enabled": True, "last_folder": "", "auto_check_update": True}


def load() -> dict:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **data}


def save(values: dict) -> dict:
    cfg = load()
    cfg.update({k: v for k, v in values.items() if k in DEFAULTS})
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def public(cfg: dict) -> dict:
    """Versi aman untuk dikirim ke UI (API key disamarkan)."""
    key = cfg.get("api_key") or ""
    return {**cfg, "api_key": "", "api_key_set": bool(key or os.environ.get("ANTHROPIC_API_KEY")),
            "api_key_hint": (key[:7] + "…" + key[-4:]) if len(key) > 12 else ""}
