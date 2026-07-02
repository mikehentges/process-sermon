# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local web app that automates the weekly sermon video workflow on macOS:
pick a recording, mark start/stop, dial in audio sync by lip-matching, then
process → review → finalize (local save + optional network copy). A Flask
server (`sermon_processor/server.py`) serves a vanilla-JS UI and drives the
ffmpeg pipeline (`sermon_processor/pipeline.py`). A minimal CLI
(`sermon_processor/cli.py`) remains for headless re-runs.

## Commands

```bash
# Install on a fresh Mac (Homebrew, ffmpeg, uv; Desktop launcher + CLI shim)
bash install.sh

# Launch the app (double-click "Sermon Processor" on the Desktop), or:
uv run python -m sermon_processor.server

# Headless CLI re-run
uv run python -m sermon_processor.cli <recording> --start HH:MM:SS --end HH:MM:SS --title "Title"

# Tests
uv run pytest -v
```

There are 32 tests in `tests/` (`test_config.py`, `test_pipeline.py`,
`test_server.py`) — no linter, no build step. Runtime dependencies are the
`ffmpeg`/`ffprobe` CLI (not a Python package), Pillow, and Flask, all declared
in `pyproject.toml` (`uv sync` / `uv run` provisions them).

## Architecture

The app lives entirely in the `sermon_processor/` package:

- **`config.py`** — the `CONFIG` dict of in-file defaults (paths, fonts, text
  positions, CRF, etc.), plus `load_saved_config()`/`save_config()`.
- **`pipeline.py`** — pure ffmpeg/Pillow pipeline stages plus the `SermonJob`
  dataclass and orchestration. No CLI or web concerns here.
- **`server.py`** — Flask app: HTTP endpoints, in-memory session state,
  background-thread job execution.
- **`cli.py`** — thin argparse wrapper over `pipeline.process`/`finalize` for
  headless re-runs.
- **`web/`** — the static single-page UI: `index.html`, `style.css`, and
  `js/{api,format,sync,main}.js` (vanilla JS, no build step, no npm
  dependencies). `api.js` wraps `fetch` calls to the Flask endpoints,
  `format.js` holds small formatting helpers, `sync.js` drives the lip-sync
  step, `main.js` wires up the rest of the page (file picking, scrub/trim
  controls, process/finalize flow). `sync.js`'s loop-wrap audio re-trigger
  relies on the browser firing `seeking` when a looping `<video>` wraps —
  browser-dependent behavior, validated on the operator's default browser;
  re-validate if the default browser changes.

### Pipeline stages (`pipeline.py`)

Each stage shells out to `ffmpeg`/`ffprobe` via `run_cmd()`/`_probe()` and
writes numbered intermediates into `CONFIG["temp_dir"]` (`/tmp/sermon_processor`):

1. `trim_video()` — accurate trim: `-ss` after `-i` plus re-encode, so audio
   and video cut at the same instant (stream-copy trimming would only start on
   a keyframe, leaving a variable A/V offset).
2. `apply_audio_offset()` — corrects sync for a given `offset_ms`. Positive
   delays audio (`adelay`); negative advances it via a two-input `-itsoffset`
   remap (re-encodes video); zero just copies the file.
3. `build_title_card()` — Pillow composites the title/date text onto the
   background graphic (`CONFIG["title_graphic"]`), normalized to the source
   video's resolution, saves a PNG, then ffmpeg loops it into a silent
   4-second clip. Pillow is used deliberately instead of ffmpeg's `drawtext`
   to avoid requiring an ffmpeg built with `--enable-libfreetype`.
4. `concatenate_videos()` — adds a silent audio track to the title card so
   stream layouts match, then concat-demuxes title card + sermon into the
   final MP4 (`+faststart` for streaming).

`extract_clip()` is a separate, disposable helper used only by the live
lip-sync UI step (fast seek, `ultrafast` preset) — not part of the main
pipeline above.

`process(job, progress_cb)` runs stages 1–4 into a `preview.mp4` in
`temp_dir` and returns its path. `finalize(preview_path, job, copy_network,
progress_cb)` copies the approved preview into `CONFIG["local_output_dir"]`
under `output_filename(job)`, then optionally calls `copy_to_network()`
(missing/unmounted share warns and skips rather than failing).

All pipeline functions accept an optional `progress_cb(message)` callback
instead of printing directly, so both the CLI (prints to stdout) and the
server (updates `JOB_STATE`) can drive the same code.

### Errors

`PipelineError` is the single exception type raised on any ffmpeg/asset
failure, carrying a plain human-readable message. **`pipeline.py` never calls
`sys.exit`** — that's a CLI/web-app concern. `cli.py` catches `PipelineError`
at the top level, prints `ERROR: {e}`, and exits 1. `server.py` catches it per
request and returns `jsonify(error=str(e)), 400`, or (for the background job
thread) stores the message in `JOB_STATE["error"]` for the UI to poll.

### `SermonJob`

A dataclass (`input_path`, `start_sec`, `end_sec`, `offset_ms`, `title`,
`date_iso`) that fully describes one processing run. Both `cli.py` and
`server.py` build one from their respective inputs (argparse vs. session
state) and pass it into the same `pipeline.process`/`finalize` functions.

### Flask server (`server.py`)

Single-user, single in-process session — no auth, no multi-job queuing.
Module-level state:

- `SESSION` — the in-progress job's picked file, trim points, offset, title,
  date, and (once processed) preview path.
- `JOB_STATE` — `{running, stage, error, done}`, polled by the UI while a job
  runs.

The `/api/process` endpoint starts `pipeline.process` on a background
`threading.Thread` (daemon) and returns immediately; the browser polls
`/api/progress` for `JOB_STATE` until `done`/`error`. `/api/pick-file` shells
out to `osascript` to show the native macOS "choose file" dialog (this app is
macOS-only). `/api/video`, `/api/preview`, and `/api/sync-clip-media` stream
files back with `send_file(..., conditional=True)` for Range/seek support.
`main()` opens the default browser to `http://127.0.0.1:8770` after a short
delay and runs the Flask dev server.

## Configuration model (important gotcha)

There are **two layers** of config and the persisted layer wins:

- `sermon_processor/config.py`'s `CONFIG` dict holds in-file defaults (title
  graphic path, network/local output dirs, font, text positions/sizes, CRF,
  encode preset).
- `load_saved_config()` (called by both `cli.main()` and `server.main()`
  before anything else) merges `~/.sermon_processor.json` *over* `CONFIG`. So
  editing a value in `config.py` has no effect if that key is also present in
  the saved JSON.
- `save_config()` writes back only the `SAVEABLE_KEYS` whitelist (graphic/font
  paths, output dirs, text positions/sizes/color, CRF, preset) — but nothing
  currently calls it automatically; use it (or hand-edit the JSON file) to
  persist a config change across runs.
- **The audio offset (`offset_ms`) is intentionally per-recording and never
  persisted** — it's dialed in fresh each run via the UI's lip-sync step (or
  the CLI's `--offset` flag), not saved to `~/.sermon_processor.json`.

Consequence: to reliably change a persisted setting, edit
`~/.sermon_processor.json` (or delete it to fall back to `config.py`'s
in-file defaults).

## Conventions

- Pure standard-library Python plus Pillow and Flask; FFmpeg is invoked as a
  subprocess, never as a library.
- `pipeline.py` raises `PipelineError` with a plain message and never exits
  the process; only `cli.py` (and, per-request, `server.py`) decide how to
  surface an error to the user.
- Output filename format is `YYYY-MM-DD_Title_With_Underscores.mp4`, where the
  date comes from the job's editable Date field (`date_iso`), not necessarily
  the run day.
- macOS-only: relies on `osascript` for the native file picker.
- The web UI is vanilla JS with no build step and no npm dependencies —
  `web/js/*.js` files are served as static files by Flask directly.
- Network copy is optional and gated behind a UI/CLI flag; a missing or
  unmounted share is a routine, non-fatal condition (warn and skip).
- Tests run via `uv run pytest` (`tests/test_config.py`,
  `tests/test_pipeline.py`, `tests/test_server.py`); `tests/conftest.py`
  provides shared fixtures (e.g. a `temp_config` fixture that snapshots and
  restores `CONFIG`).
