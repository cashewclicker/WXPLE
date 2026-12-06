#!/bin/bash
set -euo pipefail

# Ensure Plymouth yields the display cleanly before OOBE launches
if command -v plymouth >/dev/null 2>&1; then
    plymouth quit --retain-splash || true
fi

export HOME=/root
export XDG_RUNTIME_DIR="/run/user/0"
mkdir -p "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"

# Force XPlasma Plus Qt6 widget style, XP cursors, and Tahoma OS fonts exclusively in OOBE
export QT_PLUGIN_PATH="/opt/wxple/xplasma-runtime/lib/xplasma/qt6:${QT_PLUGIN_PATH:-}"
export QT_STYLE_OVERRIDE="xplasma"
export XCURSOR_THEME="xp-windows-default"
export XCURSOR_SIZE="32"

# Unmute default ALSA outputs so OOBE background music is audible immediately
if command -v amixer >/dev/null 2>&1; then
    for ctl in Master PCM Speaker Headphone Front; do
        amixer -q sset "$ctl" 85% unmute 2>/dev/null || true
    done
fi

fc-cache -f >/dev/null 2>&1 || true

# Prefer KWin Wayland fullscreen wrapper; fall back to Xorg xinit on legacy/virtual GPUs
if command -v kwin_wayland >/dev/null 2>&1; then
    export QT_QPA_PLATFORM=wayland
    if dbus-run-session -- kwin_wayland --no-lockscreen --no-global-shortcuts --exit-with-session /usr/local/bin/wxple-oobe.py; then
        exit 0
    fi
fi

export QT_QPA_PLATFORM=xcb
exec xinit /usr/local/bin/wxple-oobe.py -- :0 -nolisten tcp vt1
