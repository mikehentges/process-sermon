# One-Stop Sermon Processing App — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the headless CLI with a self-contained local web app that lets a non-developer pick a recording, mark start/stop, dial in audio sync live, then process → review → finalize in one session.

**Architecture:** A local Flask server serves a single-page vanilla-JS UI and does all file access + ffmpeg work in Python. The existing ffmpeg pipeline is lifted out of `argparse` into a reusable `pipeline.py`. The browser is only the control surface; nothing leaves the machine. A double-click `.command` launcher starts the server and opens the browser.

**Tech Stack:** Python ≥3.11, Flask, Pillow, ffmpeg/ffprobe CLI, macOS `osascript` (native file dialog), vanilla JS + Web Audio API (no build step, no npm), uv for env/deps, pytest.

## Global Constraints

- **Platform:** macOS only; single local operator; nothing leaves the machine.
- **Python:** `requires-python = ">=3.11"`.
- **Runtime deps:** Flask + Pillow only (Python). External CLIs: `ffmpeg`, `ffprobe`, `osascript`. Frontend is vanilla JS ES modules — **no npm, no build step**.
- **Pipeline behavior is preserved verbatim:** accurate trim (`-ss` after `-i`, re-encode, no `-avoid_negative_ts`); offset semantics (positive delays audio via `adelay`, negative advances via two-input `-itsoffset` remap, zero copies); Pillow-composited title card looped to a silent 4s clip; concat-demux with `-movflags +faststart`.
- **Audio offset** is a single constant per recording and is **never persisted as a default** (drop `default_audio_offset_ms` and the auto-save-offset behavior).
- **Output filename:** `YYYY-MM-DD_Title_With_Underscores.mp4`, date taken from the editable Date field (default today).
- **Errors:** raise `pipeline.PipelineError` with a plain message (last ~1500 chars of ffmpeg stderr); never `sys.exit` inside `pipeline.py`; the CLI and server catch it and surface a friendly message — no stack traces to the operator.
- **Network copy** is optional and gated on operator review; a missing share warns and skips, never fails.
- **uv invocation:** the project is a non-package uv project (`[tool.uv] package = false`); everything runs via `uv run python -m sermon_processor.<module>` from the project root.

---

## File Structure

```
sermon_processing/
├── pyproject.toml                 # MODIFY: add flask dep, [tool.uv] package=false
├── main.py                        # DELETE (unused stub)
├── process_sermon.py              # DELETE (logic moves into the package)
├── install.sh                     # MODIFY: install launcher + CLI shim (uv-based)
├── launch_sermon_app.command      # CREATE: double-click launcher template
├── sermon_processor/
│   ├── __init__.py                # CREATE (empty)
│   ├── config.py                  # CREATE: CONFIG dict + load/save (offset dropped)
│   ├── pipeline.py                # CREATE: ffmpeg stages + probing + SermonJob + process/finalize
│   ├── cli.py                     # CREATE: thin CLI over pipeline
│   ├── server.py                  # CREATE: Flask app, session, endpoints, launcher main()
│   └── web/
│       ├── index.html             # CREATE: single-page UI shell
│       ├── style.css              # CREATE
│       └── js/
│           ├── api.js             # CREATE: fetch wrappers
│           ├── format.js          # CREATE: time formatting helpers
│           ├── sync.js            # CREATE: live Web Audio lip-sync tool (risk gate)
│           └── main.js            # CREATE: wires pick/scrub/details/process/review/finalize
└── tests/
    ├── conftest.py                # CREATE: clip generator + ffprobe helpers + temp-config fixture
    ├── test_config.py             # CREATE
    ├── test_pipeline.py           # CREATE
    └── test_server.py             # CREATE
```

**Phases:** A (Tasks 1–7) backend pipeline · B (Tasks 8–12) CLI + server · C (Tasks 13–15) web UI · D (Task 16) packaging/docs · Optional (Task 17) sync fallback.

---

## Task 1: Project restructure + config module

Convert to a uv package project and extract configuration. No ffmpeg yet.

**Files:**
- Modify: `pyproject.toml`
- Create: `sermon_processor/__init__.py` (empty), `sermon_processor/config.py`
- Delete: `main.py`
- Test: `tests/test_config.py`, `tests/conftest.py` (config fixture portion)

**Interfaces:**
- Produces: `sermon_processor.config.CONFIG` (dict), `load_saved_config() -> None`, `save_config() -> None`.

- [ ] **Step 1: Rewrite `pyproject.toml`**

```toml
[project]
name = "sermon-processing"
version = "0.2.0"
description = "One-stop sermon recording processor (local web app + CLI)"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "pillow>=12.1.1",
    "flask>=3.0",
]

[dependency-groups]
dev = [
    "pytest>=8.0",
]

[tool.uv]
package = false

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

- [ ] **Step 2: Create the package and delete the stub**

```bash
mkdir -p sermon_processor/web/js
touch sermon_processor/__init__.py
mkdir -p tests
touch tests/__init__.py
git rm main.py
```

`tests/__init__.py` + `pythonpath = ["."]` make `from tests.conftest import ...` resolve when running `uv run pytest` from the project root.

- [ ] **Step 3: Write `sermon_processor/config.py`**

```python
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
```

- [ ] **Step 4: Write `tests/conftest.py` (shared helpers used by all later tasks)**

```python
import json
import subprocess
from pathlib import Path

import pytest


def make_clip(path: Path, duration: int = 6, size: str = "320x240", rate: int = 30) -> Path:
    """Generate a tiny test recording: testsrc video + 440Hz sine audio."""
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}:duration={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", str(path),
    ], check=True, capture_output=True)
    return path


def _probe(path: Path, entries: str, select: str | None = None) -> dict:
    cmd = ["ffprobe", "-v", "error"]
    if select:
        cmd += ["-select_streams", select]
    cmd += ["-show_entries", entries, "-of", "json", str(path)]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def format_duration(path: Path) -> float:
    return float(_probe(path, "format=duration")["format"]["duration"])


def audio_duration(path: Path) -> float:
    return float(_probe(path, "stream=duration", "a:0")["streams"][0]["duration"])


def has_audio(path: Path) -> bool:
    return bool(_probe(path, "stream=index", "a:0")["streams"])


def resolution(path: Path) -> tuple[int, int]:
    s = _probe(path, "stream=width,height", "v:0")["streams"][0]
    return (int(s["width"]), int(s["height"]))


@pytest.fixture
def clip(tmp_path):
    return make_clip(tmp_path / "in.mp4")


@pytest.fixture
def title_graphic(tmp_path):
    """A 320x240 solid graphic so build_title_card has a background to composite on."""
    from PIL import Image
    p = tmp_path / "title.png"
    Image.new("RGB", (320, 240), (20, 40, 80)).save(p)
    return p


@pytest.fixture(autouse=True)
def temp_config(tmp_path, monkeypatch, title_graphic):
    """Redirect all CONFIG paths into tmp so tests never touch home/network."""
    from sermon_processor.config import CONFIG
    monkeypatch.setitem(CONFIG, "temp_dir", str(tmp_path / "temp"))
    monkeypatch.setitem(CONFIG, "local_output_dir", str(tmp_path / "out"))
    monkeypatch.setitem(CONFIG, "network_output_dir", str(tmp_path / "net"))
    monkeypatch.setitem(CONFIG, "config_file", str(tmp_path / "cfg.json"))
    monkeypatch.setitem(CONFIG, "title_graphic", str(title_graphic))
```

- [ ] **Step 5: Write `tests/test_config.py`**

```python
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
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest tests/test_config.py -v`
Expected: 2 passed. (`uv run` provisions Flask/Pillow/pytest on first call.)

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml sermon_processor/ tests/conftest.py tests/test_config.py
git rm main.py
git commit -m "Restructure to uv package + extract config module"
```

---

## Task 2: Pipeline foundation — run_cmd, ffprobe helpers, PipelineError

**Files:**
- Create: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Produces: `PipelineError`, `run_cmd(cmd, description="", progress_cb=None) -> CompletedProcess`, `ffmpeg_available() -> bool`, `probe_duration(path) -> float`, `probe_resolution(path) -> tuple[int,int]`, `timestamp_to_seconds(ts: str) -> float`.

- [ ] **Step 1: Write the failing test**

```python
import subprocess
import pytest

from sermon_processor import pipeline
from tests.conftest import format_duration


def test_timestamp_to_seconds():
    assert pipeline.timestamp_to_seconds("00:01:30") == 90
    assert pipeline.timestamp_to_seconds("01:30") == 90
    assert pipeline.timestamp_to_seconds("90") == 90


def test_ffmpeg_available():
    assert pipeline.ffmpeg_available() is True


def test_probe_helpers(clip):
    assert pipeline.probe_resolution(clip) == (320, 240)
    assert abs(pipeline.probe_duration(clip) - 6.0) < 0.3


def test_run_cmd_raises_pipeline_error_on_failure():
    with pytest.raises(pipeline.PipelineError):
        pipeline.run_cmd(["ffmpeg", "-nonsense-flag"], "bad command")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: FAIL — `ModuleNotFoundError` / `AttributeError` (pipeline not written yet).

- [ ] **Step 3: Write `sermon_processor/pipeline.py`**

```python
"""FFmpeg pipeline stages, lifted out of the CLI into reusable functions."""
import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import CONFIG


class PipelineError(Exception):
    """Raised on any ffmpeg/asset failure. Carries a human-readable message."""


def run_cmd(cmd, description="", progress_cb=None):
    """Run a subprocess; raise PipelineError (never sys.exit) on failure."""
    if progress_cb:
        progress_cb(description or "Running ffmpeg…")
    result = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if result.returncode != 0:
        raise PipelineError(f"{description or 'ffmpeg command'} failed:\n{result.stderr[-1500:]}")
    return result


def ffmpeg_available() -> bool:
    try:
        return subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def _probe(path, entries, select=None) -> dict:
    cmd = ["ffprobe", "-v", "error"]
    if select:
        cmd += ["-select_streams", select]
    cmd += ["-show_entries", entries, "-of", "json", str(path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise PipelineError(f"Could not read media info for {path}:\n{result.stderr[-500:]}")
    return json.loads(result.stdout)


def probe_duration(path) -> float:
    return float(_probe(path, "format=duration")["format"]["duration"])


def probe_resolution(path) -> tuple[int, int]:
    s = _probe(path, "stream=width,height", "v:0")["streams"][0]
    return (int(s["width"]), int(s["height"]))


def timestamp_to_seconds(ts: str) -> float:
    parts = [float(p) for p in ts.strip().split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add pipeline foundation: run_cmd, ffprobe helpers, timestamp parsing"
```

---

## Task 3: Pipeline — trim_video

**Files:**
- Modify: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `run_cmd`, `CONFIG`.
- Produces: `trim_video(input_path, start_sec, end_sec, output_path, progress_cb=None) -> None`.

- [ ] **Step 1: Write the failing test**

```python
def test_trim_video_duration(clip, tmp_path):
    out = tmp_path / "trimmed.mp4"
    pipeline.trim_video(clip, 1.0, 4.0, out)
    assert out.exists()
    assert abs(format_duration(out) - 3.0) < 0.3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py::test_trim_video_duration -v`
Expected: FAIL — `AttributeError: module 'sermon_processor.pipeline' has no attribute 'trim_video'`.

- [ ] **Step 3: Append `trim_video` to `pipeline.py`**

```python
def trim_video(input_path, start_sec, end_sec, output_path, progress_cb=None):
    """Accurate trim: -ss AFTER -i + re-encode so audio and video cut at the same
    instant. Stream-copy could only start on a keyframe (~every 4s), leaving a
    variable 30-50ms A/V offset. No -avoid_negative_ts (it desyncs the streams)."""
    duration = end_sec - start_sec
    run_cmd([
        "ffmpeg", "-y",
        "-i", input_path,
        "-ss", str(start_sec),
        "-t", str(duration),
        "-c:v", "libx264", "-crf", str(CONFIG["output_crf"]), "-preset", CONFIG["encode_preset"],
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ], f"Trimming to sermon window ({start_sec:.1f}s → {end_sec:.1f}s)", progress_cb)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py::test_trim_video_duration -v`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add trim_video (accurate seek + re-encode)"
```

---

## Task 4: Pipeline — apply_audio_offset

**Files:**
- Modify: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `run_cmd`, `CONFIG`, `shutil`.
- Produces: `apply_audio_offset(input_path, offset_ms, output_path, progress_cb=None) -> None`.

- [ ] **Step 1: Write the failing test**

```python
from tests.conftest import audio_duration


def test_offset_zero_copies(clip, tmp_path):
    out = tmp_path / "same.mp4"
    pipeline.apply_audio_offset(clip, 0, out)
    assert out.read_bytes() == clip.read_bytes()


def test_positive_offset_delays_audio(clip, tmp_path):
    out = tmp_path / "delayed.mp4"
    before = audio_duration(clip)
    pipeline.apply_audio_offset(clip, 500, out)
    assert audio_duration(out) - before > 0.3  # ~0.5s of leading silence added


def test_negative_offset_produces_valid_output(clip, tmp_path):
    out = tmp_path / "advanced.mp4"
    pipeline.apply_audio_offset(clip, -120, out)
    assert out.exists()
    assert abs(format_duration(out) - format_duration(clip)) < 0.5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py -k offset -v`
Expected: FAIL — `apply_audio_offset` not defined.

- [ ] **Step 3: Append `apply_audio_offset` to `pipeline.py`**

```python
def apply_audio_offset(input_path, offset_ms, output_path, progress_cb=None):
    """Shift audio to correct sync. Positive = audio lags → delay audio (adelay).
    Negative = audio leads → advance audio (two-input -itsoffset remap). Zero = copy."""
    if offset_ms == 0:
        if progress_cb:
            progress_cb("No audio correction needed — copying")
        shutil.copy2(input_path, output_path)
        return

    crf, preset = str(CONFIG["output_crf"]), CONFIG["encode_preset"]
    if offset_ms > 0:
        delay = int(offset_ms)
        run_cmd([
            "ffmpeg", "-y", "-i", input_path,
            "-af", f"adelay={delay}|{delay}",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            output_path,
        ], f"Delaying audio by {delay}ms", progress_cb)
    else:
        advance_sec = abs(offset_ms) / 1000.0
        run_cmd([
            "ffmpeg", "-y",
            "-itsoffset", str(advance_sec), "-i", input_path,
            "-i", input_path,
            "-map", "1:v:0", "-map", "0:a:0",
            "-c:v", "libx264", "-crf", crf, "-preset", preset,
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ], f"Advancing audio by {abs(offset_ms):.0f}ms", progress_cb)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py -k offset -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add apply_audio_offset (adelay / itsoffset / copy)"
```

---

## Task 5: Pipeline — build_title_card

Improvement over the CLI: normalize the composited card to the source video's resolution so concat is clean regardless of graphic size.

**Files:**
- Modify: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `run_cmd`, `probe_resolution`, `CONFIG`, Pillow.
- Produces: `build_title_card(title, date_str, output_path, video_path, progress_cb=None) -> None`.

- [ ] **Step 1: Write the failing test**

```python
from tests.conftest import resolution, has_audio


def test_title_card_matches_source_resolution(clip, tmp_path):
    out = tmp_path / "card.mp4"
    pipeline.build_title_card("Test Title", "June 30, 2026", out, clip)
    assert out.exists()
    assert resolution(out) == resolution(clip)   # (320, 240)
    assert abs(format_duration(out) - 4.0) < 0.3
    assert has_audio(out) is False               # -an: silent card


def test_title_card_missing_graphic_raises(clip, tmp_path, monkeypatch):
    from sermon_processor.config import CONFIG
    monkeypatch.setitem(CONFIG, "title_graphic", str(tmp_path / "nope.jpg"))
    with pytest.raises(pipeline.PipelineError, match="Title graphic not found"):
        pipeline.build_title_card("T", "D", tmp_path / "card.mp4", clip)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py -k title_card -v`
Expected: FAIL — `build_title_card` not defined.

- [ ] **Step 3: Append `build_title_card` to `pipeline.py`**

```python
def build_title_card(title, date_str, output_path, video_path, progress_cb=None):
    """Composite title + date onto the graphic (Pillow), normalized to the source
    resolution, then loop it into a silent 4-second clip."""
    if progress_cb:
        progress_cb("Rendering title card")
    graphic = Path(CONFIG["title_graphic"])
    if not graphic.exists():
        raise PipelineError(f"Title graphic not found at {graphic}. "
                            f"Set title_graphic to a valid path and retry.")

    w, h = probe_resolution(video_path)
    img = Image.open(graphic).convert("RGB").resize((w, h))
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(CONFIG["font_path"], CONFIG["title_font_size"])
        date_font = ImageFont.truetype(CONFIG["font_path"], CONFIG["date_font_size"])
    except OSError:
        raise PipelineError(f"Font not found at {CONFIG['font_path']}. "
                            f"Set font_path to a valid .ttf/.ttc and retry.")

    for text, font, y in [(title, title_font, CONFIG["title_y_pos"]),
                          (date_str, date_font, CONFIG["date_y_pos"])]:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) / 2, h * y), text, fill=CONFIG["text_color"], font=font)

    temp_dir = Path(CONFIG["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    png = temp_dir / "title_card_rendered.png"
    img.save(png)

    run_cmd([
        "ffmpeg", "-y", "-loop", "1", "-i", str(png), "-t", "4",
        "-c:v", "libx264", "-crf", str(CONFIG["output_crf"]), "-preset", CONFIG["encode_preset"],
        "-pix_fmt", "yuv420p", "-r", "30", "-an",
        output_path,
    ], "Encoding title card", progress_cb)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py -k title_card -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add build_title_card (Pillow, normalized to source resolution)"
```

---

## Task 6: Pipeline — concatenate_videos + copy_to_network

**Files:**
- Modify: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `run_cmd`, `CONFIG`, `shutil`.
- Produces: `concatenate_videos(title_card, sermon, output_path, progress_cb=None) -> None`; `copy_to_network(file_path) -> bool`.

- [ ] **Step 1: Write the failing test**

```python
def test_concatenate_lengths_add(clip, tmp_path):
    card = tmp_path / "card.mp4"
    pipeline.build_title_card("T", "D", card, clip)          # ~4s, silent
    body = tmp_path / "body.mp4"
    pipeline.trim_video(clip, 0.0, 3.0, body)                # ~3s
    out = tmp_path / "final.mp4"
    pipeline.concatenate_videos(card, body, out)
    assert out.exists()
    assert has_audio(out) is True
    assert abs(format_duration(out) - 7.0) < 0.6             # 4 + 3


def test_copy_to_network_skips_when_absent(clip, tmp_path, monkeypatch):
    from sermon_processor.config import CONFIG
    monkeypatch.setitem(CONFIG, "network_output_dir", str(tmp_path / "no_such_share"))
    assert pipeline.copy_to_network(clip) is False


def test_copy_to_network_copies_when_present(clip, tmp_path):
    from sermon_processor.config import CONFIG
    Path(CONFIG["network_output_dir"]).mkdir(parents=True, exist_ok=True)
    assert pipeline.copy_to_network(clip) is True
    assert (Path(CONFIG["network_output_dir"]) / clip.name).exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py -k "concatenate or network" -v`
Expected: FAIL — functions not defined.

- [ ] **Step 3: Append to `pipeline.py`**

```python
def concatenate_videos(title_card, sermon, output_path, progress_cb=None):
    """Add a silent audio track to the (silent) title card so stream layouts match,
    then concat-demux title card + sermon into the final MP4 (+faststart)."""
    temp_dir = Path(CONFIG["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)
    crf, preset = str(CONFIG["output_crf"]), CONFIG["encode_preset"]

    tc_with_audio = temp_dir / "title_card_audio.mp4"
    run_cmd([
        "ffmpeg", "-y", "-i", title_card,
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", "4", "-shortest",
        tc_with_audio,
    ], "Adding silent audio to title card", progress_cb)

    concat_list = temp_dir / "concat_list.txt"
    concat_list.write_text(
        f"file '{tc_with_audio.resolve()}'\nfile '{Path(sermon).resolve()}'\n"
    )
    run_cmd([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
        "-c:v", "libx264", "-crf", crf, "-preset", preset,
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        output_path,
    ], "Assembling final video", progress_cb)


def copy_to_network(file_path) -> bool:
    """Copy to the mounted share if reachable; return True if copied, False if skipped."""
    network_dir = Path(CONFIG["network_output_dir"])
    if not network_dir.exists():
        return False
    shutil.copy2(file_path, network_dir / Path(file_path).name)
    return True
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py -k "concatenate or network" -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add concatenate_videos + copy_to_network"
```

---

## Task 7: Pipeline — SermonJob, process orchestrator, finalize

**Files:**
- Modify: `sermon_processor/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: all stage functions above.
- Produces:
  - `@dataclass SermonJob(input_path: Path, start_sec: float, end_sec: float, offset_ms: float, title: str, date_iso: str)`
  - `display_date(date_iso: str) -> str` (e.g. `"June 30, 2026"`)
  - `output_filename(job: SermonJob) -> str` (`"YYYY-MM-DD_Title.mp4"`)
  - `process(job: SermonJob, progress_cb=None) -> Path` (returns preview path in `temp_dir`)
  - `finalize(preview_path: Path, job: SermonJob, copy_network: bool, progress_cb=None) -> dict` (`{"local_path": str, "network_copied": bool}`)

- [ ] **Step 1: Write the failing test**

```python
def _job(clip):
    return pipeline.SermonJob(input_path=clip, start_sec=0.0, end_sec=3.0,
                              offset_ms=0, title="Grace & Peace", date_iso="2026-06-30")


def test_display_date_and_filename(clip):
    job = _job(clip)
    assert pipeline.display_date("2026-06-30") == "June 30, 2026"
    assert pipeline.output_filename(job) == "2026-06-30_Grace_&_Peace.mp4"


def test_process_produces_preview(clip):
    preview = pipeline.process(_job(clip))
    assert preview.exists()
    assert abs(format_duration(preview) - 7.0) < 0.8   # 4s card + 3s body


def test_finalize_writes_local_and_reports_network(clip):
    from sermon_processor.config import CONFIG
    preview = pipeline.process(_job(clip))
    result = pipeline.finalize(preview, _job(clip), copy_network=False)
    assert Path(result["local_path"]).exists()
    assert result["local_path"].endswith("2026-06-30_Grace_&_Peace.mp4")
    assert result["network_copied"] is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py -k "display_date or process or finalize" -v`
Expected: FAIL — `SermonJob` / `process` not defined.

- [ ] **Step 3: Append to `pipeline.py`**

```python
@dataclass
class SermonJob:
    input_path: Path
    start_sec: float
    end_sec: float
    offset_ms: float
    title: str
    date_iso: str  # "YYYY-MM-DD"


def display_date(date_iso: str) -> str:
    return datetime.strptime(date_iso, "%Y-%m-%d").strftime("%B %-d, %Y")


def output_filename(job: SermonJob) -> str:
    safe = job.title.replace(" ", "_").replace("'", "").replace('"', "")
    return f"{job.date_iso}_{safe}.mp4"


def process(job: SermonJob, progress_cb=None) -> Path:
    """Run the full pipeline into a preview file in temp_dir. Returns its path."""
    temp = Path(CONFIG["temp_dir"])
    temp.mkdir(parents=True, exist_ok=True)
    trimmed, synced = temp / "01_trimmed.mp4", temp / "02_synced.mp4"
    card, preview = temp / "03_title_card.mp4", temp / "preview.mp4"

    trim_video(job.input_path, job.start_sec, job.end_sec, trimmed, progress_cb)
    apply_audio_offset(trimmed, job.offset_ms, synced, progress_cb)
    build_title_card(job.title, display_date(job.date_iso), card, job.input_path, progress_cb)
    concatenate_videos(card, synced, preview, progress_cb)
    return preview


def finalize(preview_path, job: SermonJob, copy_network: bool, progress_cb=None) -> dict:
    """Copy the approved preview to the local Sermons folder; optionally to the share."""
    local_dir = Path(CONFIG["local_output_dir"])
    local_dir.mkdir(parents=True, exist_ok=True)
    dest = local_dir / output_filename(job)
    if progress_cb:
        progress_cb(f"Saving to {dest}")
    shutil.copy2(preview_path, dest)
    network_copied = copy_to_network(dest) if copy_network else False
    return {"local_path": str(dest), "network_copied": network_copied}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: all pipeline tests pass.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/pipeline.py tests/test_pipeline.py
git commit -m "Add SermonJob, process orchestrator, and finalize"
```

---

## Task 8: Minimal CLI

Preserves a headless path for known-values re-runs.

**Files:**
- Create: `sermon_processor/cli.py`
- Test: `tests/test_pipeline.py` (CLI invocation via `main` with argv)

**Interfaces:**
- Consumes: `pipeline`, `config.load_saved_config`.
- Produces: `main(argv=None) -> None`.

- [ ] **Step 1: Write the failing test**

```python
def test_cli_end_to_end(clip, tmp_path, capsys):
    from sermon_processor.config import CONFIG
    from sermon_processor import cli
    cli.main([str(clip), "--start", "0", "--end", "3",
              "--title", "CLI Test", "--date", "2026-06-30", "--skip-network"])
    out = Path(CONFIG["local_output_dir"]) / "2026-06-30_CLI_Test.mp4"
    assert out.exists()
    assert "Done" in capsys.readouterr().out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_pipeline.py::test_cli_end_to_end -v`
Expected: FAIL — no module `sermon_processor.cli`.

- [ ] **Step 3: Write `sermon_processor/cli.py`**

```python
"""Thin command-line entry point over the pipeline (headless re-runs)."""
import argparse
import sys
from datetime import datetime
from pathlib import Path

from .config import load_saved_config
from . import pipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sermon processor (headless CLI)")
    parser.add_argument("input", help="Path to raw recording")
    parser.add_argument("--start", required=True, help="Sermon start (HH:MM:SS)")
    parser.add_argument("--end", required=True, help="Sermon end (HH:MM:SS)")
    parser.add_argument("--title", required=True, help="Sermon title")
    parser.add_argument("--offset", type=float, default=0.0,
                        help="Audio offset ms (positive delays, negative advances)")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")
    parser.add_argument("--skip-network", action="store_true", help="Skip network copy")
    args = parser.parse_args(argv)

    load_saved_config()
    if not pipeline.ffmpeg_available():
        print("ERROR: ffmpeg not found. Install with: brew install ffmpeg")
        sys.exit(1)
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: input file not found: {input_path}")
        sys.exit(1)

    job = pipeline.SermonJob(
        input_path=input_path,
        start_sec=pipeline.timestamp_to_seconds(args.start),
        end_sec=pipeline.timestamp_to_seconds(args.end),
        offset_ms=args.offset,
        title=args.title,
        date_iso=args.date or datetime.now().strftime("%Y-%m-%d"),
    )
    try:
        preview = pipeline.process(job, lambda m: print(f"  → {m}"))
        result = pipeline.finalize(preview, job, copy_network=not args.skip_network,
                                   progress_cb=lambda m: print(f"  → {m}"))
    except pipeline.PipelineError as e:
        print(f"\nERROR: {e}")
        sys.exit(1)

    print(f"\n✓ Done: {result['local_path']}")
    print(f"  Network: {'copied' if result['network_copied'] else 'not copied'}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_pipeline.py::test_cli_end_to_end -v`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/cli.py tests/test_pipeline.py
git commit -m "Add minimal CLI over the pipeline"
```

---

## Task 9: Server skeleton — Flask app, health, static serving, index shell

**Files:**
- Create: `sermon_processor/server.py`, `sermon_processor/web/index.html`, `sermon_processor/web/style.css`
- Test: `tests/test_server.py`

**Interfaces:**
- Produces: `app` (Flask), `SESSION` (dict), `main()`; routes `GET /`, `GET /api/health`, static files at root.

- [ ] **Step 1: Write the failing test**

```python
import pytest


@pytest.fixture
def client():
    from sermon_processor.server import app, SESSION
    SESSION.update(input_path=None, start_sec=None, end_sec=None,
                   offset_ms=0, title="", date_iso=None, preview_path=None)
    app.config.update(TESTING=True)
    return app.test_client()


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.get_json()["ffmpeg"] is True


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"Sermon" in r.data
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_server.py -v`
Expected: FAIL — no module `sermon_processor.server`.

- [ ] **Step 3: Write `sermon_processor/server.py`**

```python
"""Local Flask server: serves the UI and drives the pipeline. Single-user, one session."""
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, send_file, abort

from .config import CONFIG, load_saved_config
from . import pipeline

WEB_DIR = Path(__file__).parent / "web"
PORT = 8770

app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="")

SESSION = {
    "input_path": None, "start_sec": None, "end_sec": None,
    "offset_ms": 0, "title": "", "date_iso": None, "preview_path": None,
}


@app.route("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/api/health")
def health():
    return jsonify(ffmpeg=pipeline.ffmpeg_available())


def main():
    load_saved_config()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"Sermon Processor running at http://127.0.0.1:{PORT}  (Ctrl-C to quit)")
    app.run(host="127.0.0.1", port=PORT, debug=False)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Write `sermon_processor/web/index.html` (shell; expanded in Task 13+)**

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sermon Processor</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <header><h1>Sermon Processor</h1><div id="ffmpegWarn" class="warn hidden"></div></header>
  <main id="app"><p class="muted">Loading…</p></main>
  <script type="module" src="/js/main.js"></script>
</body>
</html>
```

- [ ] **Step 5: Write `sermon_processor/web/style.css`**

```css
:root { --bg:#12141a; --panel:#1b1e27; --fg:#e8eaf0; --muted:#8a90a2; --accent:#4f8cff; }
* { box-sizing: border-box; }
body { margin:0; font:16px/1.5 -apple-system, system-ui, sans-serif; background:var(--bg); color:var(--fg); }
header { padding:16px 24px; border-bottom:1px solid #2a2e3a; display:flex; align-items:center; gap:16px; }
h1 { font-size:20px; margin:0; }
main { max-width:900px; margin:0 auto; padding:24px; }
.step { background:var(--panel); border:1px solid #2a2e3a; border-radius:12px; padding:20px; margin-bottom:20px; }
.step h2 { font-size:16px; margin:0 0 12px; }
button { background:var(--accent); color:#fff; border:0; border-radius:8px; padding:10px 16px; font-size:15px; cursor:pointer; }
button.secondary { background:#2a2e3a; }
button:disabled { opacity:.4; cursor:not-allowed; }
input[type=text], input[type=date] { background:#0d0f14; color:var(--fg); border:1px solid #2a2e3a; border-radius:8px; padding:8px 10px; font-size:15px; }
video { width:100%; border-radius:8px; background:#000; }
.row { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
.muted { color:var(--muted); }
.warn { color:#ffb454; }
.hidden { display:none; }
.readout { font-variant-numeric:tabular-nums; font-weight:600; }
input[type=range] { width:100%; }
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv run pytest tests/test_server.py -v`
Expected: 2 passed.

- [ ] **Step 7: Commit**

```bash
git add sermon_processor/server.py sermon_processor/web/index.html sermon_processor/web/style.css tests/test_server.py
git commit -m "Add Flask server skeleton: health + static UI shell"
```

---

## Task 10: Server — pick-file, video streaming, set-params

**Files:**
- Modify: `sermon_processor/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `SESSION`, `pipeline.probe_duration`.
- Produces: `choose_file() -> str | None` (monkeypatchable); routes `POST /api/pick-file`, `GET /api/video`, `POST /api/set-params`.

- [ ] **Step 1: Write the failing test**

```python
def test_pick_file_sets_session(client, clip, monkeypatch):
    import sermon_processor.server as srv
    monkeypatch.setattr(srv, "choose_file", lambda: str(clip))
    r = client.post("/api/pick-file")
    body = r.get_json()
    assert body["name"] == clip.name
    assert body["duration"] > 0
    assert srv.SESSION["input_path"] == str(clip)


def test_pick_file_cancelled(client, monkeypatch):
    import sermon_processor.server as srv
    monkeypatch.setattr(srv, "choose_file", lambda: None)
    assert client.post("/api/pick-file").get_json()["cancelled"] is True


def test_set_params_updates_session(client):
    import sermon_processor.server as srv
    r = client.post("/api/set-params", json={
        "start_sec": 5.0, "end_sec": 100.0, "offset_ms": -40,
        "title": "Hope", "date_iso": "2026-06-30"})
    assert r.get_json()["ok"] is True
    assert srv.SESSION["end_sec"] == 100.0
    assert srv.SESSION["title"] == "Hope"


def test_video_requires_file(client):
    assert client.get("/api/video").status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_server.py -k "pick or set_params or video" -v`
Expected: FAIL — routes/`choose_file` not defined.

- [ ] **Step 3: Append to `server.py`** (before `def main()`)

```python
import subprocess


def choose_file():
    """Open the native macOS file dialog. Returns a POSIX path, or None if cancelled."""
    script = ('POSIX path of (choose file with prompt '
              '"Select the sermon recording")')
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        return None  # user cancelled
    return result.stdout.strip()


@app.post("/api/pick-file")
def pick_file():
    path = choose_file()
    if not path:
        return jsonify(cancelled=True)
    SESSION["input_path"] = path
    try:
        duration = pipeline.probe_duration(path)
    except pipeline.PipelineError as e:
        return jsonify(error=str(e)), 400
    return jsonify(name=Path(path).name, duration=duration)


@app.get("/api/video")
def video():
    if not SESSION["input_path"]:
        abort(404)
    return send_file(SESSION["input_path"], conditional=True)  # Range/seek support


@app.post("/api/set-params")
def set_params():
    data = request.get_json(force=True)
    for key in ("start_sec", "end_sec", "offset_ms", "title", "date_iso"):
        if key in data:
            SESSION[key] = data[key]
    return jsonify(ok=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_server.py -k "pick or set_params or video" -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/server.py tests/test_server.py
git commit -m "Add pick-file, video streaming, set-params endpoints"
```

---

## Task 11: Server — process (background), progress, preview, finalize

**Files:**
- Modify: `sermon_processor/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `SESSION`, `pipeline.SermonJob`, `pipeline.process`, `pipeline.finalize`.
- Produces: `JOB_STATE` (dict), `build_job() -> SermonJob`; routes `POST /api/process`, `GET /api/progress`, `GET /api/preview`, `POST /api/finalize`.

- [ ] **Step 1: Write the failing test**

```python
import time


def test_process_runs_in_background(client, clip, monkeypatch):
    import sermon_processor.server as srv
    srv.SESSION.update(input_path=str(clip), start_sec=0.0, end_sec=3.0,
                       offset_ms=0, title="BG", date_iso="2026-06-30")

    def fake_process(job, cb=None):
        if cb: cb("Trimming")
        out = Path(srv.CONFIG["temp_dir"]); out.mkdir(parents=True, exist_ok=True)
        p = out / "preview.mp4"; p.write_bytes(b"fake"); return p
    monkeypatch.setattr(srv.pipeline, "process", fake_process)

    assert client.post("/api/process").get_json()["ok"] is True
    for _ in range(50):
        st = client.get("/api/progress").get_json()
        if st["done"] or st["error"]:
            break
        time.sleep(0.05)
    assert st["done"] is True
    assert srv.SESSION["preview_path"].endswith("preview.mp4")


def test_finalize_copies_preview(client, clip, monkeypatch):
    import sermon_processor.server as srv
    preview = Path(srv.CONFIG["temp_dir"]); preview.mkdir(parents=True, exist_ok=True)
    pv = preview / "preview.mp4"; pv.write_bytes(clip.read_bytes())
    srv.SESSION.update(preview_path=str(pv), start_sec=0.0, end_sec=3.0,
                       offset_ms=0, title="Fin", date_iso="2026-06-30", input_path=str(clip))
    r = client.post("/api/finalize", json={"copy_network": False})
    body = r.get_json()
    assert body["network_copied"] is False
    assert Path(body["local_path"]).exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_server.py -k "process_runs or finalize" -v`
Expected: FAIL — process/finalize routes not defined.

- [ ] **Step 3: Append to `server.py`** (before `def main()`)

```python
JOB_STATE = {"running": False, "stage": "", "error": None, "done": False}


def build_job() -> pipeline.SermonJob:
    return pipeline.SermonJob(
        input_path=Path(SESSION["input_path"]),
        start_sec=float(SESSION["start_sec"]),
        end_sec=float(SESSION["end_sec"]),
        offset_ms=float(SESSION["offset_ms"]),
        title=SESSION["title"],
        date_iso=SESSION["date_iso"],
    )


def _run_process(job):
    JOB_STATE.update(running=True, stage="Starting…", error=None, done=False)
    try:
        preview = pipeline.process(job, lambda m: JOB_STATE.update(stage=m))
        SESSION["preview_path"] = str(preview)
        JOB_STATE.update(running=False, done=True, stage="Done")
    except Exception as e:  # PipelineError or unexpected — surface plainly
        JOB_STATE.update(running=False, error=str(e), stage="Failed")


@app.post("/api/process")
def process_route():
    threading.Thread(target=_run_process, args=(build_job(),), daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/progress")
def progress_route():
    return jsonify(JOB_STATE)


@app.get("/api/preview")
def preview_route():
    if not SESSION["preview_path"]:
        abort(404)
    return send_file(SESSION["preview_path"], conditional=True)


@app.post("/api/finalize")
def finalize_route():
    copy_network = bool(request.get_json(force=True).get("copy_network", False))
    try:
        result = pipeline.finalize(Path(SESSION["preview_path"]), build_job(), copy_network)
    except pipeline.PipelineError as e:
        return jsonify(error=str(e)), 400
    return jsonify(result)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_server.py -v`
Expected: all server tests pass.

- [ ] **Step 5: Commit**

```bash
git add sermon_processor/server.py tests/test_server.py
git commit -m "Add background process, progress polling, preview, finalize endpoints"
```

---

## Task 12: Server — sync-clip extraction

**Files:**
- Modify: `sermon_processor/pipeline.py` (add `extract_clip`), `sermon_processor/server.py`
- Test: `tests/test_pipeline.py`, `tests/test_server.py`

**Interfaces:**
- Produces: `pipeline.extract_clip(input_path, center_sec, window_sec, output_path) -> None`; route `POST /api/sync-clip` → `{"url": "/api/sync-clip-media?ts=..."}`; route `GET /api/sync-clip-media`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pipeline.py
def test_extract_clip(clip, tmp_path):
    out = tmp_path / "sync.mp4"
    pipeline.extract_clip(clip, center_sec=3.0, window_sec=2.0, output_path=out)
    assert out.exists()
    assert abs(format_duration(out) - 2.0) < 0.4
```

```python
# tests/test_server.py
def test_sync_clip_endpoint(client, clip, monkeypatch):
    import sermon_processor.server as srv
    srv.SESSION["input_path"] = str(clip)
    r = client.post("/api/sync-clip", json={"center_sec": 3.0, "window_sec": 2.0})
    assert "url" in r.get_json()
    assert client.get("/api/sync-clip-media").status_code == 200
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/ -k "extract_clip or sync_clip" -v`
Expected: FAIL — `extract_clip` / routes not defined.

- [ ] **Step 3: Append `extract_clip` to `pipeline.py`**

```python
def extract_clip(input_path, center_sec, window_sec, output_path):
    """Extract a short window around center_sec (video+audio) for the sync tool."""
    start = max(0.0, center_sec - window_sec / 2)
    run_cmd([
        "ffmpeg", "-y", "-ss", str(start), "-i", input_path, "-t", str(window_sec),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ], "Extracting sync clip")
```

- [ ] **Step 4: Append to `server.py`** (before `def main()`)

```python
@app.post("/api/sync-clip")
def sync_clip():
    if not SESSION["input_path"]:
        abort(404)
    data = request.get_json(force=True)
    temp = Path(CONFIG["temp_dir"]); temp.mkdir(parents=True, exist_ok=True)
    out = temp / "sync_clip.mp4"
    try:
        pipeline.extract_clip(SESSION["input_path"],
                              float(data["center_sec"]),
                              float(data.get("window_sec", 12)), out)
    except pipeline.PipelineError as e:
        return jsonify(error=str(e)), 400
    return jsonify(url="/api/sync-clip-media")


@app.get("/api/sync-clip-media")
def sync_clip_media():
    path = Path(CONFIG["temp_dir"]) / "sync_clip.mp4"
    if not path.exists():
        abort(404)
    return send_file(path, conditional=True)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/ -k "extract_clip or sync_clip" -v`
Expected: 2 passed.

- [ ] **Step 6: Commit**

```bash
git add sermon_processor/pipeline.py sermon_processor/server.py tests/
git commit -m "Add sync-clip extraction endpoint"
```

---

## Task 13: Web UI — api.js, format.js, and main.js (pick + scrub + details)

Non-sync UI. Verified manually in the browser.

**Files:**
- Create: `sermon_processor/web/js/api.js`, `sermon_processor/web/js/format.js`, `sermon_processor/web/js/main.js`
- Modify: `sermon_processor/web/index.html`

**Interfaces:**
- `api.js` exports: `health, pickFile, loadSyncClip, setParams, startProcess, getProgress, finalize`.
- `format.js` exports: `fmt(sec) -> string`.
- `main.js`: builds the step DOM, wires pick/scrub/details, exposes module-level `state`.

- [ ] **Step 1: Write `sermon_processor/web/js/api.js`**

```javascript
async function post(url, body) {
  const opts = { method: "POST" };
  if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  return (await fetch(url, opts)).json();
}
export const health = async () => (await fetch("/api/health")).json();
export const pickFile = () => post("/api/pick-file");
export const loadSyncClip = (centerSec, windowSec = 12) =>
  post("/api/sync-clip", { center_sec: centerSec, window_sec: windowSec });
export const setParams = (params) => post("/api/set-params", params);
export const startProcess = () => post("/api/process");
export const getProgress = async () => (await fetch("/api/progress")).json();
export const finalize = (copyNetwork) => post("/api/finalize", { copy_network: copyNetwork });
```

- [ ] **Step 2: Write `sermon_processor/web/js/format.js`**

```javascript
export function fmt(sec) {
  if (sec == null || isNaN(sec)) return "—";
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = (sec % 60).toFixed(2).padStart(5, "0");
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${s}`;
}
```

- [ ] **Step 3: Replace `<main id="app">` contents in `index.html` with the step markup**

```html
  <main id="app">
    <section class="step">
      <h2>1 · Pick recording</h2>
      <div class="row">
        <button id="pickBtn">Choose recording…</button>
        <span id="fileName" class="muted">No file selected</span>
      </div>
    </section>

    <section class="step" id="scrubStep">
      <h2>2 · Start &amp; stop</h2>
      <video id="video" controls preload="metadata"></video>
      <div class="row" style="margin-top:12px">
        <button class="secondary" id="back">◀ frame</button>
        <button class="secondary" id="fwd">frame ▶</button>
        <button id="setStart">Set start</button>
        <span>Start: <span id="startLabel" class="readout">—</span></span>
        <button id="setEnd">Set end</button>
        <span>End: <span id="endLabel" class="readout">—</span></span>
      </div>
    </section>

    <section class="step" id="syncStep">
      <h2>3 · Sync (lip-match)</h2>
      <p class="muted">Park the video on a clear talking moment, then load the sync clip.</p>
      <button id="loadSync">Load sync clip</button>
      <div id="syncArea" class="hidden" style="margin-top:12px">
        <video id="syncVideo" muted loop controls></video>
        <div class="row" style="margin-top:12px">
          <span>Audio offset:</span>
          <span id="syncReadout" class="readout">+0 ms</span>
          <button class="secondary" id="syncReset">Reset to 0</button>
        </div>
        <input type="range" id="syncSlider" min="-250" max="250" step="5" value="0">
      </div>
    </section>

    <section class="step">
      <h2>4 · Details</h2>
      <div class="row">
        <label>Title <input type="text" id="title" placeholder="Sermon title"></label>
        <label>Date <input type="date" id="date"></label>
      </div>
    </section>

    <section class="step">
      <h2>5 · Process</h2>
      <button id="processBtn" disabled>Process</button>
      <div id="progress" class="muted" style="margin-top:12px"></div>
    </section>

    <section class="step hidden" id="reviewStep">
      <h2>6 · Review &amp; finalize</h2>
      <video id="reviewVideo" controls></video>
      <div class="row" style="margin-top:12px">
        <label><input type="checkbox" id="copyNetwork"> Copy to network share</label>
        <button id="finalizeBtn">Approve &amp; finalize</button>
      </div>
      <div id="finalResult" class="muted" style="margin-top:12px"></div>
    </section>
```

- [ ] **Step 4: Write `sermon_processor/web/js/main.js` (pick + scrub + details; sync/process wired in Tasks 14–15)**

```javascript
import * as api from "./api.js";
import { fmt } from "./format.js";
import * as sync from "./sync.js";

const state = { fileLoaded: false, startSec: null, endSec: null };
const $ = (id) => document.getElementById(id);

// ffmpeg availability banner
api.health().then((h) => {
  if (!h.ffmpeg) {
    const w = $("ffmpegWarn");
    w.textContent = "⚠ ffmpeg not found — install with: brew install ffmpeg";
    w.classList.remove("hidden");
  }
});

// Default date to today (browser-local).
$("date").value = new Date().toISOString().slice(0, 10);

function updateProcessEnabled() {
  $("processBtn").disabled = !(
    state.fileLoaded && state.startSec != null && state.endSec != null && $("title").value.trim()
  );
}
$("title").addEventListener("input", updateProcessEnabled);

// 1 · Pick
$("pickBtn").addEventListener("click", async () => {
  const res = await api.pickFile();
  if (res.cancelled) return;
  if (res.error) { alert(res.error); return; }
  state.fileLoaded = true;
  $("fileName").textContent = res.name;
  const v = $("video");
  v.src = "/api/video?ts=" + Date.now();
  v.load();
  updateProcessEnabled();
});

// 2 · Start / stop
const video = $("video");
$("setStart").addEventListener("click", () => {
  state.startSec = video.currentTime;
  $("startLabel").textContent = fmt(state.startSec);
  updateProcessEnabled();
});
$("setEnd").addEventListener("click", () => {
  state.endSec = video.currentTime;
  $("endLabel").textContent = fmt(state.endSec);
  updateProcessEnabled();
});
$("back").addEventListener("click", () => { video.currentTime = Math.max(0, video.currentTime - 1 / 30); });
$("fwd").addEventListener("click", () => { video.currentTime += 1 / 30; });

// 3 · Sync (implemented in sync.js; wired in Task 14)
$("loadSync").addEventListener("click", async () => {
  const res = await api.loadSyncClip(video.currentTime);
  if (res.error) { alert(res.error); return; }
  $("syncArea").classList.remove("hidden");
  const sv = $("syncVideo");
  sv.src = res.url + "?ts=" + Date.now();
  await sync.initSync(sv.src, sv, $("syncSlider"), $("syncReadout"), $("syncReset"));
});

export { state, updateProcessEnabled };
```

- [ ] **Step 5: Create a temporary `sync.js` stub so the module import resolves**

*(The real implementation lands in Task 14; this stub keeps the page loading meanwhile.)*

```javascript
// sermon_processor/web/js/sync.js — STUB, replaced in Task 14
export async function initSync() { console.warn("sync stub"); }
export function getOffsetMs() { return 0; }
export function teardown() {}
```

- [ ] **Step 6: Manual verification**

Run: `uv run python -m sermon_processor.server`
In the browser that opens:
1. Click **Choose recording…**, pick a real `.mov`/`.mp4`. Filename appears; video loads and scrubs.
2. Seek and click **Set start** / **Set end** — timestamps update.
3. Type a **Title**; the **Process** button enables.
4. **Load sync clip** reveals the sync area with the clip (audio slider inert for now — that's Task 14).
Stop the server with Ctrl-C.

- [ ] **Step 7: Commit**

```bash
git add sermon_processor/web/
git commit -m "Add web UI: pick, scrub/start-stop, details (sync stubbed)"
```

---

## Task 14: Web UI — live lip-sync tool (RISK GATE)

This is the spec's flagged risk. Build the live Web Audio slider, then **validate**. If too jittery, stop and do Task 17 (server-side re-render fallback) instead.

**Files:**
- Modify (replace stub): `sermon_processor/web/js/sync.js`

**Interfaces:**
- Consumes: sync clip media URL, the `<video id="syncVideo">`, slider/readout/reset elements.
- Produces: `initSync(clipUrl, videoEl, sliderEl, readoutEl, resetBtn) -> Promise<void>`, `getOffsetMs() -> number`, `teardown() -> void`.

**Mechanism:** the muted `<video>` plays smoothly (native, master clock). Audio is decoded once into an `AudioBuffer` and played via a `BufferSource`; whenever it drifts >30ms from `video.currentTime + offset` (including at each loop wrap), it re-schedules. Small offsets (<150ms) make approximate lock imperceptible.

- [ ] **Step 1: Replace `sermon_processor/web/js/sync.js` with the live implementation**

```javascript
let ctx = null, buffer = null, source = null, video = null;
let offsetSec = 0, running = false, rafId = null, srcStart = 0, srcPos = 0;

export async function initSync(clipUrl, videoEl, sliderEl, readoutEl, resetBtn) {
  teardown();
  video = videoEl;
  ctx = new (window.AudioContext || window.webkitAudioContext)();
  const arr = await (await fetch(clipUrl)).arrayBuffer();
  buffer = await ctx.decodeAudioData(arr);

  const applySlider = () => {
    offsetSec = Number(sliderEl.value) / 1000;
    const v = Number(sliderEl.value);
    readoutEl.textContent = `${v >= 0 ? "+" : ""}${v} ms`;
  };
  sliderEl.addEventListener("input", applySlider);
  resetBtn.addEventListener("click", () => { sliderEl.value = 0; applySlider(); });
  applySlider();

  video.addEventListener("play", start);
  video.addEventListener("pause", stop);
  video.addEventListener("seeking", () => { if (running) resyncNow(); });
}

function wrap(pos) { return ((pos % buffer.duration) + buffer.duration) % buffer.duration; }

function startSource(atPos) {
  if (source) { try { source.stop(); } catch (e) {} }
  source = ctx.createBufferSource();
  source.buffer = buffer;
  source.connect(ctx.destination);
  const pos = wrap(atPos);
  source.start(0, pos);
  srcStart = ctx.currentTime;
  srcPos = pos;
}

const desiredPos = () => video.currentTime + offsetSec;
const currentPos = () => srcPos + (ctx.currentTime - srcStart);
function resyncNow() { if (buffer) startSource(desiredPos()); }

function start() {
  if (running) return;
  if (ctx.state === "suspended") ctx.resume();
  running = true;
  resyncNow();
  loop();
}
function stop() {
  running = false;
  if (rafId) cancelAnimationFrame(rafId);
  if (source) { try { source.stop(); } catch (e) {} source = null; }
}
function loop() {
  if (!running) return;
  let d = desiredPos() - currentPos();
  const dur = buffer.duration;
  if (d > dur / 2) d -= dur;
  if (d < -dur / 2) d += dur;
  if (Math.abs(d) > 0.03) resyncNow();
  rafId = requestAnimationFrame(loop);
}

export function getOffsetMs() { return Math.round(offsetSec * 1000); }
export function teardown() {
  stop();
  if (ctx) { ctx.close(); ctx = null; }
  buffer = null;
}
```

- [ ] **Step 2: Manual validation (the gate)**

Run: `uv run python -m sermon_processor.server`
1. Pick a real recording, **Load sync clip** on a talking moment, press play on the sync video.
2. Confirm audio plays and stays roughly aligned; drag the slider and confirm audio shifts audibly.
3. Judge: is lip-sync adjustment usable (no distracting stutter)?
   - **Usable →** proceed to Task 15.
   - **Too jittery →** stop here; implement Task 17 (server-side re-render), then proceed.

- [ ] **Step 3: Commit**

```bash
git add sermon_processor/web/js/sync.js
git commit -m "Add live Web Audio lip-sync tool"
```

---

## Task 15: Web UI — process, progress, review, finalize

**Files:**
- Modify: `sermon_processor/web/js/main.js`

**Interfaces:**
- Consumes: `api.setParams/startProcess/getProgress/finalize`, `sync.getOffsetMs`, `state` from main.js.

- [ ] **Step 1: Append process/review/finalize wiring to `main.js`** (after the `export` line, move the export to the end)

```javascript
// 5 · Process
$("processBtn").addEventListener("click", async () => {
  await api.setParams({
    start_sec: state.startSec,
    end_sec: state.endSec,
    offset_ms: sync.getOffsetMs(),
    title: $("title").value.trim(),
    date_iso: $("date").value,
  });
  $("processBtn").disabled = true;
  $("progress").textContent = "Starting…";
  await api.startProcess();
  pollProgress();
});

function pollProgress() {
  const timer = setInterval(async () => {
    const st = await api.getProgress();
    if (st.error) {
      clearInterval(timer);
      $("progress").textContent = "Error: " + st.error;
      $("processBtn").disabled = false;
      return;
    }
    $("progress").textContent = st.stage;
    if (st.done) {
      clearInterval(timer);
      $("progress").textContent = "Done — review below.";
      const rv = $("reviewVideo");
      rv.src = "/api/preview?ts=" + Date.now();
      rv.load();
      $("reviewStep").classList.remove("hidden");
      $("reviewStep").scrollIntoView({ behavior: "smooth" });
    }
  }, 1000);
}

// 6 · Finalize
$("finalizeBtn").addEventListener("click", async () => {
  $("finalizeBtn").disabled = true;
  const res = await api.finalize($("copyNetwork").checked);
  if (res.error) {
    $("finalResult").textContent = "Error: " + res.error;
    $("finalizeBtn").disabled = false;
    return;
  }
  const net = res.network_copied ? "copied to network" : "not copied to network";
  $("finalResult").textContent = `✓ Saved: ${res.local_path} (${net})`;
});
```

*(Ensure `export { state, updateProcessEnabled };` remains the last line of the file.)*

- [ ] **Step 2: Manual verification (full happy path)**

Run: `uv run python -m sermon_processor.server`
1. Pick recording → set start/stop → dial sync → enter title → **Process**.
2. Watch the progress line advance through the stages.
3. When review appears, play the finished clip; toggle **Copy to network** off; click **Approve & finalize**.
4. Confirm the success line shows the saved path and that the file exists in `~/Desktop/Sermons/`.

- [ ] **Step 3: Commit**

```bash
git add sermon_processor/web/js/main.js
git commit -m "Wire process/progress/review/finalize in the UI"
```

---

## Task 16: Packaging — launcher, install.sh, docs

**Files:**
- Create: `launch_sermon_app.command`
- Modify: `install.sh`, `README.md`, `CLAUDE.md`

**Interfaces:**
- `install.sh` writes an absolute-path launcher to the Desktop and a `process-sermon` CLI shim to `~/.local/bin`, both invoking `uv run` in the project directory.

- [ ] **Step 1: Create `launch_sermon_app.command` (committed template; install.sh writes the real one with the absolute path)**

```bash
#!/bin/bash
# Double-click launcher for the Sermon Processor web app.
# install.sh regenerates this on the Desktop with PROJECT_DIR filled in.
set -euo pipefail
cd "PROJECT_DIR_PLACEHOLDER"
exec uv run python -m sermon_processor.server
```

- [ ] **Step 2: Replace section 4 of `install.sh`** (the block from `# ── 4. Install the process-sermon command` through the `chmod +x "$BIN_DIR/$COMMAND_NAME"` line) with:

```bash
# ── 4. Install the CLI shim + double-click launcher ───────────────────────────
echo ""
echo "▶ Installing the '$COMMAND_NAME' CLI to $BIN_DIR..."
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/$COMMAND_NAME" <<EOF
#!/bin/bash
cd "$SCRIPT_DIR"
exec uv run python -m sermon_processor.cli "\$@"
EOF
chmod +x "$BIN_DIR/$COMMAND_NAME"

echo "▶ Installing the double-click launcher to the Desktop..."
LAUNCHER="$HOME/Desktop/Sermon Processor.command"
sed "s|PROJECT_DIR_PLACEHOLDER|$SCRIPT_DIR|" "$SCRIPT_DIR/launch_sermon_app.command" > "$LAUNCHER"
chmod +x "$LAUNCHER"

echo "▶ Priming the Python environment (uv sync)..."
( cd "$SCRIPT_DIR" && uv sync )
```

- [ ] **Step 3: Update the "Next steps" summary in `install.sh`** (replace the test-run block, lines showing `$COMMAND_NAME recording.mov ...`, with):

```bash
echo "  2. Launch the app:"
echo "       Double-click 'Sermon Processor' on your Desktop"
echo "       (or run: $COMMAND_NAME <recording> --start .. --end .. --title \"..\")"
```

- [ ] **Step 4: Update `README.md` and `CLAUDE.md`**

In `CLAUDE.md`, replace the "What this is" and "Commands" sections to describe the app:

```markdown
## What this is

A local web app that automates the weekly sermon video workflow on macOS:
pick a recording, mark start/stop, dial in audio sync by lip-matching, then
process → review → finalize (local save + optional network copy). A Flask
server (`sermon_processor/server.py`) serves a vanilla-JS UI and drives the
ffmpeg pipeline (`sermon_processor/pipeline.py`). A minimal CLI
(`sermon_processor/cli.py`) remains for headless re-runs.

## Commands

    # Install on a fresh Mac (Homebrew, ffmpeg, uv; Desktop launcher + CLI shim)
    bash install.sh

    # Launch the app (double-click "Sermon Processor" on the Desktop), or:
    uv run python -m sermon_processor.server

    # Headless CLI re-run
    uv run python -m sermon_processor.cli <recording> --start HH:MM:SS --end HH:MM:SS --title "Title"

    # Tests
    uv run pytest -v
```

- [ ] **Step 5: Manual verification**

Run: `bash install.sh`
Confirm: no errors; "Sermon Processor.command" appears on the Desktop; double-clicking it opens the browser to the app; `process-sermon --help` works in a new terminal.

- [ ] **Step 6: Commit**

```bash
git add install.sh launch_sermon_app.command README.md CLAUDE.md
git commit -m "Package as double-click app + uv-based CLI shim; update docs"
```

---

## Task 17 (OPTIONAL — only if Task 14's live sync is too jittery): server-side sync re-render

Fallback: instead of live Web Audio, re-render the 12s clip at the chosen offset on the server (~1–2s per adjustment).

**Files:**
- Modify: `sermon_processor/server.py`, `sermon_processor/web/js/sync.js`, `sermon_processor/web/index.html`
- Test: `tests/test_server.py`

**Interfaces:**
- Produces: route `POST /api/sync-render` (body `{offset_ms}`) → re-applies `apply_audio_offset` to the current sync clip → `{"url": "/api/sync-clip-media?ts=..."}`.

- [ ] **Step 1: Write the failing test**

```python
def test_sync_render_endpoint(client, clip, monkeypatch):
    import sermon_processor.server as srv
    srv.SESSION["input_path"] = str(clip)
    client.post("/api/sync-clip", json={"center_sec": 3.0, "window_sec": 2.0})
    r = client.post("/api/sync-render", json={"offset_ms": 80})
    assert "url" in r.get_json()
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/test_server.py::test_sync_render_endpoint -v`
Expected: FAIL — route not defined.

- [ ] **Step 3: Append to `server.py`**

```python
@app.post("/api/sync-render")
def sync_render():
    temp = Path(CONFIG["temp_dir"])
    src = temp / "sync_clip.mp4"
    if not src.exists():
        abort(404)
    out = temp / "sync_clip_rendered.mp4"
    try:
        pipeline.apply_audio_offset(src, float(request.get_json(force=True)["offset_ms"]), out)
    except pipeline.PipelineError as e:
        return jsonify(error=str(e)), 400
    # Serve the rendered file as the sync media.
    out.replace(temp / "sync_clip.mp4")
    return jsonify(url="/api/sync-clip-media")
```

*(Note: re-render mutates the working `sync_clip.mp4`. Re-extract via `/api/sync-clip` to reset to the original before rendering a different offset — the UI does this on each slider "change".)*

- [ ] **Step 4: Replace `sync.js` with the re-render variant**

```javascript
let clipUrl = null, videoEl = null, offsetMs = 0;

export async function initSync(url, video, slider, readout, resetBtn) {
  clipUrl = url; videoEl = video; offsetMs = 0;
  const apply = () => {
    offsetMs = Number(slider.value);
    readout.textContent = `${offsetMs >= 0 ? "+" : ""}${offsetMs} ms`;
  };
  slider.addEventListener("input", apply);
  slider.addEventListener("change", render);       // re-render on release
  resetBtn.addEventListener("click", () => { slider.value = 0; apply(); render(); });
  apply();
}

async function render() {
  const res = await (await fetch("/api/sync-render", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ offset_ms: offsetMs }),
  })).json();
  if (res.url) {
    const t = videoEl.currentTime;
    videoEl.src = res.url + "?ts=" + Date.now();
    videoEl.load();
    videoEl.addEventListener("loadeddata", () => { videoEl.currentTime = t; videoEl.play(); }, { once: true });
  }
}

export function getOffsetMs() { return offsetMs; }
export function teardown() {}
```

- [ ] **Step 5: Run tests + manual check, then commit**

Run: `uv run pytest tests/test_server.py -v` → passes. Manual: slide → release → clip re-renders and plays at the new offset.

```bash
git add sermon_processor/server.py sermon_processor/web/js/sync.js tests/test_server.py
git commit -m "Add server-side sync re-render fallback"
```

---

## Final verification

- [ ] Run the full suite: `uv run pytest -v` — all pass.
- [ ] Launch the app and complete one real recording end-to-end (pick → start/stop → sync → process → review → finalize), confirming the file lands in `~/Desktop/Sermons/`.
- [ ] Confirm the CLI still works: `uv run python -m sermon_processor.cli <clip> --start 0 --end 10 --title "Smoke" --skip-network`.
