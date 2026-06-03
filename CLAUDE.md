# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-script tool that automates the weekly sermon video workflow on macOS:
raw recording → trim to sermon window → fix audio sync → prepend a title card → final MP4 → copy to a network share. The real program is `process_sermon.py`; `main.py` is an unused `uv`-generated package stub. The script is a self-contained PEP 723 uv script (shebang `uv run --script`, with its Pillow dependency declared inline) and is installed as the `process-sermon` command by `install.sh`.

## Commands

```bash
# Install everything on a fresh Mac (Homebrew, FFmpeg, uv; puts `process-sermon` on PATH).
# Idempotent — re-run to update the installed command after editing the script.
bash install.sh

# Run the installed command (uv auto-provisions Pillow on first run)
process-sermon <recording.mov> --start HH:MM:SS --end HH:MM:SS --title "Title"

# Run from the repo without installing (dev)
uv run process_sermon.py <recording.mov> --start HH:MM:SS --end HH:MM:SS --title "Title"

# Iterate on title-card positioning without touching the network share
process-sermon <recording.mov> --start ... --end ... --title "..." --skip-network

# Debug a failed run — keep intermediate files in /tmp/sermon_processor
process-sermon ... --keep-temp
```

There are no tests, no linter, and no build step. External dependency at runtime is the `ffmpeg`/`ffprobe` CLI (not a Python package) plus Pillow.

## Architecture

`process_sermon.py` is a linear 5-stage pipeline orchestrated by `main()`. Each stage shells out to `ffmpeg` via `run_cmd()` and writes a numbered intermediate file into `CONFIG["temp_dir"]` (`/tmp/sermon_processor`), which is cleaned up at the end unless `--keep-temp`:

1. `detect_audio_offset()` — reads audio vs. video `start_time` from `ffprobe` JSON to compute a sync offset in ms.
2. `trim_video()` — stream-copy (`-c copy`) trim to the sermon window; no re-encode, so it's fast.
3. `apply_audio_offset()` — corrects sync. Positive offset delays audio (`adelay`); negative advances it via a two-input `-itsoffset` remap (re-encodes video). Zero offset just copies.
4. `build_title_card()` — **Pillow** composites the title/date text onto the background graphic, saves a PNG, then `ffmpeg` loops it into a silent 4-second clip. Pillow is used deliberately instead of ffmpeg's `drawtext` to avoid requiring an ffmpeg built with `--enable-libfreetype`.
5. `concatenate_videos()` — adds a silent audio track to the title card so stream layouts match, then concat-demuxes title card + sermon into the final MP4 (`+faststart` for streaming).

Then `copy_to_network()` copies the result to the mounted SMB share if present; a missing share warns and skips rather than failing.

## Configuration model (important gotcha)

There are **two layers** of config and the persisted layer wins:

- The `CONFIG` dict near the top of `process_sermon.py` holds in-file defaults (paths, fonts, text positions, CRF, etc.).
- `load_saved_config()` runs first in `main()` and merges `~/.sermon_processor.json` *over* `CONFIG`. So editing a value in the source file has no effect if that key is also present in the saved JSON.
- `save_config()` writes back only a whitelist of keys (offset, paths, font, text positions, sizes, color, CRF, preset). It's called automatically whenever auto-detection finds a new audio offset.

Consequence: to reliably change behavior, edit `~/.sermon_processor.json` (or delete it to fall back to the in-file `CONFIG`). The audio offset learned on one run is reused on subsequent runs.

## Conventions

- Pure standard-library Python plus Pillow; FFmpeg is invoked as a subprocess, never as a library.
- Errors are surfaced with a printed message and `sys.exit(1)` rather than exceptions/stack traces — keep that user-facing style for a non-developer operator.
- Output filename format is `YYYY-MM-DD_Title_With_Underscores.mp4`, dated to the run day (not the recording date).
