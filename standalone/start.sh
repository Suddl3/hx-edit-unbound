#!/bin/sh
# Starts the standalone editor from this folder on Linux or a Mac (Windows: start.ps1).
#   sh start.sh [--fake FOLDER] [arguments for Electron...]
#   --fake FOLDER   a folder of presets (0_000.bin ...): no Floor and no USB, a made-up one
# The Python: HXU_PYTHON, else .venv here or beside this folder, else python3; it needs the packages of pack/contents.py.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
fake=
if [ "${1:-}" = --fake ]; then fake=$(CDPATH= cd -- "$2" && pwd); shift 2; fi

python=
for candidate in "${HXU_PYTHON:-}" "$here/.venv/bin/python" "$here/../.venv/bin/python" python3; do
  if [ -n "$candidate" ] && "$candidate" -c 'import msgpack, usb.core' 2>/dev/null; then python=$candidate; break; fi
done
[ -n "$python" ] || { echo "No Python with msgpack and pyusb was found. Set HXU_PYTHON to one that has them." >&2; exit 1; }
[ -d "$here/app/node_modules/electron" ] || (cd "$here/app" && npm ci --no-audit --no-fund)

HXU_HOST=$("$python" -c 'import json, sys; print(json.dumps(sys.argv[1:]))' "$python" "$here/hxhost/main.py" ${fake:+--fake "$fake"})
export HXU_HOST
unset ELECTRON_RUN_AS_NODE
cd "$here/app"
exec node -e 'require("child_process").spawn(require("electron"), process.argv.slice(1), {stdio: "inherit"}).on("exit", code => process.exit(code ?? 1))' -- "$here/app" "$@"
