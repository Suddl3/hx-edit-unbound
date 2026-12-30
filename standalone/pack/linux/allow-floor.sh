#!/bin/sh
# Run once, as root: sudo sh allow-floor.sh
# 1. Installs the rule by which the user at this PC may open a Helix Floor (70-hx-unbound.rules, beside this file).
# 2. Where this Linux keeps programs from making a sandbox of their own, gives the window's sandbox helper the rights it needs.
#    The editor's window does not start without a sandbox.
# --remove takes the rule and those rights away again. ROOT: a folder to install into instead of / (tests).
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
rules="${ROOT:-}/etc/udev/rules.d"
rule=70-hx-unbound.rules

if [ -z "${ROOT:-}" ] && [ "$(id -u)" != 0 ]; then
  echo "This has to run as root: sudo sh '$here/allow-floor.sh'" >&2
  exit 1
fi
if [ "${1:-}" = --remove ]; then
  rm -f -- "$rules/$rule"
  echo "Removed: $rules/$rule"
  if [ -u "$here/chrome-sandbox" ]; then
    chmod 0755 -- "$here/chrome-sandbox"
    echo "The window's sandbox helper has no special rights any more: $here/chrome-sandbox"
    echo "The editor's window may then not start on this PC. To give them back: sudo sh '$here/allow-floor.sh'"
  fi
else
  mkdir -p -- "$rules"
  cp -- "$here/$rule" "$rules/$rule"
  chmod 644 -- "$rules/$rule"
  echo "Installed: $rules/$rule"
  if [ -f "$here/chrome-sandbox" ] && ! sh "$here/hx-unbound" --sandbox-works; then
    [ -n "${ROOT:-}" ] || chown root:root -- "$here/chrome-sandbox"
    chmod 4755 -- "$here/chrome-sandbox"
    echo "The window's sandbox helper may do its work now: $here/chrome-sandbox"
  fi
fi
if [ -z "${ROOT:-}" ] && command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules || true
  udevadm trigger --subsystem-match=usb --attr-match=idVendor=0e41 || true
fi
echo "Unplug the Floor's USB cable and plug it in again."
