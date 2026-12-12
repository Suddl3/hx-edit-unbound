#!/bin/bash
# Sets up HX Edit Unbound on this Mac, once (the Mac's setup.ps1). Safe to run again: it skips what is already done.
#
# Checks macOS on Apple Silicon, the Xcode Command Line Tools, the official HX Edit 3.82, Python 3.10+, Git and uv;
# gets the Floor tools (hx-unbound-floor) beside this folder, as setup.ps1 does;
# builds "HX Edit NAM.app" in src/build from your own HX Edit (src/build-macos.py: it fetches the converter at the
# commit this editor is made for); asks once for your TONE3000 Publishable Key. HX Edit itself is never changed: the
# app carries its own copy, made from your install.
#
# usage: ./setup.sh [--check] [--key t3k_pub_... | --key skip]
#   --check  only check what is needed; nothing is built
#   --key    save this TONE3000 Publishable Key without asking ("skip": leave it out)
# HX_EDIT_SOURCE: another HX Edit 3.82 app, PKG or DMG (default: /Applications/Line6/HX Edit.app)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
CHECK=0
KEY=''
while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK=1 ;;
    --key) shift; KEY="${1:-}" ;;
    *) echo "usage: ./setup.sh [--check] [--key t3k_pub_... | --key skip]"; exit 2 ;;
  esac
  shift
done
SETTINGS="$HOME/Library/Application Support/HX Edit Unbound"
KEY_FILE="$SETTINGS/tone3000-publishable-key"

say() { echo "$1"; }
done_() { echo "  OK  $1"; }
skip() { echo "  --  $1"; }
stop() { echo; echo "$1"; echo 'Nothing else was changed. Run ./setup.sh again once that is done.'; exit 1; }

say 'Setting up HX Edit Unbound'
say ''

# 1. macOS on Apple Silicon
[ "$(uname -s)" = 'Darwin' ] && [ "$(uname -m)" = 'arm64' ] || stop 'HX Edit Unbound for macOS needs a Mac with Apple Silicon.'
done_ "macOS $(sw_vers -productVersion) on Apple Silicon"

# 2. The Xcode Command Line Tools (clang and codesign build the app's small native parts and sign it)
if ! xcode-select -p >/dev/null 2>&1 || ! [ -x /usr/bin/clang ]; then
  stop 'The Xcode Command Line Tools are missing. Run: xcode-select --install, then run setup again.'
fi
done_ 'Xcode Command Line Tools found'

# 3. The official HX Edit 3.82 (the build checks the same digest: src/prepare_editor_macos.py EDITOR_HASH)
SOURCE="${HX_EDIT_SOURCE:-/Applications/Line6/HX Edit.app}"
EDITOR_HASH="$(sed -n "s/^EDITOR_HASH = '\([0-9a-f]\{64\}\)'$/\1/p" "$HERE/src/prepare_editor_macos.py")"
[ -n "$EDITOR_HASH" ] || stop 'src/prepare_editor_macos.py has no EDITOR_HASH: this checkout is incomplete.'
if [ -d "$SOURCE" ]; then
  [ -f "$SOURCE/Contents/MacOS/HX Edit" ] || stop "HX Edit was not found in $SOURCE. Install the official Line 6 HX Edit 3.82 (line6.com/software), then run setup again."
  found="$(shasum -a 256 "$SOURCE/Contents/MacOS/HX Edit" | cut -d' ' -f1)"
  [ "$found" = "$EDITOR_HASH" ] || stop "The HX Edit in $SOURCE is not version 3.82. HX Edit Unbound works only with HX Edit 3.82: install that version from line6.com/software, then run setup again."
  done_ "HX Edit 3.82 found in $SOURCE"
elif [ -f "$SOURCE" ]; then
  skip "HX Edit installer $SOURCE (the build checks it is 3.82)"
else
  stop "HX Edit was not found in $SOURCE. Install the official Line 6 HX Edit 3.82 (line6.com/software), then run setup again."
fi

# 4. Python 3.10 or newer (runs the build), Git (fetches the converter) and uv (bundles the app's own Python)
command -v python3 >/dev/null 2>&1 || stop 'Python 3 was not found. Install Python 3.10 or newer (python.org or Homebrew), then run setup again.'
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || stop "Python $(python3 -c 'import platform; print(platform.python_version())') is too old. Install Python 3.10 or newer, then run setup again."
done_ "Python $(python3 -c 'import platform; print(platform.python_version())')"
command -v git >/dev/null 2>&1 || stop 'Git was not found. Run: xcode-select --install (it includes Git), then run setup again.'
done_ 'Git found'
command -v uv >/dev/null 2>&1 || stop 'uv was not found. Install it (brew install uv, or docs.astral.sh/uv), then run setup again.'
done_ 'uv found'

# 5. The Floor tools: Suddl3/hx-unbound-floor next to this folder (Floor look's readings; the build records where, as
# setup.ps1 puts it for floor_send.py). Their contract is src/floor_send.py TOOLS_CONTRACT: an older checkout is updated.
FLOOR_TOOLS="$(dirname "$HERE")/hx-unbound-floor"
FLOOR_TOOLS_CONTRACT=2
tools_contract() { sed -n 's/^CONTRACT = \([0-9][0-9]*\).*/\1/p' "$FLOOR_TOOLS/helix-floor/floor/store_input.py" 2>/dev/null | head -1; }
if [ -f "$FLOOR_TOOLS/helix-floor/floor/auto/floor_look.py" ] && [ "$(tools_contract)" -ge "$FLOOR_TOOLS_CONTRACT" ] 2>/dev/null; then
  skip "The Floor tools are already there ($FLOOR_TOOLS)"
elif [ "$CHECK" = 1 ]; then
  skip "The Floor tools are not fetched (--check): they go in $FLOOR_TOOLS"
elif [ -d "$FLOOR_TOOLS/.git" ]; then
  say "  ..  Updating the Floor tools in $FLOOR_TOOLS"
  if git -C "$FLOOR_TOOLS" pull --quiet --ff-only && [ "$(tools_contract)" -ge "$FLOOR_TOOLS_CONTRACT" ] 2>/dev/null; then
    done_ "The Floor tools are up to date ($FLOOR_TOOLS)"
  else
    say "  !!  Could not update $FLOOR_TOOLS; Floor look needs the Floor tools from hx-unbound-floor main (contract $FLOOR_TOOLS_CONTRACT or later)."
  fi
elif [ -e "$FLOOR_TOOLS" ]; then
  say "  !!  There is a folder $FLOOR_TOOLS that is not a Git checkout; Floor look will not find its tools there."
else
  say "  ..  Getting the Floor tools (hx-unbound-floor) into $FLOOR_TOOLS"
  if git clone --quiet --depth 1 https://github.com/Suddl3/hx-unbound-floor.git "$FLOOR_TOOLS"; then
    done_ "The Floor tools are in $FLOOR_TOOLS"
  else
    say '  !!  Getting hx-unbound-floor failed: Floor look cannot read the Floor until setup runs again.'
  fi
fi

# 6. The app, built from your own HX Edit
APP="$HERE/src/build/HX Edit NAM.app"
if [ "$CHECK" = 1 ]; then
  skip 'The app is not built (--check)'
else
  say "  ..  Building the app (a few minutes the first time)"
  python3 "$HERE/src/build-macos.py" "$SOURCE" || stop 'The build failed: its messages are above.'
  done_ "The app is in $APP"
fi

# 7. The TONE3000 Publishable Key, saved once, readable by you only (never shown)
valid_key() { case "$1" in t3k_pub_*) [ "${#1}" -gt 8 ] && ! printf '%s' "$1" | grep -q '[[:space:]]' ;; *) return 1 ;; esac; }
save_key() { mkdir -p "$SETTINGS" && (umask 077; printf '%s' "$1" > "$KEY_FILE") && chmod 600 "$KEY_FILE"; }
if [ "$KEY" = 'skip' ]; then
  skip 'TONE3000 key left out'
elif [ -n "$KEY" ]; then
  valid_key "$KEY" || stop 'That is not a TONE3000 Publishable Key: it starts with t3k_pub_. Never use a Secret Key.'
  save_key "$KEY" && done_ 'TONE3000 key saved'
elif [ -f "$KEY_FILE" ]; then
  skip 'A TONE3000 key is already saved'
elif [ -t 0 ]; then
  say ''
  say 'TONE3000 (optional): to browse and preview tones from TONE3000, paste your own Publishable Key.'
  say 'It is on tone3000.com under Settings > API Keys and starts with t3k_pub_. Never paste a Secret Key.'
  while true; do
    read -r -s -p 'Publishable Key (press Enter to skip): ' entered; echo
    [ -n "$entered" ] || { skip 'TONE3000 key left out (run setup again to add it)'; break; }
    if valid_key "$entered"; then save_key "$entered" && done_ 'TONE3000 key saved'; break; fi
    say 'That is not a Publishable Key (it starts with t3k_pub_). Try again, or press Enter to skip.'
  done
else
  skip 'TONE3000 key left out (run setup again in a terminal to add it)'
fi

say ''
if [ "$CHECK" = 1 ]; then say 'Everything needed is there. Run ./setup.sh to build the app.'
else say 'Setup is done. Start HX Edit Unbound with:  ./start.sh'; fi
