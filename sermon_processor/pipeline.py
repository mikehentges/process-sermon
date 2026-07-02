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
    """Copy to the mounted share if reachable; return True if copied, False if skipped.
    A missing share is a routine occurrence (Finder mount not connected), not an
    error — warn and skip rather than raising."""
    network_dir = Path(CONFIG["network_output_dir"])
    if not network_dir.exists():
        print(f"  Warning: network share not reachable at {network_dir} — skipping network copy.")
        return False
    shutil.copy2(file_path, network_dir / Path(file_path).name)
    return True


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
    safe = (job.title.replace(" ", "_").replace("'", "").replace('"', "")
            .replace("/", "-").replace(":", "-"))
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


def extract_clip(input_path, center_sec, window_sec, output_path):
    """Extract a short window (video+audio) around center_sec for the live sync
    tool. Fast seek (-ss before -i) is fine here — this is a disposable preview,
    not the final trim, and re-encoding preserves the window's relative A/V
    alignment, which is all that matters for judging lip-sync."""
    start = max(0.0, center_sec - window_sec / 2)
    run_cmd([
        "ffmpeg", "-y", "-ss", str(start), "-i", input_path, "-t", str(window_sec),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ], "Extracting sync clip")


def finalize(preview_path, job: SermonJob, copy_network: bool, progress_cb=None) -> dict:
    """Copy the approved preview to the local Sermons folder; optionally to the share."""
    local_dir = Path(CONFIG["local_output_dir"])
    dest = local_dir / output_filename(job)
    if progress_cb:
        progress_cb(f"Saving to {dest}")
    try:
        local_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(preview_path, dest)
    except OSError as e:
        raise PipelineError(f"Could not save file to {dest}: {e}")
    network_copied = copy_to_network(dest) if copy_network else False
    return {"local_path": str(dest), "network_copied": network_copied}
