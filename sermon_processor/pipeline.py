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
        raise PipelineError(f"Could not read media info for {path}:\n{result.stderr[-1500:]}")
    return json.loads(result.stdout)


def probe_duration(path) -> float:
    return float(_probe(path, "format=duration")["format"]["duration"])


def probe_resolution(path) -> tuple[int, int]:
    streams = _probe(path, "stream=width,height", "v:0")["streams"]
    if not streams:
        raise PipelineError(f"No video stream found in {path}")
    s = streams[0]
    return (int(s["width"]), int(s["height"]))


def timestamp_to_seconds(ts: str) -> float:
    parts = [float(p) for p in ts.strip().split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]
