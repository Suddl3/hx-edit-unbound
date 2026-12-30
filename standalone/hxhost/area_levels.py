"""`levels`: the Level page (its work is the editor's own src/nam_level_flow.py, on leveldesk.py) and the versions of a capture in
the library's page (versions.py). One line of status for both, as the pages have it."""
from __future__ import annotations

import json
import logging
import shutil
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from .area import Area
from .editor import module
from .errors import in_words
from .leveldesk import UNSAVED, LevelDesk, LevelRefused
from .newest import Newest
from .placeword import place_word, renumbered
from .players import nam_at
from .presetstore import spoken
from .versions import Versions
from .work import Work

log = logging.getLogger(__name__)
NOT_HERE = "Not in this editor: put a capture on the Floor from its own row, and clear an IR slot on the page Floor slots."
SCAN_FIRST = "Choose a standard, then Scan."              # (LevelFlow's word at the opening)
NO_MEASURING = ("Measuring levels and recording your guitar work only on Windows for now. You can set the Level of an output yourself, on its "
                "block. To hear the versions of a capture, put NAM's v3 input file in Downloads.")
MOVED_ON = "A different preset is loaded now; nothing was changed."
REST = "The presets it has not come to stay as they are."
RUNNING = {"levelScan": ("Presets are being measured.", "The sound of the Floor is put back first."),       # (asked about at a close)
           "levelGuitar": ("Your guitar is being measured.", "The sound of the Floor is put back first."),
           "levelApply": ("Levels are being changed in your presets.", REST), "levelUndo": ("Level changes are being taken back.", REST)}
LOST = "The connection to the Floor was lost while the Level of preset {} was changed. {} Scan it again before you change its Level."
CLOSING = 1.0                                           # s for a scan to put the routing back when the program ends


class LevelsArea(Area):
    """library: a nam_library.Library. firmware(): what the Floor said of itself, or None. flow: further arguments of LevelFlow, and
    versions: of Versions (our settings; stand-ins for sound and processes, in tests). put: a captureput.CapturePut.
    damaged(setlist, number): whether what is stored there is no whole preset. system: src/nam_level_measure.py knows only Windows' sound."""

    def __init__(self, library: Any, firmware: Callable[[], Any], flow: Optional[dict] = None, versions: Optional[dict] = None,
                 work: Optional[Work] = None, put: Any = None, damaged: Callable[[int, int], bool] = lambda setlist, number: False,
                 system: str = sys.platform):
        super().__init__()
        self.own = {"levels": lambda page, value: self._later(self._asked, value)}
        self._library, self._text, self._page, self._work = library, "", "", work or Work()
        self._damaged = damaged
        self._measures = system == "win32"
        self._useful = False                            # where nothing can be measured: the page has something to undo or to delete
        self._line = ThreadPoolExecutor(1, "levels")
        self._show = Newest(self._draw)                 # (the session, a preview and a scan each tell from a thread of their own)
        self._versions = Versions(library, firmware, self._say, self._later, **{"work": self._work, "show": self._show, "records": self._measures,
                                                                                   **(versions or {})})
        self._put, self._can_put = put, {}
        if put:
            put.say = self._say
        self._desk = LevelDesk(lambda: self.session, lambda: self.shown)
        self._flow_with = {"load_preset": self._desk.load, **(flow or {})}
        self._flow: Any = None
        self._flow_said: Optional[tuple] = None         # LevelFlow's own words, as last heard
        self._connected = False
        self._names: Optional[tuple] = None             # the setlist's names the page was last given
        self._looking = False                           # whether the refusal is still true is about to be asked
        self._rows: list = []                           # the measurements as they were before an Apply or Undo
        self._away = False                              # the connection was lost since then
        self._cut: Optional[dict] = None                # the change it was lost in (LevelDesk.half), still to be told
        self._block: tuple = (None, None)               # the selected NAM block and its number: the library marks that version

    def attached(self) -> None:
        self.session.hooks.no_save.append(self._desk.no_save)

    def seen(self, view: Any) -> None:
        """A page that is open and a Floor that comes or goes, or another block or number selected."""
        block = nam_at(view.preset, view.selected) if view.connected else (None, None)
        if block != self._block:
            self._block = block
            self._show()
        if self._text == UNSAVED and not self._looking and view.connected and view.preset is not None and self._desk.moved_on():
            self._looking = True
            self._later(self._look_again)
        if self._flow and view.connected and view.names != self._names:     # (another setlist's come some seconds after the load)
            self._names = view.names
            self._flow._update(presets=[[n, name] for n, name in enumerate(view.names or ())])
        if view.connected != self._connected:
            self._connected = view.connected
            self._away = self._away or not view.connected
            if view.connected:
                self._later(*(self._open, self._page) if self._page else (self._put_right,))

    def _look_again(self) -> None:
        """The refusal goes with the changes it was for."""
        self._looking = False
        try:
            gone = self._text == UNSAVED and not self._desk.still_unsaved()
        except LevelRefused as error:                   # (the Floor is not there, or busy: another view comes)
            log.info("levels: %s", error)
            return
        if gone:
            self._say("")

    def looked(self) -> None:
        """The Floor came or went, or its store was read: what can be put on a block now is said anew."""
        if self._put and self._put.status() != self._can_put:
            self._show()

    def close(self) -> None:
        self._versions.close()
        if self._flow:
            self._flow.close(wait=CLOSING)
        self._line.shutdown(wait=False, cancel_futures=True)

    def _later(self, do: Callable[..., None], *given: Any) -> None:
        def run() -> None:
            try:
                do(*given)
            except LevelRefused as error:
                self._say(str(error))
            except Exception as error:                  # (LevelFlow's and the desk's words are for the player)
                log.warning("levels: %s", error, exc_info=True)
                self._say(renumbered(in_words(error)))
        try:
            self._line.submit(run)
        except RuntimeError:                            # the program ends
            pass

    # -- from the page
    def _asked(self, value: Any) -> None:
        value = value if isinstance(value, dict) else {}
        do, argument = value.get("do"), value.get("arg")
        if do == "open":
            self._open("level" if value.get("page") == "level" else "library")
        elif do == "close":
            self._leave()
        elif str(do).startswith("level"):
            self._level(do, argument)
        elif do in self._versions.orders:
            self._versions.orders[do]()
        elif asked := module("workbench").checked_floor(value, self._library.entries()):
            do, _, rest = asked.partition(":")
            if do in self._versions.asks:
                self._versions.asks[do](*rest.split(":"))
            elif self._put and do in self._put.asks:
                self._put.asks[do](*rest.split(":"))
            elif do != "end":
                self._say(NOT_HERE)

    def _open(self, page: str) -> None:
        if page != "level" and self._flow:
            self._leave()
        elif page == "level" and self._put:
            self._put.leave()
        self._page = page
        if page == "level":
            self._flow = self._flow or self._new_flow()
            self._text = ""
            self._names = self.session.view.names
            self._flow.open([[n, name] for n, name in enumerate(self._names or ())])
            self._tell_cut()
        self._show()

    def _new_flow(self) -> Any:
        return module("nam_level_flow").LevelFlow(self._desk, self._changed, di=None, **self._flow_with)

    def _put_right(self) -> None:
        """A scan that a crash or a pulled cable cut short leaves the guitar on USB, so silent: put back though no page is open."""
        levels = module("nam_level")
        if not self._page and levels.interrupted(self._flow_with.get("restore_file", levels.INTERRUPTED)):
            if note := self._new_flow().recover():
                self.say(note.strip())
        self._tell_cut()

    def _leave(self) -> None:
        """Closing the page stops a scan or an Apply; its thread puts the presets back."""
        self._page, flow, self._flow, self._useful = "", self._flow, None, False
        if flow:
            flow.close()
            self._stopped(flow)
        if self._put:
            self._put.leave()

    def _level(self, do: str, argument: Any) -> None:
        flow = self._flow
        if flow is None:
            return
        if do in ("levelScan", "levelGuitar") and not self._measures:
            raise LevelRefused(NO_MEASURING)
        if do == "levelScan":
            asked = json.loads(argument)
            signal = asked.get("signal")
            presets = asked.get("presets") or []
            if whole := self._whole(presets):
                presets = whole
            elif presets:
                return
            self._desk.end()
            flow.scan(presets, asked.get("snapshots") or "all", str(signal)[:40] if signal else None)
        elif do == "levelApply":
            asked = json.loads(argument)
            target = asked.get("target") if isinstance(asked.get("target"), dict) else {}
            value = target.get("value")
            if type(here := asked.get("here")) is int and not (self.session.view.place and self.session.view.place.number == here):
                raise LevelRefused(MOVED_ON)            # (the page asked nothing: it was to change the loaded preset only, and store none)
            changes = {int(preset): {int(n): float(dB) for n, dB in snapshots.items()} for preset, snapshots in asked["changes"].items()}
            self._several([n for n, trims in changes.items() if any(round(dB, 1) for dB in trims.values())], False)
            flow.apply(changes, {"value": float(value) if isinstance(value, (int, float)) else None, "metric": "peak" if target.get("metric") == "peak" else "lufs"})
        elif do == "levelUndo":
            levels = module("nam_level")
            last = levels.load_records(self._flow_with.get("records_file", levels.RECORDS)) or {}
            self._several([entry["preset"]["preset"] for entry in last.get("presets", ()) if entry.get("saved")], True, bool(last.get("saved")))
            flow.undo()
        elif do == "levelGuitar":
            self._desk.end()
            flow.measure_guitar(10.0, str(argument or "")[:40])
        elif do == "levelGuitarRemove":
            flow.remove_guitar(str(argument)[:40])
        elif do == "levelCancel":
            flow.cancel()
        if do in RUNNING:
            self._work.follow(lambda: flow.busy, *RUNNING[do], flow.cancel)

    def _several(self, presets: list, back: bool, saved: bool = True) -> None:
        """Before an Apply or its Undo: whether it loads and stores presets, for which the loaded one must have no unsaved changes."""
        flow, place = self._flow, self.session.view.place
        if flow.busy:                                   # (it says so)
            return
        if saved and presets and (back or not place or presets != [place.number]):
            self._desk.begin(len(presets), back, lambda: flow.busy)
        else:
            self._desk.end()
        self._rows, self._away, self._cut, self._desk.half = flow.view()["rows"], False, None, None

    def _whole(self, presets: list) -> list:
        """Without the damaged ones, which are named: a scan loads each preset."""
        view = self.session.view
        here = view.place.setlist if view.place else 0
        bad = [n for n in presets if type(n) is int and not (view.place and n == view.place.number) and self._damaged(here, n)]
        if bad:
            self.say(f"Not measured, because damaged: {spoken([(here, n) for n in bad], view.setlists)}.")
        return [n for n in presets if n not in bad]

    # -- to the page
    def _say(self, text: str) -> None:
        self._text = text
        self._show()

    def _changed(self) -> None:
        """What was said stays until LevelFlow says something itself: it also tells which preset and snapshot are on now."""
        view = self._flow.view() if self._flow else {}
        said = tuple(view.get(key) for key in ("running", "message", "error"))
        if said != self._flow_said:
            self._flow_said, self._text = said, ""
        self._stopped(self._flow)
        self._show()

    def _stopped(self, flow: Any) -> None:
        """An Apply or Undo that stopped after a change and before its row in the table says so: what was measured of that preset goes, or
        the same change would be made again."""
        half = self._desk.half
        if not flow or not half or (view := flow.view())["running"]:
            return
        self._desk.half, number = None, half["preset"]["preset"]
        if not view["error"] or [row for row in view["rows"] if row["preset"] == number] != [row for row in self._rows if row["preset"] == number]:
            return
        if self._away or not self.session.client.connected:
            self._cut = half
            self._later(self._tell_cut)
        flow._update(rows=[row for row in view["rows"] if row["preset"] != number])

    def _tell_cut(self) -> None:
        """As soon as the Floor is there: what became of the change the connection was lost in."""
        half, self._cut = self._cut, None
        if not half:
            return
        try:
            found = self._desk("levelFound", half=half)
        except LevelRefused:                            # (not there yet)
            self._cut = half
            return
        if found["stored"] and not half["back"]:
            self._saved_after_all(half["preset"])
        level = "old" if half["back"] else "new"
        words = LOST.format(place_word(half["preset"]["preset"]), f"Its {level} Level is saved." if found["stored"] else
                            f"Its {level} Level is in it, not saved." if found["loaded"] else "The change is not in it.")
        if self._flow:
            self._flow._update(message=words, error=None)
        else:
            self.say(words)

    def _saved_after_all(self, place: dict) -> None:
        """The Floor stored it, though its answer did not come: Undo puts this preset back too."""
        levels = module("nam_level")
        file = self._flow_with.get("records_file", levels.RECORDS)
        records = levels.load_records(file) or {}
        entry = next((e for e in records.get("presets", ()) if all((e.get("preset") or {}).get(k) == place[k] for k in ("setlist", "preset"))), None)
        if entry and records.get("saved") and not entry.get("saved"):
            entry["saved"] = True
            levels.save_records(records, file)

    def _draw(self) -> None:
        if not self._page:
            return
        flow, self._can_put = self._flow, self._put.status() if self._put else {}
        level = flow.view() if flow else None
        if level:
            level.update({key: renumbered(level[key]) for key in ("progress", "message", "error") if level[key]})
            level["stops"] = True                       # (the page's Cancel is there for an Apply and an Undo too)
        if level and not self._measures:                # (without a level the page is only the text)
            level["message"] = level["message"].replace(SCAN_FIRST, NO_MEASURING)
            self._useful = self._useful or bool(level["undo"] or level["guitars"])
        text = self._text or (level["message"] if level and not level["running"] and self._page == "level" else "")
        busy = self._versions.busy or bool(level and level["running"]) or self._can_put.get("busy", False)
        self.post({"type": "session", "kind": "status", "data": {
            "text": text, "level": level if self._measures or self._useful else None, "can_level": True,
            "levelPage": self._page == "level", "navigation": True, "can_install": False, "can_audition": False, "trial": None,
            "free_slots": [], "replace": [], "installed": None, **self._can_put, "busy": busy,
            "block_model": self._block[0], "block_slot": self._block[1], **self._versions.view()}}, "workbench")


def bring_guitars(source: Path, folder: Path) -> None:
    """HX Edit Unbound's recorded guitars, copied once: a recording removed here stays there."""
    levels = module("nam_level")
    if levels.GUITARS_FILE.exists():
        return
    found = levels.load_guitars(source / levels.GUITARS_FILE.name, source / levels.GUITAR_FILE.name)
    takes = folder / "level-guitars"
    for guitar in found["guitars"]:
        takes.mkdir(parents=True, exist_ok=True)
        guitar["file"] = shutil.copy2(guitar["file"], takes / Path(guitar["file"]).name)
    if found["guitars"]:
        levels.save_guitars({**found, "guitars": [{**g, "file": str(g["file"])} for g in found["guitars"]]})
