#!/bin/sh
# Installs what VibeStrings needs: system packages (asks for the password of sudo if some are missing), then the folder .venv
# next to this file. Run it again after an update that adds a dependency.
set -eu
cd "$(dirname "$0")"

# A Python from 3.10 with Tkinter and venv.
find_python() {
    for name in python3 python3.13 python3.12 python3.11 python3.10 python3.14; do
        if "$name" -c 'import sys, tkinter, venv, ensurepip; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
            echo "$name"
            return
        fi
    done
}

has_audio() {
    { ldconfig -p || /sbin/ldconfig -p; } 2>/dev/null | grep -q 'libportaudio\.so\.2'
}

as_root() {
    if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi
}

system_packages() {
    echo "Installing the system packages: Python with Tkinter, and PortAudio for the sound."
    if command -v apt-get >/dev/null; then
        as_root apt-get update && as_root apt-get install -y python3 python3-venv python3-tk libportaudio2
    elif command -v dnf >/dev/null; then
        as_root dnf install -y python3 python3-tkinter portaudio
    elif command -v pacman >/dev/null; then
        as_root pacman -S --needed --noconfirm python tk portaudio
    elif command -v zypper >/dev/null; then
        as_root zypper install -y python3 python3-tk portaudio
    else
        echo "Unknown distribution: install Python 3.10 or newer with Tkinter and venv, and PortAudio."
        return 1
    fi
}

if { [ ! -x .venv/bin/python ] && [ -z "$(find_python)" ]; } || ! has_audio; then
    system_packages || echo "The system packages were not all installed: going on without them."
fi

if [ ! -x .venv/bin/python ]; then
    python=$(find_python)
    if [ -z "$python" ]; then
        echo "Python 3.10 or newer, with Tkinter and venv, was not found." >&2
        exit 1
    fi
    echo "Creating .venv with $python"
    "$python" -m venv .venv
fi
if ! .venv/bin/python -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    echo "The Python of the folder .venv does not work any more, is older than 3.10 or has no Tkinter." >&2
    echo "Delete the folder .venv, then run ./install.sh again." >&2
    exit 1
fi

echo "Installing the dependencies. The first time takes a few minutes."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e "python[gui]"
# Only for a MIDI keyboard. Where there is no ready-made package, it needs a compiler and the headers of ALSA.
.venv/bin/python -m pip install -e "python[gui,midi]" ||
    echo "No MIDI keyboard: python-rtmidi was not installed. It needs a C++ compiler and the ALSA headers (libasound2-dev on Debian and Ubuntu)."
.venv/bin/python -c 'import numpy, scipy, numba, vibestrings.gui.app'
has_audio || echo "PortAudio is missing: VibeStrings works, but silently."
echo
echo "VibeStrings is installed. Start it with ./launch.sh"
