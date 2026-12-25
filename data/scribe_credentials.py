"""Read the Scribe API key on the server."""

import os
from pathlib import Path


KEY_FILE = Path(__file__).resolve().parents[3] / "scribe elevenlabs" / "api key.txt"


def load_api_key():
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        return key
    try:
        return KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""
