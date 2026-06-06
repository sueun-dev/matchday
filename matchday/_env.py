"""Zero-dependency .env loader, so local live mode picks up keys without python-dotenv.

Called from the CLI and web-server entry points. The real process environment always wins
over the file, and a missing .env is a no-op - production (Cloud Run, etc.) just sets real
environment variables and never ships a .env at all.
"""
from __future__ import annotations

import os


def load_dotenv(path: str = ".env") -> None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:  # never override a real env var
            os.environ[key] = val
