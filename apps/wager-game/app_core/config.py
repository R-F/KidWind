import json
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)


def load_json(filename: str) -> Any:
    """Load a JSON config file from the project's config directory."""
    with open(CONFIG_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)


def load_config_bundle() -> Dict[str, Any]:
    """Load the game settings, branding, and UI text in one call."""
    return {
        "settings": load_json("game_settings.json"),
        "branding": load_json("branding.json"),
        "ui_text": load_json("ui_text.json"),
    }
