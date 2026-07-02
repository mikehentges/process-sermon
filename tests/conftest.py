import json
import re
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


def stream_start_time(path: Path, select: str) -> float:
    """start_time (seconds) of the selected stream (e.g. 'v:0' or 'a:0')."""
    return float(_probe(path, "stream=start_time", select)["streams"][0]["start_time"])


def mean_volume_db(path: Path, start: float, duration: float) -> float:
    """Mean audio volume (dBFS) of the window [start, start+duration) via ffmpeg's
    volumedetect filter. True digital silence reads ~-91 dB; the 440Hz test tone
    reads ~-24 dB — a huge, unambiguous margin for silence-vs-tone assertions."""
    out = subprocess.run([
        "ffmpeg", "-ss", str(start), "-t", str(duration), "-i", str(path),
        "-af", "volumedetect", "-f", "null", "-",
    ], capture_output=True, text=True).stderr
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", out)
    assert m, f"volumedetect produced no mean_volume for {path}:\n{out[-1000:]}"
    return float(m.group(1))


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
    snapshot = dict(CONFIG)
    monkeypatch.setitem(CONFIG, "temp_dir", str(tmp_path / "temp"))
    monkeypatch.setitem(CONFIG, "local_output_dir", str(tmp_path / "out"))
    monkeypatch.setitem(CONFIG, "network_output_dir", str(tmp_path / "net"))
    monkeypatch.setitem(CONFIG, "config_file", str(tmp_path / "cfg.json"))
    monkeypatch.setitem(CONFIG, "title_graphic", str(title_graphic))
    yield
    CONFIG.clear()
    CONFIG.update(snapshot)
