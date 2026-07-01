import json
from pathlib import Path

from sermon_processor.config import CONFIG, load_saved_config, save_config


def test_save_roundtrip_and_offset_never_persisted():
    save_config()
    saved = json.loads(Path(CONFIG["config_file"]).read_text())
    assert saved["output_crf"] == CONFIG["output_crf"]
    assert "default_audio_offset_ms" not in saved  # offset is per-recording


def test_load_merges_over_defaults():
    Path(CONFIG["config_file"]).write_text(json.dumps({"output_crf": 30}))
    load_saved_config()
    assert CONFIG["output_crf"] == 30
