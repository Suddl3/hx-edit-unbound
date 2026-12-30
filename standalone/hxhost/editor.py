"""The modules the host works with: this program's own (standalone/parts/), then those it shares with HX Edit Unbound (src/)."""
from __future__ import annotations

import importlib
from pathlib import Path
import sys
from types import ModuleType

SRC = Path(__file__).resolve().parents[2] / 'src'
PARTS = Path(__file__).resolve().parents[1] / 'parts'


def on_path() -> None:
    """Both folders are on Python's path, parts/ before src/: a module that is in both is taken from parts/."""
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    if str(PARTS) not in sys.path[:sys.path.index(str(SRC))]:
        sys.path.insert(0, str(PARTS))


def module(name: str) -> ModuleType:
    on_path()
    return importlib.import_module(name)
