"""The looks of HX Edit Unbound, brought over once, and the art packs it has: its choice of backgrounds, the presets' own looks, and its records of
what it sent to the Floor; and, once too, the player's other choices. Its files are only read. Nothing is brought over looks or
choices that are made here already."""
from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from .choices import Choices
from .editor import module

log = logging.getLogger(__name__)
DONE = "looksBroughtOver"
KEYS = ("presetLooks", "floorLook", "showGearAs", "realNames", "realGearArt", "floorLiveJson",
        "linkBridge")                                   # (there too: look changes go at once; off unless the player turned it on)
CHOICES_DONE = "choicesBroughtOver"
ART = ("models", "captures", "scenes")                  # focusArt's folders (focus_view.art_folders): named, not copied
RECORDS = ("floor-sent.json", "floor-look.json", "floor-presets.json", "floor-seen.json")


def bring_looks(choices: Choices, library: Any, source: Path) -> bool:
    """source: the other program's library folder; its settings.json lies beside that. True when they were brought now."""
    ours = choices.settings
    records = module("floor_send").paths(library.folder)
    if ours.get(DONE) or ours.get("presetLooks") or ours.get("floorLook") or records[1].exists():
        return False
    try:
        theirs = _settings(source)
        for name in RECORDS:
            if (source / name).is_file():
                Path(library.folder).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / name, Path(library.folder) / name)
    except (OSError, ValueError) as error:
        log.info("no looks of HX Edit Unbound: %s", error)
        return False
    choices.save({**{key: theirs[key] for key in KEYS if key in theirs and key not in ours}, DONE: True})
    return True


def bring_art(source: Path) -> None:
    """source: the other program's folder. The art packs that are there and not here, as hard links: at once, and no second copy
    of them on the disk. Where that cannot be done, Art packs offers the download."""
    send = module("floor_send")
    for ours in (*(send.ART_DIR / variant for variant in send.ART_FILES), send.CAPTURE_DIR):
        theirs, part = source / ours.relative_to(send.DATA), ours.with_name(ours.name + ".new")
        if ours.exists() or not theirs.is_dir():
            continue
        try:
            shutil.rmtree(part, ignore_errors=True)
            part.mkdir(parents=True)
            for picture in theirs.glob("*.png"):
                os.link(picture, part / picture.name)
            if any(part.iterdir()):
                part.rename(ours)
        except OSError as error:
            log.info("an art pack was not brought over: %s", error)
        finally:
            shutil.rmtree(part, ignore_errors=True)


def bring_choices(choices: Choices, source: Path) -> bool:
    """The pinned presets, the Levels page's choices, the layout, the drawer's width, the scene pin and the art folders, each checked
    as the page's own request. True when they were brought now; without settings that can be read it is tried at the next start."""
    if choices.settings.get(CHOICES_DONE):
        return False
    try:
        theirs = _settings(source)
    except (OSError, ValueError) as error:
        log.info("no choices of HX Edit Unbound: %s", error)
        return False
    page = module("workbench")
    levels, art = page.prefs_after({}, theirs.get(page.PREFS)), theirs.get("focusArt")
    found = {page.PINS: page.pinned(theirs) or None, page.PREFS: levels and {"levels": levels["levels"]},
             page.LAYOUT: page.checked_layout(theirs.get(page.LAYOUT)),
             page.DRAWER_WIDTH: page.checked_drawer_width(theirs.get(page.DRAWER_WIDTH)),
             page.SCENE_PIN: page.checked_scene_pin(theirs.get(page.SCENE_PIN)),
             "focusArt": {name: art[name] for name in ART if isinstance(art.get(name), str)} or None if isinstance(art, dict) else None}
    choices.save({**{key: value for key, value in found.items() if value is not None and key not in choices.settings}, CHOICES_DONE: True})
    return True


def _settings(source: Path) -> dict:
    """The other program's settings. OSError or ValueError without any that can be read."""
    theirs = json.loads((source.parent / "settings.json").read_text(encoding="utf-8-sig"))
    if not isinstance(theirs, dict):
        raise ValueError("its settings are damaged")
    return theirs
