"""Configuration: in-file defaults, merged over by ~/.sermon_processor.json."""
import json
from pathlib import Path

CONFIG = {
    # Title card background graphic (should match your video resolution).
    "title_graphic": str(Path.home() / "SermonAssets" / "title_card_background.jpg"),
    # Network share (mounted via Finder). Missing share is skipped, not fatal.
    "network_output_dir": "/Volumes/public/sermon_recordings",
    # Local output folder (always written here).
    "local_output_dir": str(Path.home() / "Desktop" / "Sermons"),
    # Temp working directory.
    "temp_dir": "/tmp/sermon_processor",
    # Font for title card text.
    "font_path": "/System/Library/Fonts/Helvetica.ttc",
    # Text positions as fraction of frame height.
    "title_y_pos": 0.3,
    "date_y_pos": 0.35,
    # Title card font sizes (px).
    "title_font_size": 57,
    "date_font_size": 124,
    "text_color": "white",
    # Output quality / speed.
    "output_crf": 22,
    "encode_preset": "fast",
    # Where saved settings persist.
    "config_file": str(Path.home() / ".sermon_processor.json"),
}

# Keys persisted across runs. NOTE: audio offset is intentionally NOT here —
# it is a per-recording value, always dialed in fresh.
SAVEABLE_KEYS = [
    "title_graphic", "font_path", "network_output_dir", "local_output_dir",
    "title_y_pos", "date_y_pos", "title_font_size", "date_font_size",
    "text_color", "output_crf", "encode_preset",
]


def load_saved_config() -> None:
    """Merge saved settings from the config file over the in-file defaults."""
    config_path = Path(CONFIG["config_file"])
    if config_path.exists():
        try:
            with open(config_path) as f:
                CONFIG.update(json.load(f))
        except (json.JSONDecodeError, IOError):
            pass  # Corrupt config → fall back to defaults.


def save_config() -> None:
    """Persist the whitelist of settings that should survive across runs."""
    with open(CONFIG["config_file"], "w") as f:
        json.dump({k: CONFIG[k] for k in SAVEABLE_KEYS}, f, indent=2)
