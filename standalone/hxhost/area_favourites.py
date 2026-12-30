"""The favourites, of the command page and of the Workbench's model list: the list, a favourite used on the selected block or put into
an empty place, saved from a block, renamed, deleted, moved, copied, exported and imported. Favourites are storage: the page names each
one as the player saw it, and nothing is written when that number holds another name by now. Each write is read back.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Sized
from pathlib import Path
from typing import Any, Optional

from . import favfile
from .area import Area
from .area_clip import ENGINE, NOT_THERE, ClipArea
from .area_edit import NO_PLACE
from .dspload import FULL
from .edits import Clip
from .edits_clip import Copied
from .errors import FloorError, LinkLost, OtherPreset, in_words
from .floorbackup import write_file
from .floorjobs import FloorJobs, JobBusy
from .hxfiles import FileProblem, file_name, unused
from .kept import Kept
from .preset import block_of, lane_place, node_of
from .protocol import K
from .view import SessionView

log = logging.getLogger(__name__)

PAGES = "command", "workbench"
SORTS, SORT = ("device", "category", "name"), "favouritesBy"        # how the pages show the list; the choice kept on this PC
NOTES = 4                                               # said one by one after an import
NOT_THIS = "That does not fit here. Nothing was changed."
CHANGED = "The favourites have changed meanwhile. Nothing was changed."
BAD_NAME = "A name has 1 to 16 letters, digits and signs, and no space at its end."
NOT_TAKEN = "The Floor did not take this change. Look at the favourites before you go on."
NO_BLOCK = "Select a block first."
NOT_EMPTY = "That place is not empty any more. Nothing was changed."
NOT_KNOWN = "The editor does not know this favourite's model. Use it on a block instead."
NOT_FULL = "A NAM A2 Full cannot be put here as a favourite. Add the block first, then use the favourite on it."
NO_SWITCH = "The footswitch kept with this favourite was not taken along: use it on a block for that."
NOT_SELECTED = "Another block is selected by now. Nothing was changed."
OTHER_BLOCK = "Another block or preset is selected by now. Nothing was saved."
NO_COPY = "The favourite that is there could not be copied to this PC, so nothing was written."
DONE_BY_HALF = "{done} of {asked} favourites deleted. The Floor did not take the next one: the others are still there."
LIST_CHANGED = "{done} of {asked} favourites deleted, then the list changed at the Floor. Look at the favourites before you go on."
TOO_MANY = "A Floor holds {} favourites. It has {}, and these are {} more: nothing was added."
LOST_MEANWHILE = "The Floor stopped answering while favourites were deleted: at least {done} of {asked} are gone. Look at the list."
_READ = "favourites read"


class Refused(Exception):
    """Why nothing (more) is done, in words for the player."""


class FavouritesArea(Area):
    """clip: puts a block into the chain. choices: choices.Choices. kept: for copies of the favourites that are replaced; without it none is."""

    def __init__(self, jobs: FloorJobs, catalog: Any, clip: ClipArea, choices: Any, kept: Optional[Kept] = None):
        super().__init__()
        self._kept = kept
        self._jobs, self._catalog, self._clip, self._choices = jobs, catalog, clip, choices
        self.asks = {"fav": self._asked}
        self.chooses = {"exportFavourites": lambda value: self._file(self._export, value),
                        "exportFavourite": lambda value: self._file(self._export_one, value, value.get("picked")),
                        "favExport": lambda value: self._file(self._export_picked, value, value.get("picked")),
                        "importFavourites": lambda value: self._file(self._import, value),
                        "dragFav": self._drag}
        self._list: Optional[list] = None               # None: no page has asked for it yet
        self._copied: Optional[tuple] = None            # (name, favourite)
        self._block: Optional[dict] = None
        self._place: Optional[dict] = None              # the empty place that is selected at the Floor
        self._irs: list = []
        self._connected = False
        self._parts: list = []                          # of a deletion that comes in several messages
        self._owed = ""                                 # a word that waits for a list that can be read

    # -- what the pages get
    def attached(self) -> None:
        self.session.watch_favourites(self._read_soon)

    def first(self, page: str) -> list[dict]:
        return [self._message()] if page in PAGES and self._list is not None else []

    def state(self, view: SessionView) -> dict:
        if view.connected and not self._connected:
            self._read_soon()
        self._connected = view.connected
        return {"canFavourites": True}                  # (the pages offer them among the models)

    def seen(self, view: SessionView) -> None:
        now = self._selected(view), _empty(view), _irs(view)
        if now != (self._block, self._place, self._irs):
            self._block, self._place, self._irs = now
            if self._list is not None:
                self._show()

    def _show(self) -> None:
        for page in PAGES:
            self.post(self._message(), page)

    def _selected(self, view: SessionView) -> Optional[dict]:
        if view.preset is None or view.selected is None:
            return None
        block = next((b for b in view.preset.blocks() if b.grid == view.selected), None)
        return {"grid": block.grid, "name": self._model(block.model)[0], "load": view.undo.loads} if block else None

    def _model(self, number: int) -> tuple[str, str]:
        model = self._catalog.get(number)
        return (model.name, model.category) if model else (f"Model {number}", "")

    def _message(self) -> dict:
        return {"type": "favourites",
                "favourites": {"list": self._list, "block": self._block, "place": self._place, "irs": self._irs, "by": self._by(),
                               "copied": self._copied[0] if self._copied else None}}

    def _by(self) -> str:
        by = self._choices.settings.get(SORT)
        return by if by in SORTS else SORTS[0]

    def _sort(self, value: dict) -> None:
        if value.get("by") in SORTS:
            self._choices.put({SORT: value["by"]})
            if self._list is not None:
                self._show()

    def _read_soon(self) -> None:
        if self._list is not None:
            self.session.ask(self._read, merge=_READ)

    def _read(self) -> None:
        found = []
        for entry in self.session.client.favourites():
            number = entry.raw.get(K.FAVOURITE_MODEL)
            (model, category), known = self._model(number), self._catalog.get(number)
            found.append({"number": entry.index, "name": entry.name, "model": model, "category": category,
                          "symbol": known.base if known else "", "form": "stereo" if known and known.stereo and "stereo" in self._catalog.forms.get(known.base, ()) else ""})
        self._list = found
        view = self.session.view
        self._block, self._place, self._irs = self._selected(view), _empty(view), _irs(view)
        self._show()
        if self._owed:
            self.say(self._owed)
            self._owed = ""

    # -- requests
    def _asked(self, value: Any) -> None:
        what = value.get("what") if isinstance(value, dict) else None
        if what == "sort":
            self._sort(value)
            return
        do = {"read": lambda _: None, "use": self._use, "add": self._add, "save": self._save, "rename": self._rename, "delete": self._delete,
              "move": self._move, "copy": self._copy, "paste": self._paste}.get(what)
        if do is None:
            self.say(NOT_THIS)
            return
        if what == "delete" and isinstance(value.get("several"), list):
            parts, self._parts = [*self._parts, *value["several"]], []
            if value.get("more") is True:
                self._parts = parts
                return
            value = {**value, "several": parts}
        self._parts = []
        self._run(lambda: do(value))

    def _run(self, do: Callable[[], None]) -> None:
        """do with the Floor to itself; then the list anew, whatever came of it."""
        try:
            with self._jobs.turn():
                try:
                    do()
                finally:
                    if self.session.view.connected:
                        self._read()
        except (Refused, JobBusy, FileProblem) as refused:
            self.say(str(refused))

    def _names(self) -> list[str]:
        return [entry.name for entry in self.session.client.favourites()]

    def _meant(self, value: dict) -> int:
        """The number asked about, when it still has the name the player saw."""
        return self._meant_in(value)[0]

    def _meant_in(self, value: dict) -> tuple[int, list]:
        """_meant, and the names of all."""
        number, names = value.get("number"), self._names()
        if type(number) is not int or not 0 <= number < len(names) or names[number] != value.get("name"):
            raise Refused(CHANGED)
        return number, names

    def _good(self, name: Any) -> str:
        if not (isinstance(name, str) and len(name) <= favfile.LONGEST and self.rules.PRESET_NAME.fullmatch(name)
                and name == name.strip()):
            raise Refused(BAD_NAME)
        return name

    def _expect(self, names: list, why: str = NOT_TAKEN) -> None:
        """Read back: the list is this now."""
        if self._names() != names:
            raise Refused(why)

    def _still_so(self, names: list, why: str = CHANGED) -> Callable[[], None]:
        """The check of a write by number: the list is as it was seen."""
        names = list(names)
        return lambda: self._expect(names, why)

    def _keep(self, number: int, name: str) -> None:
        """A copy of the favourite that is about to be replaced, on this PC."""
        data = favfile.write_one(favfile.entry(name, self.session.client.read_favourite(number), self._catalog))
        try:
            if self._kept is None:
                raise OSError("no folder for the copies")
            self._kept.keep_favourite(number, name, data)
        except OSError as error:
            log.error("no copy of a favourite: %s", error)
            raise Refused(NO_COPY) from None

    def _chosen_block(self) -> int:
        block = self._selected(self.session.view)
        if block is None:
            raise Refused(NO_BLOCK)
        return block["grid"]

    def _use(self, value: dict) -> None:
        """"at": the block the page showed selected, where it says so."""
        number, grid, at = self._meant(value), self._chosen_block(), value.get("at")
        if at is not None:
            asked = self.rules._block(at)
            if not asked or self.shown.target(self.session.view, asked["dsp"], asked["id"])[0] != grid:
                raise Refused(NOT_SELECTED)
        self.session.use_favourite(grid, number, lambda: self._meant(value))

    def _add(self, value: dict) -> None:
        """Into the empty place, or between two blocks ("insert"), that "at" says; with its own values and bypass, as a block is pasted:
        the Floor's own command was only seen on a block. One step of undo."""
        number, found = self._meant(value), self._clip.picked(value.get("at"))
        if not found:
            raise Refused(NO_PLACE if found is None else NOT_THERE)
        grid, room = found
        if not room and self.session.view.preset.element(grid).type != "empty":
            raise Refused(NOT_EMPTY)
        held = self.session.client.read_favourite(number)
        element = favfile.element(held)
        block = block_of(element)
        model = block and self.shown.models.get(block.model)
        if not model:
            raise Refused(NOT_KNOWN)
        if model.base in (FULL, ENGINE):                # (the Floor makes the engine only by its own command)
            raise Refused(NOT_FULL)
        self.session.here()                             # (the reading may have waited)
        self._clip.put((block.model, Copied(Clip(node_of(element), block.enabled), ())), found)
        if any(held.get(key) is not None for key in favfile.SWITCH):
            self.say(NO_SWITCH)

    def _target(self, value: dict) -> tuple[int, bool, list]:
        """(number, insert, names now) of a save or a paste: at the end, before a favourite, or in its place."""
        names, number, replace = self._names(), value.get("number"), value.get("replace") is True
        if number is None:
            return len(names), True, names
        if type(number) is not int or not 0 <= number < len(names) or names[number] != value.get("over"):
            raise Refused(CHANGED)
        return number, not replace, names

    def _save(self, value: dict) -> None:
        name, grid = self._good(value.get("new")), self._chosen_block()
        if "block" in value and value["block"] != self._selected(self.session.view):
            raise Refused(OTHER_BLOCK)
        if why := self.session.no_save():
            raise Refused(why)
        number, insert, names = self._target(value)
        if not insert:
            self._keep(number, names[number])
        same = self._still_so(names)

        def still() -> None:
            same()
            self.session.here()
        try:
            self.session.client.save_favourite(grid, number, name, insert, still)
        except OtherPreset:
            raise Refused(OTHER_BLOCK) from None
        self.session.read_again()                       # (the Floor notes in the block which favourite it is)
        names[number:number + (0 if insert else 1)] = [name]
        self._expect(names)

    def _rename(self, value: dict) -> None:
        name, (number, names) = self._good(value.get("new")), self._meant_in(value)
        self.session.client.rename_favourite(number, name, self._still_so(names))
        names[number] = name
        self._expect(names)

    def _delete(self, value: dict) -> None:
        if "several" in value:
            self._delete_several(value["several"])
            return
        number, names = self._meant_in(value)
        self.session.client.delete_favourite(number, self._still_so(names))
        del names[number]
        self._expect(names)

    def _delete_several(self, several: Any) -> None:
        """[[number, name], ...] as the player saw them: none is deleted unless every one is still there. From the last to the
        first, so that no number moves before its turn; the list read back after each says whether it is gone."""
        asked, names = self._still(several), self._names()
        for done, (number, _) in enumerate(reversed(asked)):
            count = {"done": done, "asked": len(asked)}
            try:
                try:
                    self.session.client.delete_favourite(number, self._still_so(names, LIST_CHANGED.format(**count) if done else CHANGED))
                except LinkLost:
                    raise
                except FloorError as error:             # (it may have been done all the same: the list tells)
                    log.warning("a favourite was not deleted: %s", error)
                before, now = list(names), self._names()
            except FloorError:                          # (said with the next list that can be read)
                self._owed = LOST_MEANWHILE.format(**count)
                return
            del names[number]
            if now != names:
                raise Refused((DONE_BY_HALF if now == before else LIST_CHANGED).format(**count))
        self.say(f"{_count(asked)} deleted.")

    def _move(self, value: dict) -> None:
        """A copy at the new place first; the old one goes only when the copy and it have been read back."""
        (number, names), by = self._meant_in(value), value.get("by")
        if by not in (-1, 1) or not 0 <= number + by < len(names):
            raise Refused(NOT_THIS)
        client = self.session.client
        held = client.read_favourite(number)
        copy, old = (number - 1, number + 1) if by < 0 else (number + 2, number)
        self._put(copy, names[number], held, True, names)
        if not favfile.same(client.read_favourite(old), held):
            raise Refused(NOT_TAKEN)
        names.insert(copy, names[number])
        client.delete_favourite(old, self._still_so(names, NOT_TAKEN))
        del names[old]
        self._expect(names)

    def _put(self, number: int, name: str, held: dict, insert: bool, names: list, changed: str = CHANGED) -> None:
        """WRITES STORAGE, and reads it back. changed: said when the list is not `names` any more."""
        client = self.session.client
        client.write_favourite(number, name, held, insert, self._still_so(names, changed))
        after = list(names)
        after[number:number + (0 if insert else 1)] = [name]
        self._expect(after)
        if not favfile.same(client.read_favourite(number), held):
            raise Refused(NOT_TAKEN)

    def _copy(self, value: dict) -> None:
        number = self._meant(value)
        self._copied = (value["name"], self.session.client.read_favourite(number))

    def _paste(self, value: dict) -> None:
        if self._copied is None:
            raise Refused(NOT_THIS)
        number, insert, names = self._target(value)
        if not insert:
            self._keep(number, names[number])
        self._put(number, self._copied[0], self._copied[1], insert, names)

    # -- files
    def _file(self, do: Callable, value: dict, *more: Any) -> None:
        paths = [Path(path) for path in value.get("paths") or () if isinstance(path, str) and path]
        if paths:
            self.session.ask(lambda: self._run(lambda: do(paths, *more)))

    def _drag(self, value: dict) -> None:
        """Favourites as files for a drag out of the window: {id, paths: [a file or a folder of ours], picked}. `dragMade` when it
        is over. The list is not read anew: nothing of it changes."""
        paths = [Path(path) for path in value.get("paths") or () if isinstance(path, str) and path]
        if not paths:
            return

        def work() -> None:
            try:
                with self._jobs.turn():
                    still = self._still(value.get("picked"))
                    for number, name in still:
                        path = unused(paths[0], file_name(name, "Favourite"), ".fav") if paths[0].is_dir() else paths[0]
                        self._write_one(path, number, name)
            except (Refused, JobBusy, FileProblem) as refused:
                self.say(str(refused))
            finally:
                self.send({"type": "dragMade", "id": value.get("id")})
        self.session.ask(work)

    def _export(self, paths: list[Path]) -> None:
        """All of them, in one file of our own."""
        client = self.session.client
        held = [(entry.name, client.read_favourite(entry.index)) for entry in client.favourites()]
        _written(paths[0], favfile.write(held))
        self.say(f"{_count(held)} exported.")

    def _export_one(self, paths: list[Path], picked: Any) -> None:
        for number, name in self._still(picked)[:1]:
            self._write_one(paths[0], number, name)
            self.say(f"Exported to {paths[0].name}")

    def _export_picked(self, paths: list[Path], picked: Any) -> None:
        """Each into a file of its own, in a folder; no file that is there is replaced."""
        still = self._still(picked)
        for number, name in still:
            self._write_one(unused(paths[0], file_name(name, "Favourite"), ".fav"), number, name)
        self.say(f"{_count(still)} exported to the folder {paths[0].name}.")

    def _write_one(self, path: Path, number: int, name: str) -> None:
        _written(path, favfile.write_one(favfile.entry(name, self.session.client.read_favourite(number), self._catalog)))

    def _still(self, picked: Any) -> list[tuple[int, str]]:
        """[[number, name], ...] as the player saw them, by number; Refused unless every one is still there."""
        names = self._names()
        try:
            asked = {number: name for number, name in picked if type(number) is int}
        except (TypeError, ValueError):
            asked = {}
        if not asked or len(asked) != len(picked) or any(not 0 <= n < len(names) or names[n] != name for n, name in asked.items()):
            raise Refused(CHANGED)
        return sorted(asked.items())

    def _import(self, paths: list[Path]) -> None:
        """Adds the files' favourites at the end; none that is there is touched. What the Floor cannot have is left out, and told."""
        found, notes = [], []
        for path in paths:
            try:
                found += self._good_ones(favfile.read(path.read_bytes(), self._catalog))
            except (OSError, FileProblem) as error:
                notes.append(f"{path.name}: {in_words(error)}.")
        good = [one for one in found if one.favourite]
        names = self._names()
        if len(names) + len(good) > favfile.MOST:
            raise Refused(TOO_MANY.format(favfile.MOST, len(names), len(good)))
        notes += [f"\u201c{one.name}\u201d{' is left out' * bool(one.why)}: {one.why or one.note}." for one in found if one.why or one.note]
        for count, one in enumerate(good):
            names = self._names()
            self._put(len(names), one.name, one.favourite, True, names, NOT_TAKEN if count else CHANGED)
        self.say(" ".join([f"{_count(good)} added at the end." if good else "Nothing was added.", *notes[:NOTES],
                           *([f"And {len(notes) - NOTES} more like these."] if len(notes) > NOTES else [])]))

    def _good_ones(self, found: list) -> list:
        """found, when each name is one the Floor can have."""
        if not found:
            raise FileProblem(favfile.NOT_OURS)
        for one in found:                               # (all of them, before the first is written)
            try:
                self._good(one.name)
            except Refused as refused:
                raise Refused(f"\u201c{one.name[:40]}\u201d in the file: {refused} Nothing was added.") from None
        return found


def _written(path: Path, data: bytes) -> None:
    try:
        write_file(path, data)
    except OSError as error:
        raise Refused(f"The file could not be written: {in_words(error)}.") from None


def _count(held: Sized) -> str:
    return "1 favourite" if len(held) == 1 else f"{len(held)} favourites"


def _empty(view: SessionView) -> Optional[dict]:
    grid = view.selected
    if view.preset is None or grid is None or lane_place(grid)[1] is None or view.preset.element(grid).type != "empty":
        return None
    dsp, lane, place = lane_place(grid)
    return {"dsp": dsp, "lane": lane, "place": place}


def _irs(view: SessionView) -> list:
    """The IR slots in use, counted from 1 as the pages count."""
    return [{"slot": entry.index + 1, "name": entry.name} for entry in view.irs]
