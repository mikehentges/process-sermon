# Install `process-sermon` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Install the sermon processor as a `process-sermon` command on PATH via a single, idempotent, cross-Mac (Intel + Apple Silicon) `install.sh`.

**Architecture:** Make `process_sermon.py` a self-contained PEP 723 uv script (it declares its own Pillow dependency; uv provisions Python + Pillow on first run). A new `install.sh` ensures Homebrew → ffmpeg → uv, copies the script to `~/.local/bin/process-sermon` (a standalone copy, not a symlink), ensures `~/.local/bin` is on PATH, and creates the output/asset folders. `install.sh` replaces the existing `setup.sh`.

**Tech Stack:** Bash, uv (PEP 723 inline script metadata), Homebrew, ffmpeg, Pillow.

---

## Notes for the implementer

- **No automated test framework applies** to these shell/script/doc changes. Each "verify" step runs a real command and states the expected output. Treat a mismatch as a failure to fix before moving on.
- **Git state:** this repo currently has **zero commits** and is on `main`; all existing files are untracked. Committing is **gated on the user's go-ahead** (confirm branch-vs-main before running any `git commit` step). The commit steps below are written so each task is a self-contained, logical commit once that go-ahead is given.
- The macOS default shell is zsh; PATH is persisted to `~/.zprofile` (loaded by login shells, which Terminal.app uses).

## File structure

- **Modify:** `process_sermon.py` — shebang + PEP 723 metadata block (lines 1–2 / top of file). No logic changes.
- **Create:** `install.sh` — the single idempotent installer.
- **Delete:** `setup.sh` — superseded by `install.sh` (untracked, so remove with `rm`, not `git rm`).
- **Modify:** `README.md` — installer command, usage examples, dev note, PATH caveat, cross-machine flow.
- **Modify:** `CLAUDE.md` — Commands section + note the script is now a PEP 723 self-contained uv script.

---

### Task 1: Make `process_sermon.py` a self-contained uv script

**Files:**
- Modify: `process_sermon.py:1` (shebang) and insert PEP 723 block immediately after

- [ ] **Step 1: Change the shebang and add the PEP 723 metadata block**

The file currently starts with:

```python
#!/usr/bin/env python3
"""
process_sermon.py — Automated sermon video processor
```

Replace those first lines so the file starts with:

```python
#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=12.1.1"]
# ///
"""
process_sermon.py — Automated sermon video processor
```

(Only the shebang line changes and the four `# ///` metadata lines are inserted before the module docstring. Do not change any other code.)

- [ ] **Step 2: Verify the script runs via uv and provisions Pillow**

Run: `uv run --script process_sermon.py --help`
Expected: prints the argparse usage text (starting with `usage: process_sermon.py`) and exits 0. On first run uv may print lines about resolving/installing `pillow` — that confirms dependency provisioning works.

- [ ] **Step 3: Verify in-repo dev invocation still works**

Run: `uv run process_sermon.py --help`
Expected: same usage text, exit 0.

- [ ] **Step 4: Commit** (only after user go-ahead — see Git state note)

```bash
git add process_sermon.py
git commit -m "feat: make process_sermon.py a self-contained uv script (PEP 723)"
```

---

### Task 2: Create `install.sh` and remove `setup.sh`

**Files:**
- Create: `install.sh`
- Delete: `setup.sh`

- [ ] **Step 1: Write `install.sh` with exactly this content**

```bash
#!/bin/bash
# install.sh — One-time, repeatable install for the sermon processor.
# Installs system dependencies and puts the `process-sermon` command on PATH.
# Safe to re-run (idempotent); re-running also updates the installed command.
# Works on both Apple Silicon (/opt/homebrew) and Intel (/usr/local) Macs.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMMAND_NAME="process-sermon"
BIN_DIR="$HOME/.local/bin"
PROFILE="$HOME/.zprofile"

echo ""
echo "═══════════════════════════════════════"
echo "  Sermon Processor — Install"
echo "═══════════════════════════════════════"

# ── 1. Homebrew ───────────────────────────────────────────────────────────────
if ! command -v brew &>/dev/null; then
    echo ""
    echo "▶ Installing Homebrew..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    # Add brew to PATH for this session (install location differs by architecture)
    if [ -x /opt/homebrew/bin/brew ]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
    elif [ -x /usr/local/bin/brew ]; then
        eval "$(/usr/local/bin/brew shellenv)"
    fi
else
    echo "▶ Homebrew already installed — skipping"
fi

# ── 2. FFmpeg ─────────────────────────────────────────────────────────────────
if ! command -v ffmpeg &>/dev/null; then
    echo ""
    echo "▶ Installing FFmpeg..."
    brew install ffmpeg
else
    echo "▶ FFmpeg already installed — skipping"
fi

# ── 3. uv ─────────────────────────────────────────────────────────────────────
if ! command -v uv &>/dev/null; then
    echo ""
    echo "▶ Installing uv..."
    brew install uv
else
    echo "▶ uv already installed — skipping"
fi

# ── 4. Install the process-sermon command ─────────────────────────────────────
echo ""
echo "▶ Installing the '$COMMAND_NAME' command to $BIN_DIR..."
mkdir -p "$BIN_DIR"
cp "$SCRIPT_DIR/process_sermon.py" "$BIN_DIR/$COMMAND_NAME"
chmod +x "$BIN_DIR/$COMMAND_NAME"

# ── 5. Ensure ~/.local/bin is on PATH ─────────────────────────────────────────
PATH_UPDATED=0
if ! echo ":$PATH:" | grep -q ":$BIN_DIR:"; then
    PATH_UPDATED=1
    if [ ! -f "$PROFILE" ] || ! grep -qF "$BIN_DIR" "$PROFILE"; then
        {
            echo ""
            echo "# Added by sermon processor install.sh"
            echo 'export PATH="$HOME/.local/bin:$PATH"'
        } >> "$PROFILE"
    fi
    export PATH="$HOME/.local/bin:$PATH"
fi

# ── 6. Output directories ─────────────────────────────────────────────────────
echo ""
echo "▶ Creating output directories..."
mkdir -p "$HOME/Desktop/Sermons"
mkdir -p "$HOME/SermonAssets"

# ── 7. Summary ────────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════"
echo "  Install complete!"
echo ""
echo "  Command : $COMMAND_NAME"
echo "  Location: $BIN_DIR/$COMMAND_NAME"
echo ""
if [ "$PATH_UPDATED" -eq 1 ]; then
    echo "  ⚠  PATH was updated. Open a NEW terminal, or run:"
    echo "       source $PROFILE"
    echo ""
fi
echo "  Next steps:"
echo "  1. Copy your title card graphic to:"
echo "       ~/SermonAssets/title_card_background.jpg"
echo ""
echo "  2. Run a test:"
echo "       $COMMAND_NAME recording.mov \\"
echo "           --start 00:18:34 --end 00:47:12 \\"
echo "           --title \"Test Sermon\" --skip-network"
echo ""
echo "  3. Check the output in ~/Desktop/Sermons/"
echo "═══════════════════════════════════════"
echo ""
```

- [ ] **Step 2: Remove the superseded `setup.sh`**

Run: `rm "setup.sh"`
Expected: no output, exit 0. (Use `rm`, not `git rm` — the file is untracked.)

- [ ] **Step 3: Run the installer on this machine**

Run: `bash install.sh`
Expected: prints the banner; "Homebrew already installed", "FFmpeg already installed", "uv already installed" (on this dev machine these are present); "Installing the 'process-sermon' command…"; then "Install complete!". Exit 0.

- [ ] **Step 4: Verify the command is installed and on PATH**

Run: `ls -l ~/.local/bin/process-sermon && command -v process-sermon`
Expected: the file exists and is executable (`-rwxr-xr-x`), and `command -v` prints a path. If `command -v` prints nothing, open a new terminal (or `source ~/.zprofile`) and retry — the installer added it to PATH.

- [ ] **Step 5: Verify the installed command actually runs**

Run: `~/.local/bin/process-sermon --help`
Expected: prints the argparse usage text and exits 0 (uv resolves Pillow via the script's inline metadata).

- [ ] **Step 6: Verify idempotency — re-run is safe**

Run: `bash install.sh`
Expected: same successful output; "already installed — skipping" lines for brew/ffmpeg/uv; no duplicate PATH block appended to `~/.zprofile` (verify with `grep -c 'sermon processor install.sh' ~/.zprofile` → `1`).

- [ ] **Step 7: Commit** (only after user go-ahead)

```bash
git add install.sh
git rm setup.sh 2>/dev/null || true   # no-op if setup.sh was never tracked
git commit -m "feat: add idempotent cross-Mac install.sh, remove setup.sh"
```

---

### Task 3: Update `README.md`

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Point setup references at the new installer**

Replace both occurrences of `setup.sh` with `install.sh`:
- In the Prerequisites code block: `bash setup.sh` → `bash install.sh`
- In Troubleshooting ("FFmpeg not found"): `→ Run `bash setup.sh` …` → `→ Run `bash install.sh` …`

- [ ] **Step 2: Switch the usage examples to the installed command**

Using Edit with replace_all, replace every occurrence of `python3 process_sermon.py` with `process-sermon` throughout `README.md` (affects the Weekly Workflow example, the "All Command-Line Options" block, the Audio Sync override examples, and the Troubleshooting `--keep-temp` example).

- [ ] **Step 3: Add a dev/in-repo note under the Prerequisites section**

After the `bash install.sh` Prerequisites block, add:

```markdown
> **Running from the repo without installing (development):**
> `uv run process_sermon.py recording.mov --start ... --end ... --title "..."`
> uv provisions Pillow automatically from the script's inline metadata.
```

- [ ] **Step 4: Add the PATH caveat where the installer is introduced**

In the Prerequisites section, after the install command, add:

```markdown
The installer puts the `process-sermon` command in `~/.local/bin` and adds that
folder to your PATH. If `process-sermon` isn't found right after install, open a
new terminal window (or run `source ~/.zprofile`).
```

- [ ] **Step 5: Add a "Installing on another Mac" subsection near the top (after Prerequisites)**

```markdown
## Installing on another Mac

The install is self-contained and works on both Intel and Apple Silicon Macs.
On a machine that does **not** have this folder synced:

1. Get the repo onto the machine — `git clone` it, or copy the folder via
   AirDrop / USB.
2. From inside the folder, run `bash install.sh`.
3. Copy your title card graphic to `~/SermonAssets/title_card_background.jpg`.

`install.sh` installs Homebrew, FFmpeg, and uv as needed, then installs the
`process-sermon` command. It's safe to re-run any time to update the command.
```

- [ ] **Step 6: Verify no stale references remain**

Run: `grep -nE "setup\.sh|python3 process_sermon\.py" README.md`
Expected: no output (exit 1 from grep is fine — it means no matches).

- [ ] **Step 7: Commit** (only after user go-ahead)

```bash
git add README.md
git commit -m "docs: update README for process-sermon command and install.sh"
```

---

### Task 4: Update `CLAUDE.md`

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1: Replace the Commands section**

Replace the existing fenced `bash` block under `## Commands` with:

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

- [ ] **Step 2: Note the distribution model in the "What this is" section**

Append this sentence to the "What this is" paragraph:

```markdown
The script is a self-contained PEP 723 uv script (shebang `uv run --script`, with its Pillow dependency declared inline) and is installed as the `process-sermon` command by `install.sh`.
```

- [ ] **Step 3: Verify no stale references remain**

Run: `grep -nE "setup\.sh|python3 process_sermon\.py" CLAUDE.md`
Expected: no output.

- [ ] **Step 4: Commit** (only after user go-ahead)

```bash
git add CLAUDE.md
git commit -m "docs: update CLAUDE.md for install.sh and process-sermon command"
```

---

## Self-review (completed during planning)

- **Spec coverage:** PEP 723 conversion → Task 1. `install.sh` (Homebrew/ffmpeg/uv, copy to PATH, PATH update, folders, summary) → Task 2. Replace `setup.sh` → Task 2 Step 2. README updates → Task 3. CLAUDE.md updates → Task 4. Cross-Mac/Intel support → Task 2 (arch-detecting brew shellenv, no hardcoded paths). Standalone copy (not symlink) → Task 2 Step 1 (`cp`). All spec sections covered.
- **Placeholder scan:** No TBD/TODO; all code and commands are concrete.
- **Consistency:** `process-sermon`, `~/.local/bin`, `~/.zprofile`, and `title_card_background.jpg` are used identically across tasks and match the installer.
- **Out of scope (unchanged):** CONFIG model / `~/.sermon_processor.json`, the processing pipeline, and the unused `main.py` stub.
