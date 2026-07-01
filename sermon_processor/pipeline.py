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
            "-i", input_path,
            "-itsoffset", str(advance_sec), "-i", input_path,
            "-map", "1:v:0", "-map", "0:a:0",
            "-c:v", "libx264", "-crf", crf, "-preset", preset,
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ], f"Advancing audio by {abs(offset_ms):.0f}ms", progress_cb)
