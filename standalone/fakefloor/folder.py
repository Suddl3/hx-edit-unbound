"""A FakeFloor with the presets of a folder: files <setlist>_<number>.bin, and lists.json for the names if it is there."""
from __future__ import annotations

import json
import re
from pathlib import Path

from hxhost.preset import Preset
from hxhost.protocol import PRESETS_PER_SETLIST, K
from hxhost.wire import from_name

from .floor import FakeFloor, StoredPreset
from .presets import PresetBlobs

SETLISTS = 8


def read_folder(folder: Path, tools: PresetBlobs | None = None) -> FakeFloor:
    tools, presets = tools or PresetBlobs(), {}
    setlists, names = _names(Path(folder) / "lists.json")
    for file in sorted(Path(folder).glob("*.bin")):
        found = re.fullmatch(r"(\d)_(\d{1,3})", file.stem)
        if found and int(found[1]) < SETLISTS and int(found[2]) < PRESETS_PER_SETLIST:
            place, blob = (int(found[1]), int(found[2])), file.read_bytes()
            Preset.decode(blob)
            presets[place] = StoredPreset(names.get(place, f"Preset {found[1]}-{place[1]}"), blob)
    if not presets:
        raise ValueError(f"no presets named like 0_000.bin in {folder}")
    fake = FakeFloor(tools, presets, tools.blank(next(iter(presets.values())).blob))
    fake.setlists = setlists or [f"SETLIST {n + 1}" for n in range(SETLISTS)]
    return fake


def _names(file: Path) -> tuple[list[str], dict[tuple[int, int], str]]:
    """The Floor's answers to the list requests, as JSON: keys are text, bytes are {"hex": ...}."""
    if not file.exists():
        return [], {}
    lists = json.loads(file.read_text(encoding="utf-8"))
    setlists = [_text(name) for entry in lists["setlists"] for name in entry.values()]
    names = {divmod(int(number), PRESETS_PER_SETLIST): _text(info[str(int(K.NAME))])
             for setlist in lists["names"] for entry in setlist for number, info in entry.items()}
    return setlists, names


def _text(value: object) -> str:
    return from_name(bytes.fromhex(value["hex"]) if isinstance(value, dict) else value)
