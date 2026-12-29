"""Load optional local-only environment settings.

Committed tools need a few host-specific values: where a local yt-dlp plugin
daemon keeps its plugin directory, how to ask that daemon to reload, and where
local downloader and Orchestrator logs live. Those values must not appear in
the repository, so they live in ``.env.dev`` at the repository root, which is
gitignored.

The file is optional. A public checkout without it runs on the generic
defaults, and environment variables set by the caller always take precedence.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional, Union

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / ".env.dev"


def parse_env(text: str) -> Dict[str, str]:
    """Parse simple ``KEY=VALUE`` lines, ignoring comments and blanks."""
    values: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_local_env(path: Optional[Union[str, Path]] = None) -> Dict[str, str]:
    """Fill unset environment variables from the local env file.

    Returns the parsed values (empty when the file is absent). Existing
    environment variables are never overwritten.
    """
    source = Path(path).expanduser() if path is not None else DEFAULT_PATH
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        return {}
    values = parse_env(text)
    for key, value in values.items():
        os.environ.setdefault(key, value)
    return values


def get(name: str, default: Optional[str] = None) -> Optional[str]:
    """Return an environment variable, or *default* when unset or empty."""
    value = os.environ.get(name)
    return value if value else default
