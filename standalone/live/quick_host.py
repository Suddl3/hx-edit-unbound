"""The editor's host as it is, for a real Floor, but for one thing: a Lite 16 or 14 is trained in 40 steps (3000 take ten minutes).
In HOSTJSON of rows1.js in place of hxhost/main.py."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost import main as host                             # noqa: E402
from hxhost.editor import module                            # noqa: E402

if __name__ == "__main__":
    module("nam_optimize").LIGHT_STEPS = 40
    code = host.main()
    sys.stderr.flush()
    os._exit(code)                                          # (as hxhost/main.py ends)
