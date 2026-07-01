# Sermon Processing App — Design

**Date:** 2026-06-30
**Status:** Approved design, ready for implementation planning

## Purpose

Turn the current headless CLI (`process_sermon.py`) into a **self-contained, one-stop
application** that lets a non-developer operator process a raw sermon recording into a
finished MP4 without hopping between tools (no more iMovie for sync, no memorizing
timestamps for the command line).

In one session the operator:

1. Picks a raw recording.
2. Scrubs to find and mark the sermon's **start** and **stop**.
3. Dials in the **audio/video sync** by lip-matching, live.
4. Enters the **title** (and confirms the date).
5. **Processes**, **reviews** the finished file, and only then **finalizes** —
   saving locally and optionally copying to the network share.

## Background & constraints

- **Platform:** macOS, single non-developer operator, local use only. Nothing leaves the machine.
- **Existing pipeline is correct and stays:** accurate trim (re-encode, keyframe-independent) →
  apply audio offset → Pillow title card → concat → local save → optional network copy.
  This logic is hard-won and only gets *lifted out of the CLI*, not rewritten.
- **A/V sync reality:** audio and video come from two sources in the feed. The delay is a
  **single constant offset per recording**, but it **varies from recording to recording**.
  OBS gets it close; the residual the operator corrects by hand is **small (under ~150ms)**.
  Today the operator corrects it by detaching audio in iMovie and sliding the whole track
  until playback falls into sync — i.e., exactly a uniform constant offset, which is what
  `apply_audio_offset` already applies. The app replaces the manual iMovie step with a live
  slider that captures that offset as one number.

## Architecture

A small local **Flask** web server that serves a single-page browser UI and does all file
access and ffmpeg work in Python. The browser is only the control surface.

Three units, each with one clear job:

### `pipeline.py` — the ffmpeg core (reusable functions)
The current stages, lifted out of `argparse` into plain functions with explicit parameters
and progress callbacks. Barely changes in behavior.

- `trim_video(input, start_sec, end_sec, out)` — accurate seek + re-encode.
- `apply_audio_offset(input, offset_ms, out)` — positive delays audio (`adelay`),
  negative advances it (`-itsoffset` two-input remap), zero copies.
- `build_title_card(title, date_str, out, video_path)` — Pillow composites text on the
  background graphic, ffmpeg loops it into a silent 4s clip.
- `concatenate_videos(title_card, sermon, out)` — silent audio on title card, concat-demux.
- `copy_to_network(file_path) -> bool` — copies to the mounted share, skips gracefully if absent.
- A `process(params, progress_cb) -> Path` orchestrator that runs the stages into a
  **temporary preview file** and reports stage progress.

### `server.py` — the Flask app
Holds the current in-memory **session**: `{ input_path, start_sec, end_sec, offset_ms,
title, date_str, network_enabled }`. Serves the source video with HTTP range support for
scrubbing. Endpoints (names indicative):

- `POST /pick-file` — opens the **native macOS file dialog** via `osascript` (`choose file`),
  returns the chosen POSIX path. Backend keeps the real path; browser never needs it.
- `GET  /video` — streams the current source file with range/seek support
  (Flask `send_file(..., conditional=True)`).
- `POST /sync-clip` — extracts ~12s of audio (and/or video) around a given timestamp via
  ffmpeg for the sync tool; returns the clip URL(s).
- `POST /process` — runs `pipeline.process(session)` to a **preview temp file**; streams or
  polls stage progress; returns the preview URL.
- `GET  /preview` — streams the finished preview file for in-app review.
- `POST /finalize` — on operator approval, saves the preview to the local **Sermons**
  folder and, if `network_enabled`, copies to the share.
- `GET  /health` — verifies ffmpeg/assets on launch; drives a clear error page if missing.

### `web/` — the UI (no build step)
One `index.html` + vanilla `app.js` + `style.css`. Single scrolling page walking through the
steps. No npm, no framework — stays self-contained and maintainable.

## UI flow (single scrolling page)

1. **Pick recording** — button opens the native macOS file dialog; selected filename shows.
2. **Start / stop** — the video in a scrubber. Seek to the sermon start → **"Set start"**;
   seek to the end → **"Set end."** Frame-step arrows (◀ ▶) for nudging; both timestamps
   display and are hand-editable if already known. Sermon boundaries are soft, so ~quarter-
   second seek precision is sufficient (no frame-exact requirement here).
3. **Sync** — park the playhead on a clear talking moment, click **"Load sync clip"**
   (~12s around that point). The clip loops with a **tight audio slider (±250ms, ~5–10ms
   steps)** and a live `+/–NN ms` readout; slide until lips match. **"Reset to 0"** available.
   The captured number becomes `offset_ms`.
4. **Details** — **Title** field; **Date** pre-filled to today, editable.
5. **Process** — enabled once file + start + end + title are set.
6. **Review** — the finished preview plays in-app to confirm sync, title card, boundaries.
7. **Finalize** — a **"Copy to network"** toggle; on approval, save to local Sermons and
   (if toggled) copy to the share. Reject → adjust and re-process; nothing lands in Sermons
   until approved.

### Sync tool — mechanism and risk
**Primary (live):** the muted video window loops while the extracted ~12s audio, decoded to
a Web Audio `AudioBuffer`, loops in lockstep with an adjustable start offset. Small offsets
(<150ms) mean approximate lock is perceptually fine. This lockstep-loop is the trickiest
piece and will be built first as a spike.

**Fallback (if live is too jittery):** a quick **server-side re-render of the 12s clip** at
the chosen offset — same UI, a ~1–2s loop per nudge instead of instant. Decision made after
the spike, not deferred silently.

## Data flow

Native file dialog → backend stores real path → browser scrubs source via ranged `/video`
→ start/stop/offset/title/date collected into the session → `/process` renders a preview temp
file → browser reviews via `/preview` → `/finalize` writes to local Sermons (+ optional network).

Output filename format is unchanged: `YYYY-MM-DD_Title_With_Underscores.mp4` (date from the
editable Date field, defaulting to the run day).

## Configuration

- Persisted settings stay in `~/.sermon_processor.json` (paths, title-card font/positions/
  sizes/color, CRF, preset), merged over the in-file `CONFIG` defaults as today.
- **Change:** the audio offset is **no longer persisted as a default** — it is per-recording
  and always dialed in fresh. The auto-save-offset behavior is removed.

## Error handling

Keep the non-developer-friendly style, surfaced in the UI rather than as stack traces:

- **ffmpeg failure** — caught in Python, returned as a plain message with the last few lines
  of ffmpeg output.
- **ffmpeg missing** — detected at launch via `/health`; clear message with the `brew` fix.
- **Missing title graphic / font** — flagged at Process time with the exact fix.
- **Network share down** — reported as "not copied"; the file is still saved locally.

## Packaging & launch

- Convert the single-file uv **script** to the small uv **project** already scaffolded by
  `pyproject.toml`. `process_sermon.py` splits into `pipeline.py` + `server.py` + `web/`.
- **Launch:** a double-clickable **`.command`** launcher (installed to Desktop/Dock) starts
  the server and opens the browser automatically — no Terminal needed.
- **`install.sh`** updated to install the launcher plus dependencies (Homebrew, ffmpeg, uv,
  Flask via the project's deps).
- **Minimal CLI retained:** a thin command-line entry point calls the same `pipeline.py` for
  known-values re-runs. The app is the primary way in.

## Testing

Proportionate to a solo tool (there are no tests today):

- **`pipeline.py` (pytest, the correctness-critical part):** use tiny ffmpeg-generated test
  clips with a **known A/V offset** (`testsrc` + a sine tone, offset injected) to verify:
  trim duration is correct, offset correction lands near zero, the title card matches the
  source resolution, and concat yields one clean file with aligned streams.
- **Server:** a couple of smoke tests via Flask's test client (file-pick mocked; `/process`
  invokes the pipeline).
- **Browser UI:** manually tested — automating video-scrubbing UI is not worth it here.

## Out of scope (YAGNI)

Thumbnails, chapter markers, transcription/captions, uploading to YouTube or a website,
multi-user access, and drift correction (offset is a single constant per recording).

## Open implementation risk to resolve first

The live sync slider (video-loop ↔ Web Audio-loop lockstep). Spike it early; fall back to
server-side clip re-render if needed.
