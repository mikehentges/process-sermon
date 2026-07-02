#!/bin/bash
# Double-click launcher for the Sermon Processor web app.
# install.sh regenerates this on the Desktop with PROJECT_DIR filled in.
set -euo pipefail
cd "PROJECT_DIR_PLACEHOLDER"
exec uv run python -m sermon_processor.server
