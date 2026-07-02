#!/bin/bash
# install.sh — One-time, repeatable install for the sermon processor.
# Installs system dependencies, puts the `process-sermon` CLI on PATH, and
# adds a double-click "Sermon Processor" launcher to the Desktop.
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

# ── 4. Install the CLI shim + double-click launcher ───────────────────────────
echo ""
echo "▶ Installing the '$COMMAND_NAME' CLI to $BIN_DIR..."
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/$COMMAND_NAME" <<EOF
#!/bin/bash
exec env PYTHONPATH="$SCRIPT_DIR" uv run --project "$SCRIPT_DIR" python -m sermon_processor.cli "\$@"
EOF
chmod +x "$BIN_DIR/$COMMAND_NAME"

echo "▶ Installing the double-click launcher to the Desktop..."
LAUNCHER="$HOME/Desktop/Sermon Processor.command"
sed "s|PROJECT_DIR_PLACEHOLDER|$SCRIPT_DIR|" "$SCRIPT_DIR/launch_sermon_app.command" > "$LAUNCHER"
chmod +x "$LAUNCHER"

echo "▶ Priming the Python environment (uv sync)..."
( cd "$SCRIPT_DIR" && uv sync )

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
echo "  2. Launch the app:"
echo "       Double-click 'Sermon Processor' on your Desktop"
echo "       (or run: $COMMAND_NAME <recording> --start .. --end .. --title \"..\")"
echo ""
echo "  3. Check the output in ~/Desktop/Sermons/"
echo "═══════════════════════════════════════"
echo ""
