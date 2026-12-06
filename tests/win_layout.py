"""The Windows layout the library view reads HX Edit's objects through (native_win.js createNamViewLayoutWin), for the
Node replays of nam_view.js: they run against the exact Windows offsets, bound to L as installNamView binds it."""

from pathlib import Path

WIN_LAYOUT = ((Path(__file__).resolve().parents[1] / 'src' / 'native_win.js').read_text(encoding='utf-8')
              + '\nconst L = createNamViewLayoutWin();\n')
