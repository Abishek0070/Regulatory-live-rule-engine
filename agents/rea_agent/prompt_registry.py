"""REA-owned templates. Callers cannot supply filesystem paths."""
import json
import re
from pathlib import Path


def prompt(name, version=None):
    if version is None:
        from .config import ReaSettings
        version = ReaSettings.model_fields["prompt_version"].default
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", version):
        raise ValueError("Unsafe REA prompt version")
    root = (Path(__file__).parent / "prompts").resolve()
    path = (root / (version + ".json")).resolve()
    if path.parent != root or not path.is_file():
        raise ValueError("REA prompt version is unavailable")
    templates = json.loads(path.read_text(encoding="utf-8"))
    if name not in templates:
        raise ValueError("Unknown REA prompt")
    return templates["security"] + "\n" + templates[name]
