"""Shared presentation-only opaque-safe storage, also served by the plugin."""
from pathlib import Path
PREFERENCES_JS = Path(__file__).with_suffix(".js").read_text(encoding="utf-8")
