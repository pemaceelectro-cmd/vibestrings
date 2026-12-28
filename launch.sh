#!/bin/sh
# Starts the window of VibeStrings, and installs it first if needed.
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo "VibeStrings is not installed yet."
    ./install.sh
fi
exec .venv/bin/python -m vibestrings.gui "$@"
