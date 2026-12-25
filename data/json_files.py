"""Read UTF-8 JSON files used by the app."""

import json
from pathlib import Path


def read_json(file):
    return json.loads(Path(file).read_text(encoding="utf-8"))
