"""The program's own choices, as the Preferences window shows and changes them (CONTRACT.md 10). They are kept in settings.json
(Choices). Nothing here is the Floor's, a look or a pin."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from . import placeword
from .artpacks import NO_DEVELOPER_FILE, is_developer_file
from .choices import Choices
from .editor import module
from .folders import TOOLS, are_current, are_tools
from .irfile import CHANNELS
from .tonekey import ToneKey

NUMBERING, NUMBERINGS = placeword.KEY, ("number", "bank")       # 000 to 127, or 01A to 32D
BLOCK_NAMES = "blockNames"
IR_CHANNEL = "irChannel"
LIVE_LOOK = "linkBridge"
ART, ART_PARTS = "focusArt", ("models", "captures", "scenes")
DEVELOPER_FILE, TONE_KEY = "floorLiveJson", "toneKey"
PICTURES = frozenset((".png", ".jpg", ".jpeg", ".webp"))
NO_KEY = "That is not a TONE3000 Publishable Key: it starts with t3k_pub_. Never use a Secret Key."
KEY_NOT_KEPT = "The key could not be saved or removed on the disk. Is it full?"
LEVELS = ("metric", "target", "custom", "snapshots")                # of the Levels page's choices, those shown here


def ir_channel(settings: dict) -> str:
    """The channel a stereo WAV file goes into an IR slot by."""
    found = settings.get(IR_CHANNEL)
    return found if found in CHANNELS else CHANNELS[0]


def of_state(settings: dict) -> dict:
    """What the pages draw by: fields of their state."""
    return {"numbering": "bank" if settings.get(NUMBERING) == "bank" else "number", "blockNames": settings.get(BLOCK_NAMES) is not False}


class Refused(ValueError):
    """What was chosen cannot be used; the text says why."""


class Preferences:
    """gear(choice): shows gear as that, names and pictures (its answer comes later). key: TONE3000's. fetched: ToolDesk.view."""

    def __init__(self, choices: Choices, gear: Callable[[str], None], key: ToneKey, fetched: Callable[[], list] = list):
        self._fetched = fetched
        self._choices, self._gear, self._key = choices, gear, key
        self._page = module("workbench")
        self._kept = {NUMBERING: NUMBERINGS, BLOCK_NAMES: (True, False), IR_CHANNEL: CHANNELS, LIVE_LOOK: (True, False)}

    # -- shown
    def view(self) -> dict:
        settings, page = self._choices.settings, self._page
        levels = page.prefs(settings)["levels"]
        art = settings.get(ART) if isinstance(settings.get(ART), dict) else {}
        return {"layout": page.layout_of(settings), "drawerWidth": page.drawer_width_of(settings), "drawerWidths": list(page.DRAWER_WIDTHS),
                "scenePin": page.scene_pin_of(settings), **of_state(settings), IR_CHANNEL: ir_channel(settings),
                "gear": self._gear_view(), "levels": {name: levels[name] for name in LEVELS},
                "art": {part: _place(art.get(part), Path.is_dir) for part in ART_PARTS},
                LIVE_LOOK: settings.get(LIVE_LOOK) is True, "developerFile": self._developer_file(), "tools": self._tools(), "fetched": self._fetched(), TONE_KEY: self._key.view(),
                "floorPage": self._choices.floor_settings() is not None}

    def _gear_view(self) -> dict:
        catalog, settings = module("nam_catalog"), self._choices.settings
        missing = [choice for choice in ("real-named", "real-plain")
                   if catalog.real_gear_art({**settings, "realNames": True, "showGearAs": choice}) is None]
        chosen, notes = catalog.gear_choice(settings), []
        if note := self._choices.options()["options"]["namesNote"]:
            notes.append(note)
        pictures = module("gear_follow").wanted(chosen)[1]
        if self._choices.pictures not in (None, pictures) and chosen not in missing:
            notes.append("The pictures shown are the ones on your Floor. Floor look > Art packs sends it yours.")
        return {"chosen": chosen, "missing": missing, "note": " ".join(notes)}

    def _developer_file(self) -> dict:
        chosen = _place(self._choices.settings.get(DEVELOPER_FILE), Path.is_file)
        found = module("floor_send").live_json(self._choices.settings)
        return {**chosen, "used": str(found) if found else None}

    def _tools(self) -> dict:
        found = module("floor_send").tools_root(self._choices.settings)
        return {**_place(self._choices.settings.get(TOOLS), are_tools), "used": str(found) if found else None}

    # -- changed: the messages for the Workbench. None: no such choice, or not a value of it
    def change(self, name: Any, value: Any) -> Optional[list[dict]]:
        if not isinstance(name, str):
            return None
        if name in ("layout", "scenePin", "drawerWidth"):
            return self._choices.keep(name, value)
        if name == "gear":
            if value not in module("nam_catalog").GEAR_CHOICES:
                return None
            self._gear(value)
            return []
        if name == "levels":
            return self._levels(value)
        if name in self._kept:
            if not any(value is each or isinstance(value, str) and value == each for each in self._kept[name]):
                return None
            self._choices.save({name: value})
            return []
        if name == TONE_KEY or name == "forget" and value == TONE_KEY:
            return self._tone_key(value, name == "forget")
        if name == "forget" and value in (*ART_PARTS, DEVELOPER_FILE, TOOLS):
            self._put_path(value, None)
            return []
        return None

    def _tone_key(self, key: Any, forget: bool) -> list[dict]:
        """Kept, or forgotten here: HX Edit Unbound's stays, and counts again."""
        try:
            if forget:
                self._key.forget()
            elif not (isinstance(key, str) and self._key.keep(key)):
                raise Refused(NO_KEY)
        except OSError as error:
            raise Refused(KEY_NOT_KEPT) from error
        return []

    def _levels(self, value: Any) -> Optional[list[dict]]:
        """Only what is named changes: the sounds' own offsets stay."""
        if not isinstance(value, dict) or not value or not value.keys() <= set(LEVELS):
            return None
        before = self._page.prefs(self._choices.settings)["levels"]
        wanted = {**before, **value}
        after = self._page.prefs({self._page.PREFS: {"levels": wanted}})["levels"]
        if any(after[name] != wanted[name] for name in value):          # (the page's own rules left it out)
            return None
        return self._choices.keep("prefs", {"levels": wanted})

    def choose(self, what: Any, path: Path) -> None:
        """A folder or a file the player picked in a dialog. Refused where it is not what it should be."""
        if what in ART_PARTS:
            if not _has_pictures(path):
                raise Refused("There are no pictures in that folder.")
        elif what == DEVELOPER_FILE:
            if not is_developer_file(path):
                raise Refused(NO_DEVELOPER_FILE)
        elif what == TOOLS:
            if not are_tools(path):
                raise Refused("The Floor tools are not in that folder. Choose the folder hx-unbound-floor itself.")
            if not are_current(path):
                raise Refused("The Floor tools in that folder are older than this editor needs.")
        else:
            raise Refused("That is not known here.")
        self._put_path(what, str(path))

    def _put_path(self, what: str, path: Optional[str]) -> None:
        if what in ART_PARTS:
            art = self._choices.settings.get(ART)
            art = {**(art if isinstance(art, dict) else {}), what: path}
            self._choices.save({ART: {part: place for part, place in art.items() if place} or None})
        else:
            self._choices.save({what: path})

    def defaults(self) -> list[dict]:
        """Every choice shown here as in a new program. Looks, pins, the sounds' offsets on the Levels page, TONE3000's
        key and the Floor stay."""
        page, levels = self._page, self._page.prefs({})["levels"]
        offsets = page.prefs(self._choices.settings)["levels"]["offsets"]
        self._choices.save({page.LAYOUT: None, page.DRAWER_WIDTH: None, page.SCENE_PIN: None, NUMBERING: None, BLOCK_NAMES: None,
                            IR_CHANNEL: None, LIVE_LOOK: None, ART: None, DEVELOPER_FILE: None, TOOLS: None})
        messages = self._choices.keep("prefs", {"levels": {**levels, "offsets": offsets}}) or []
        self._gear(module("nam_catalog").GEAR_CHOICES[0])
        return [*messages, self._choices.options()]


def _place(path: Any, there: Callable[[Path], bool]) -> dict:
    path = path if isinstance(path, str) and path else None
    return {"path": path, "there": path is not None and there(Path(path))}


def _has_pictures(folder: Path) -> bool:
    try:
        return any(file.suffix.lower() in PICTURES for file in folder.iterdir())
    except OSError:
        return False
