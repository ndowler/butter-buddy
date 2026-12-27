"""Config loader for buddy-brain. YAML file + ${ENV} overrides."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")

DEFAULT_PATH = Path(__file__).resolve().parent / "config.yaml"


def _expand(value: Any) -> Any:
    if isinstance(value, str):
        def sub(m: re.Match) -> str:
            return os.environ.get(m.group(1), m.group(2) or "")
        return _ENV_RE.sub(sub, value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def load_config(path: str | os.PathLike | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_PATH
    with open(p, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return _expand(raw)


def load_persona(path: str | os.PathLike | None = None) -> str:
    # Relative paths are relative to brain/, not to wherever the server was started.
    p = DEFAULT_PATH.parent / (path or "persona.md")
    return p.read_text(encoding="utf-8").strip()
