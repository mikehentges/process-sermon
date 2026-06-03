# Install `process-sermon` + repeatable cross-Mac install — Design

**Date:** 2026-06-03
**Status:** Approved (design), pending implementation plan

## Goal

Two outcomes:

1. Install the sermon processor as a `process-sermon` command on PATH so it's available for general use.
2. Make the install a single, repeatable process that works on a second Mac — specifically an **Intel MacBook Pro** used for recording — that does **not** have the Dropbox folder synced (it's under a different Apple account).

## Constraints & context

- The real program is `process_sermon.py` (single file). `main.py` is an unused uv-generated stub.
- Runtime dependencies: **Pillow** (Python package) + the **ffmpeg/ffprobe** CLIs.
- The repo is uv-managed (`uv.lock`, `pyproject.toml`, `requires-python >= 3.11`).
- The repo currently lives in a Dropbox-synced folder, but **the second machine has no access to that folder**, so the install must work from a plain copy/clone of the repo. Symlinking back to the repo/Dropbox is explicitly out of scope.
- Target machines: macOS on both Apple Silicon (current dev machine) and Intel (recording laptop). Homebrew installs to `/opt/homebrew` on Apple Silicon and `/usr/local` on Intel — the installer must not hardcode either.
- Persistent runtime settings live in `~/.sermon_processor.json` (overrides the in-file `CONFIG`); the title graphic lives at `~/SermonAssets/title_card_background.jpg`. These are unaffected by this work.

## Decisions

- **Command name:** `process-sermon`.
- **Distribution model:** standalone **copy** of the script into `~/.local/bin` (not a symlink). After install the command is independent of the repo location / Dropbox.
- **Dependency strategy:** make `process_sermon.py` a **self-contained PEP 723 uv script**. The single copied file declares its own dependencies; uv auto-provisions Python + Pillow into a cached environment on first run. Chosen over `uv tool install` (more moving parts for one file) and global `pip install pillow` (fragile across machines).
- **Installer:** a single idempotent `install.sh` that **replaces** the existing `setup.sh`.

## Changes

### 1. `process_sermon.py` — self-contained uv script

- Shebang: `#!/usr/bin/env python3` → `#!/usr/bin/env -S uv run --script`
- Add a PEP 723 metadata block immediately after the shebang:
  ```python
  # /// script
  # requires-python = ">=3.11"
  # dependencies = ["pillow>=12.1.1"]
  # ///
  ```
- **No logic/behavior changes.** The metadata block is comments to a plain Python interpreter, so `uv run process_sermon.py` (in-repo dev) keeps working; the installed `process-sermon` and `./process_sermon.py` resolve dependencies via the uv shebang.

### 2. `install.sh` — single idempotent, arch-aware installer (replaces `setup.sh`)

Each step checks before acting, so the script is safe to re-run (re-running is also how you update the installed command after editing the repo).

1. **Homebrew** — if `brew` is not found, run the official installer (auto-detects arch). Then `eval "$(<detected-brew-path> shellenv)"` so `brew` is usable within the same session. This fixes a latent bug in the current `setup.sh`, which installs brew but never adds it to PATH for the running shell.
2. **ffmpeg** — `brew install ffmpeg` if `ffmpeg`/`ffprobe` are missing.
3. **uv** — `brew install uv` if missing. (The old separate `python3` install step is dropped; uv provisions Python.)
4. **Install command** — create `~/.local/bin` if needed; copy `process_sermon.py` → `~/.local/bin/process-sermon`; `chmod +x`.
5. **PATH** — ensure `~/.local/bin` is on PATH. If absent from `~/.zprofile`, append an export line; also export it for the current session.
6. **Folders** — `mkdir -p ~/Desktop/Sermons ~/SermonAssets`.
7. **Summary** — print next steps: copy the title graphic to `~/SermonAssets/title_card_background.jpg`, run a test, and open a new terminal (or `source ~/.zprofile`) if PATH was just modified.

Design notes:
- Uses Homebrew for both ffmpeg and uv (one package manager). The only arch-specific behavior is the Homebrew installer, which self-detects.
- `set -e` for fail-fast; external steps surface a clear message on failure.

### 3. Documentation

- **README.md**: replace `bash setup.sh` with `bash install.sh`; change the weekly workflow to use `process-sermon ...`; add an in-repo dev note (`uv run process_sermon.py ...`); note the new-terminal/PATH caveat; add the cross-machine flow (clone/copy repo → `bash install.sh` → copy title graphic).
- **CLAUDE.md**: update the Commands section to `bash install.sh`, `process-sermon ...`, and `uv run process_sermon.py ...` for dev; note the script is now a PEP 723 self-contained uv script.

## Error handling

- `install.sh` runs under `set -e`. Each external dependency step prints a clear message before/on failure.
- After modifying PATH, the installer explicitly tells the user to open a new terminal or `source ~/.zprofile`, since the change won't apply to an already-open shell.
- Re-running `install.sh` overwrites the existing `~/.local/bin/process-sermon` copy by design.

## Verification

- On the current Apple Silicon Mac: run `bash install.sh`; confirm `which process-sermon` resolves to `~/.local/bin/process-sermon` and `process-sermon --help` works (uv provisions Pillow on first run).
- Intel cannot be exercised in this environment, but the installer avoids hardcoding `/opt/homebrew` and relies on `brew shellenv` auto-detection, so it is expected to work on both architectures.

## Out of scope

- Symlink-based install / live coupling to the repo.
- Packaging via `uv tool install` / `[project.scripts]` entry points.
- Any change to the processing pipeline behavior, CONFIG model, or `~/.sermon_processor.json` format.
- Removing the unused `main.py` stub.
