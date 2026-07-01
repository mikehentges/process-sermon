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
