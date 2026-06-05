#!/usr/bin/env bash
# Dev launcher — run The Mill Phone in the foreground for testing.
#   ./dev.sh          → web UI on :8080, audio to the headphone jack
#   Ctrl-C            → stop it
#   (up-arrow, Enter) → run it again after changes are pushed
#
# Kills any stray background instance first so you always get a single fresh one.
cd "$(dirname "$0")"

pkill -f "python3 main.py" 2>/dev/null && sleep 1

export MILLPHONE_WEB_PORT="${MILLPHONE_WEB_PORT:-8080}"
export SDL_AUDIODRIVER=alsa

echo "Starting The Mill Phone — web UI on :$MILLPHONE_WEB_PORT  (Ctrl-C to stop)"
exec python3 main.py
