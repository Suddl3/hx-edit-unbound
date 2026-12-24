#!/bin/bash
# Starts HX Edit Unbound (the Mac's start.ps1; run ./setup.sh once before).
# usage: ./start.sh [--dry-run]   (--dry-run: only show what would start it; nothing is started)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HERE/src/build/HX Edit NAM.app"
if [ ! -d "$APP" ]; then
  echo 'HX Edit Unbound is not set up yet. Run ./setup.sh first.'
  exit 1
fi
if [ "${1:-}" = '--dry-run' ]; then
  echo "Would start: open \"$APP\""
  exit 0
fi
if pgrep -x 'HX Edit' >/dev/null 2>&1; then
  echo 'HX Edit is open. Quit it, then run ./start.sh again.'
  exit 1
fi
echo 'Starting HX Edit Unbound...'
exec open "$APP"
