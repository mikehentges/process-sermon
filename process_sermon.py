#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=12.1.1"]
# ///
"""
process_sermon.py — Automated sermon video processor
=====================================================
Usage:
    process-sermon recording.mov \\
        --start 00:18:34 --end 00:47:12 --title "Sermon Title Here"

Optional flags:
    --offset <ms>       Audio offset in milliseconds (positive = delay audio,
                        negative = advance audio). Overrides stored value.
    --no-auto-offset    Skip stream-offset detection, use stored value only.
    --skip-network      Skip copying to network drive.
    --keep-temp         Keep intermediate temp files for debugging.
"""

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION — edit these once for your setup
# ─────────────────────────────────────────────────────────────────────────────
CONFIG = {
    # Path to your title card graphic (PNG recommended, matches your video resolution)
    "title_graphic": str(Path.home() / "SermonAssets" / "title_card_background.jpg"),

    # Network drive — mount via Finder > Go > Connect to Server > smb://hc_share/public
    # Once mounted, Mac makes it available at /Volumes/public
    "network_output_dir": "/Volumes/public/sermon_recordings",

    # Local output folder (always saved here regardless of network status)
    "local_output_dir": str(Path.home() / "Desktop" / "Sermons"),

    # Temp working directory (cleaned up after each run)
    "temp_dir": "/tmp/sermon_processor",

    # Font for title card text overlay — change to any .ttf/.ttc on your Mac
    # Run `fc-list | grep -i helvetica` in Terminal to find exact path
    "font_path": "/System/Library/Fonts/Helvetica.ttc",
    # Avenir Book date:124, title: 57

    # Title text position as fraction of frame height (0.0 = top, 1.0 = bottom)
    # Adjust so text lands on the right spot in your graphic
    "title_y_pos": 0.3,   # Sermon title vertical position
    "date_y_pos":  0.35,   # Date line vertical position

    # Title card font sizes (pixels)
    "title_font_size": 57,
    "date_font_size": 124,

    # Text color for title card overlay
    "text_color": "white",

    # Output video quality (18 = high, 23 = default, 28 = smaller file)
    "output_crf": 22,

    # Encoding speed (ultrafast/fast/medium/slow — faster = slightly larger file)
    "encode_preset": "fast",

    # Stored audio offset from last successful detection (milliseconds)
    # Updated automatically — you can also set this manually
    "default_audio_offset_ms": 0,

    # Path where settings persist across runs
    "config_file": str(Path.home() / ".sermon_processor.json"),
}
# ─────────────────────────────────────────────────────────────────────────────


def load_saved_config():
    """Merge any saved settings (offset, paths) from the config file."""
    config_path = Path(CONFIG["config_file"])
    if config_path.exists():
        try:
            with open(config_path) as f:
                saved = json.load(f)
            CONFIG.update(saved)
        except (json.JSONDecodeError, IOError):
            pass  # Ignore corrupt config, use defaults


def save_config():
    """Persist settings that should survive across runs."""
    saveable_keys = [
        "default_audio_offset_ms", "title_graphic", "font_path",
        "network_output_dir", "local_output_dir",
        "title_y_pos", "date_y_pos", "title_font_size", "date_font_size",
        "text_color", "output_crf", "encode_preset",
    ]
    with open(CONFIG["config_file"], "w") as f:
        json.dump({k: CONFIG[k] for k in saveable_keys}, f, indent=2)
    print(f"    Config saved → {CONFIG['config_file']}")


def run_cmd(cmd, description="", check=True, capture=True):
    """Run a subprocess command with tidy logging."""
    label = description or f"Running: {' '.join(str(c) for c in cmd)}"
    print(f"  → {label}")
    result = subprocess.run(
        [str(c) for c in cmd],
        capture_output=capture,
        text=True
    )
    if check and result.returncode != 0:
        print(f"\n  ERROR during: {label}")
        print(f"  stderr: {result.stderr[-2000:]}")  # last 2000 chars to avoid wall of text
        sys.exit(1)
    return result


def check_dependencies():
    """Verify FFmpeg is installed and accessible."""
    result = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
    if result.returncode != 0:
        print("\nERROR: FFmpeg not found.")
        print("  Install via Homebrew:  brew install ffmpeg")
        sys.exit(1)


def timestamp_to_seconds(ts: str) -> float:
    """Convert HH:MM:SS or MM:SS timestamp string to total seconds."""
    parts = ts.strip().split(":")
    parts = [float(p) for p in parts]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    elif len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def detect_audio_offset(video_path: Path) -> float:
    """
    Detect audio/video sync offset by comparing audio and video stream
    start times reported by ffprobe. Returns offset in milliseconds.

    A positive result means the audio starts AFTER the video (audio lags).
    A negative result means the audio starts BEFORE the video (audio leads).
    """
    result = run_cmd(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", video_path],
        "Reading stream timestamps (ffprobe)",
        check=False
    )

    if result.returncode != 0:
        print(f"    ffprobe failed — using stored offset ({CONFIG['default_audio_offset_ms']}ms)")
        return CONFIG["default_audio_offset_ms"]

    try:
        streams = json.loads(result.stdout).get("streams", [])
        video_start = next(
            (float(s.get("start_time", 0)) for s in streams if s.get("codec_type") == "video"), None
        )
        audio_start = next(
            (float(s.get("start_time", 0)) for s in streams if s.get("codec_type") == "audio"), None
        )

        if video_start is not None and audio_start is not None:
            offset_ms = round((audio_start - video_start) * 1000, 1)
            print(f"    Detected stream offset: {offset_ms:+.1f}ms (audio relative to video)")
            return offset_ms

    except (json.JSONDecodeError, StopIteration, ValueError):
        pass

    print(f"    Could not parse stream data — using stored offset ({CONFIG['default_audio_offset_ms']}ms)")
    return CONFIG["default_audio_offset_ms"]


def trim_video(input_path: Path, start_ts: str, end_ts: str, output_path: Path):
    """
    Trim the raw recording to the sermon window using stream copy
    (no re-encode, so this is very fast).
    """
    start_sec = timestamp_to_seconds(start_ts)
    end_sec   = timestamp_to_seconds(end_ts)
    duration  = end_sec - start_sec

    run_cmd([
        "ffmpeg", "-y",
        "-ss", str(start_sec),
        "-i", input_path,
        "-t", str(duration),
        "-c", "copy",
        "-avoid_negative_ts", "1",
        output_path,
    ], f"Trimming sermon segment ({start_ts} → {end_ts})")


def apply_audio_offset(input_path: Path, offset_ms: float, output_path: Path):
    """
    Correct audio/video sync by shifting the audio track.

    Positive offset_ms → audio arrives late → delay audio further
                         (unusual case — may indicate a different issue)
    Negative offset_ms → audio arrives early → advance audio
                         (most common case: audio track starts before video)

    iMovie pushes audio "backwards" = audio was arriving early = negative offset here.
    """
    if offset_ms == 0:
        print("  → No audio correction needed — copying as-is")
        shutil.copy2(input_path, output_path)
        return

    crf    = CONFIG["output_crf"]
    preset = CONFIG["encode_preset"]

    if offset_ms > 0:
        # Audio lags: delay the audio track to match
        delay_ms = int(offset_ms)
        run_cmd([
            "ffmpeg", "-y",
            "-i", input_path,
            "-af", f"adelay={delay_ms}|{delay_ms}",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ], f"Delaying audio by {delay_ms}ms")

    else:
        # Audio leads: advance by trimming the audio start / shifting video
        advance_sec = abs(offset_ms) / 1000.0
        run_cmd([
            "ffmpeg", "-y",
            "-i", input_path,
            "-itsoffset", str(advance_sec),
            "-i", input_path,
            "-map", "1:v:0",
            "-map", "0:a:0",
            "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ], f"Advancing audio by {abs(offset_ms):.1f}ms")


def build_title_card(title: str, date_str: str, output_path: Path, video_path: Path):
    """
    Render a 4-second title card:
    - Background: your graphic image
    - Overlaid text: sermon title + date, centered, positioned via CONFIG
    Matches the resolution and frame rate of the source video.
    """
    graphic = Path(CONFIG["title_graphic"])
    if not graphic.exists():
        print(f"\n  ERROR: Title graphic not found at {graphic}")
        print("  Update CONFIG['title_graphic'] with the correct path and re-run.")
        sys.exit(1)

    font       = CONFIG["font_path"]
    color      = CONFIG["text_color"]
    title_y    = CONFIG["title_y_pos"]
    date_y     = CONFIG["date_y_pos"]
    title_size = CONFIG["title_font_size"]
    date_size  = CONFIG["date_font_size"]
    crf        = CONFIG["output_crf"]
    preset     = CONFIG["encode_preset"]

    # Use Pillow to render text onto the background image (avoids needing
    # ffmpeg's drawtext filter, which requires --enable-libfreetype).
    img = Image.open(graphic).convert("RGB")
    draw = ImageDraw.Draw(img)
    w, h = img.size

    try:
        title_font = ImageFont.truetype(font, title_size)
        date_font  = ImageFont.truetype(font, date_size)
    except OSError:
        print(f"\n  ERROR: Font not found at {font}")
        print("  Update CONFIG['font_path'] with the correct path and re-run.")
        sys.exit(1)

    # Center text horizontally, place vertically using fractional y positions
    title_bbox = draw.textbbox((0, 0), title, font=title_font)
    title_tw = title_bbox[2] - title_bbox[0]
    draw.text(((w - title_tw) / 2, h * title_y), title, fill=color, font=title_font)

    date_bbox = draw.textbbox((0, 0), date_str, font=date_font)
    date_tw = date_bbox[2] - date_bbox[0]
    draw.text(((w - date_tw) / 2, h * date_y), date_str, fill=color, font=date_font)

    # Save composited image to temp file, then convert to video with ffmpeg
    temp_dir = Path(CONFIG["temp_dir"])
    title_img_path = temp_dir / "title_card_rendered.png"
    img.save(title_img_path)

    run_cmd([
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(title_img_path),
        "-t", "4",
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
        "-pix_fmt", "yuv420p",
        "-r", "30",
        "-an",                  # No audio on title card
        output_path,
    ], "Rendering title card")


def concatenate_videos(title_card: Path, sermon: Path, output_path: Path):
    """
    Concatenate title card + sermon into the final output.
    Uses a silent audio track on the title card so the concat is clean.
    """
    temp_dir = Path(CONFIG["temp_dir"])
    crf      = CONFIG["output_crf"]
    preset   = CONFIG["encode_preset"]

    # Add silent audio to title card so both inputs have matching streams
    tc_with_audio = temp_dir / "title_card_audio.mp4"
    run_cmd([
        "ffmpeg", "-y",
        "-i", title_card,
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-t", "4",
        "-shortest",
        tc_with_audio,
    ], "Adding silent audio to title card")

    # Write concat list
    concat_list = temp_dir / "concat_list.txt"
    with open(concat_list, "w") as f:
        f.write(f"file '{tc_with_audio.resolve()}'\n")
        f.write(f"file '{sermon.resolve()}'\n")

    run_cmd([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", concat_list,
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",   # Optimizes for web/streaming playback
        output_path,
    ], "Assembling final video (title card + sermon)")

    return tc_with_audio  # Return so it can be cleaned up


def copy_to_network(file_path: Path) -> bool:
    """Copy the finished file to the network share if it's reachable."""
    network_dir = Path(CONFIG["network_output_dir"])

    if not network_dir.exists():
        print(f"\n  ⚠  Network share not reachable at {network_dir}")
        print(f"     To mount: Finder > Go > Connect to Server > smb://hc_share/public")
        print(f"     Skipping network copy — file is saved locally.")
        return False

    dest = network_dir / file_path.name
    print(f"  → Copying to {dest}")
    shutil.copy2(file_path, dest)
    return True


def print_header(args, date_str):
    print(f"\n{'═' * 58}")
    print(f"  Sermon Processor")
    print(f"  Input : {Path(args.input).name}")
    print(f"  Window: {args.start}  →  {args.end}")
    print(f"  Title : {args.title}")
    print(f"  Date  : {date_str}")
    print(f"{'═' * 58}")


def main():
    parser = argparse.ArgumentParser(
        description="Automated sermon video processor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    parser.add_argument("input",           help="Path to raw recording file")
    parser.add_argument("--start",         required=True, help="Sermon start (HH:MM:SS)")
    parser.add_argument("--end",           required=True, help="Sermon end   (HH:MM:SS)")
    parser.add_argument("--title",         required=True, help="Sermon title (use quotes)")
    parser.add_argument("--offset",        type=float, default=None,
                        help="Audio offset in ms — overrides auto-detection")
    parser.add_argument("--no-auto-offset", action="store_true",
                        help="Skip auto-detection, use stored/provided offset only")
    parser.add_argument("--skip-network",  action="store_true",
                        help="Skip copying to network drive")
    parser.add_argument("--keep-temp",     action="store_true",
                        help="Keep temp files after run (useful for debugging)")
    args = parser.parse_args()

    load_saved_config()
    check_dependencies()

    # ── Setup paths ──────────────────────────────────────────────────────────
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"\nERROR: Input file not found: {input_path}")
        sys.exit(1)

    temp_dir = Path(CONFIG["temp_dir"])
    temp_dir.mkdir(parents=True, exist_ok=True)

    local_out_dir = Path(CONFIG["local_output_dir"])
    local_out_dir.mkdir(parents=True, exist_ok=True)

    today          = datetime.now()
    date_str       = today.strftime("%B %-d, %Y")     # e.g. "March 28, 2026"
    safe_title     = args.title.replace(" ", "_").replace("'", "").replace('"', "")
    output_filename = f"{today.strftime('%Y-%m-%d')}_{safe_title}.mp4"
    final_output   = local_out_dir / output_filename

    print_header(args, date_str)

    # ── Step 1: Audio sync detection ─────────────────────────────────────────
    print(f"\n[1/5] Detecting audio sync offset...")
    if args.offset is not None:
        offset_ms = args.offset
        print(f"    Using provided offset: {offset_ms:+.1f}ms")
    elif args.no_auto_offset:
        offset_ms = CONFIG["default_audio_offset_ms"]
        print(f"    Using stored offset: {offset_ms:+.1f}ms")
    else:
        offset_ms = detect_audio_offset(input_path)
        if offset_ms != CONFIG["default_audio_offset_ms"]:
            CONFIG["default_audio_offset_ms"] = offset_ms
            save_config()

    # ── Step 2: Trim ─────────────────────────────────────────────────────────
    print(f"\n[2/5] Trimming to sermon window...")
    trimmed = temp_dir / "01_trimmed.mp4"
    trim_video(input_path, args.start, args.end, trimmed)

    # ── Step 3: Audio sync correction ────────────────────────────────────────
    print(f"\n[3/5] Applying audio sync correction ({offset_ms:+.1f}ms)...")
    synced = temp_dir / "02_synced.mp4"
    apply_audio_offset(trimmed, offset_ms, synced)

    # ── Step 4: Title card ───────────────────────────────────────────────────
    print(f"\n[4/5] Rendering title card...")
    title_card = temp_dir / "03_title_card.mp4"
    build_title_card(args.title, date_str, title_card, input_path)

    # ── Step 5: Concatenate ──────────────────────────────────────────────────
    print(f"\n[5/5] Assembling final output...")
    extra_temp = concatenate_videos(title_card, synced, final_output)

    # ── Network copy ─────────────────────────────────────────────────────────
    network_ok = False
    if not args.skip_network:
        print(f"\n[+] Copying to network drive...")
        network_ok = copy_to_network(final_output)

    # ── Cleanup ──────────────────────────────────────────────────────────────
    if not args.keep_temp:
        for f in [trimmed, synced, title_card, extra_temp]:
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass

    # ── Summary ──────────────────────────────────────────────────────────────
    size_mb = final_output.stat().st_size / (1024 * 1024)
    duration_min = (timestamp_to_seconds(args.end) - timestamp_to_seconds(args.start)) / 60

    print(f"\n{'═' * 58}")
    print(f"  ✓  Complete!")
    print(f"     File    : {output_filename}")
    print(f"     Size    : {size_mb:.1f} MB  ({duration_min:.1f} min sermon + 4s title)")
    print(f"     Local   : {final_output}")
    if not args.skip_network:
        status = "✓  Copied" if network_ok else "⚠  Not copied (share unavailable)"
        print(f"     Network : {status}")
    print(f"{'═' * 58}\n")


if __name__ == "__main__":
    main()
