"""What the user chose in the pages and keeps from one start to the next: settings.json in the standalone editor's own
folder, with the keys and the checks of the editor's own modules. HX Edit Unbound's settings are never read or written."""
from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from . import placeword
from .editor import module
from .whole import patiently, put_in_place

log = logging.getLogger(__name__)
DAMAGED = "Your settings file was damaged, so the editor starts with the usual settings."
DAMAGED_KEPT = "The damaged file is kept as {}."
UNREAD = "Your settings could not be read. What you choose now counts until the editor closes."
UNREAD_WHY = "Another program may have the file open. It is left as it is: start the editor again to read it."
NAMES = ('pin', 'prefs', 'unsavedNote', 'layout', 'scenePin', 'drawerWidth')     # the pages' requests answered here


class Choices:
    def __init__(self, folder: Path):
        self.folder, self._writing = Path(folder), threading.Lock()
        self.file = self.folder / 'settings.json'
        self.trouble: Optional[tuple] = None            # what the player is to be told of the file, once: (text, detail)
        self._unread = False                            # the file is there and was not read: it is not written over
        self.settings: dict = self._read()
        placeword.follow(self.settings)
        self.followed: Callable[[dict], None] = lambda settings: None          # told the settings at each change
        self.floor_settings: Callable[[], Optional[dict]] = lambda: None        # the Floor settings page, by who has it
        self.firmware_notice: Callable[[], Optional[str]] = lambda: None        # a line where the Floor did not say its firmware
        self.pictures: Optional[str] = None             # "3d", "named" or "plain": what the pages show; None: not worked out yet
        self.names_here = self.settings.get('realNames') is True                # (the menu's switch applies at the next start)
        self.floor_names: Callable[[], Optional[str]] = lambda: None            # "helix" or "real" by the Floor's setting, or not known
        self.names_switch: Callable[[], Optional[bool]] = lambda: None          # whether its firmware has that setting, or not known
        self._names_read: Optional[str] = None          # "helix" or "real" as the Floor last said of itself

    def _read(self) -> dict:
        try:
            data = patiently(self.file.read_bytes)      # (a virus scanner or a backup can have it for a moment)
        except FileNotFoundError:
            return {}
        except OSError as error:
            log.error("the settings were not read: %s", error)
            self._unread, self.trouble = True, (UNREAD, UNREAD_WHY)
            return {}
        try:
            found = json.loads(data.decode('utf-8'))
            if isinstance(found, dict):
                return found
        except ValueError as error:
            log.error("the settings are damaged: %s", error)
        try:
            aside = self._put_aside()
        except OSError as error:
            log.error("the damaged settings could not be put aside: %s", error)
            self._unread, self.trouble = True, (UNREAD, UNREAD_WHY)
        else:
            self.trouble = DAMAGED, DAMAGED_KEPT.format(aside)
        return {}

    def _put_aside(self) -> Path:
        """The damaged file under a name that nothing has yet."""
        number = 1
        while (aside := self.folder / f"{self.file.name}.damaged{f' {number}' if number > 1 else ''}").exists():
            number += 1
        patiently(lambda: self.file.rename(aside))
        return aside

    def keep(self, name: str, value: Any) -> Optional[list]:
        """A page's request (one of NAMES) checked and kept: the messages that answer it. None: refused."""
        page = module('workbench')
        if name == 'pin':
            pins = page.pins_after(self.settings, value)
            return None if pins is None else self._save(page.PINS, pins) or [self.pins()]
        if name == 'prefs':
            prefs = page.prefs_after(self.settings, value)
            return None if prefs is None else self._save(page.PREFS, {'levels': prefs['levels']}) or [self.prefs()]
        if name == 'unsavedNote':
            return []                                    # (not kept: the Floor itself says it, state.leftUnsaved)
        if name == 'realNames':                          # (the menu's switch: the names change at the next start)
            if self.floor_says() is not None:            # (the switch would only contradict the Floor)
                return [{'type': 'notice', 'text': self._names_note()}, self.options()]
            return self._save(name, self.settings.get(name) is not True) or [self.options()]
        rules = {'layout': (page.LAYOUT, page.checked_layout), 'scenePin': (page.SCENE_PIN, page.checked_scene_pin),
                 'drawerWidth': (page.DRAWER_WIDTH, page.checked_drawer_width)}
        key, check = rules.get(name, ('', lambda _: None))
        checked = check(value)
        return None if checked is None else self._save(key, checked) or [self.options()]

    def follow(self, follow: Any) -> bool:
        """gear_follow.follow's answer: the Floor's pictures and names where it said them and they can be trusted, else the
        ones chosen here. Whether the pages show others now."""
        if not isinstance(follow, dict):
            return False
        before = self.pictures, self.floor_says()
        self.pictures = follow.get('pictures')
        self._names_read = follow.get('names') if (follow.get('follows') or {}).get('names') else None
        return before != (self.pictures, self.floor_says())

    def floor_says(self) -> Optional[str]:
        """The names the Floor shows: by its setting, or (a firmware without it, a Floor not asked yet) by what it last said of itself."""
        return self.floor_names() or self._names_read

    def real_names(self) -> bool:
        """Whether models go by the gear they model: as on the Floor, where it says so, else as chosen here."""
        names = self.floor_says()
        return self.settings.get('realNames') is True if names is None else names == 'real'

    def names_now(self) -> bool:
        """real_names, as the pages show them until the next start."""
        names = self.floor_says()
        return self.names_here if names is None else names == 'real'

    def _names_note(self) -> str:
        return module('gear_follow').names_note(self.names_switch())

    def pins(self) -> dict:
        return {'type': 'pins', 'pins': module('workbench').pinned(self.settings)}

    def prefs(self) -> dict:
        return {'type': 'prefs', 'prefs': {**module('workbench').prefs(self.settings), 'unsaved': None}}

    def options(self) -> dict:
        """The Unbound menu and the page's shape. What belongs to HX Edit's own window, or is not here yet, is off."""
        page = module('workbench')
        return {'type': 'options', 'options': {
            'level': True, 'menuRow': False, 'menuBar': False, 'classic': False, 'layout': page.layout_of(self.settings), 'firmwareNotice': self.firmware_notice(),
            'realNames': self.real_names(), 'namesFromFloor': self.floor_says() is not None,
            'namesNote': self._names_note() if self.floor_says() is not None else None, 'floorSettings': self.floor_settings(),
            'drawerWidth': page.drawer_width_of(self.settings), 'scenePin': page.scene_pin_of(self.settings)}}

    def put(self, values: dict) -> None:
        """Values that were checked elsewhere, kept."""
        for key, value in values.items():
            self._save(key, value)

    def _save(self, key: str, value: Any) -> None:
        self.save({key: value})

    def save(self, changed: dict) -> None:
        """Written beside the file and put in its place, so it is never half a file. From any thread."""
        with self._writing:
            self._write(changed)

    def _write(self, changed: dict) -> None:
        self.settings.update(changed)
        placeword.follow(self.settings)
        self.followed(self.settings)                    # (also when the disk takes nothing)
        if self._unread:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        part = self.file.with_suffix('.part')
        with part.open('wb') as file:                   # (on the disk before it takes the other's place: after a power cut it is whole)
            file.write((json.dumps(self.settings, indent=2) + '\n').encode('utf-8'))
            file.flush()
            os.fsync(file.fileno())
        put_in_place(part, self.file)
