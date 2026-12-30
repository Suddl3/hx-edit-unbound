"""HX Edit's files in the app's menu: presets, a setlist, all setlists and a whole backup, out of the Floor and back (CONTRACT.md 1).

One job at a time, beside the session. Nothing that is stored on the Floor is replaced before the app's own dialog has named the
places and the user has said yes; each place is read back. A job stops between two places when asked, or when the link goes."""
from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from . import favfile, geq, hxbackup, hxfiles, irfile, restore
from .area import Area
from .errors import FloorError, LinkLost, in_words
from .floorbackup import FloorReader, Stopped, Taken, save_backup, try_place, write_file
from .floorfacts import FloorFacts
from .floorjobs import FloorJobs, JobBusy
from .floornames import floor_name
from .area_places import KEPT, NO_COPY, place_of
from .hxfiles import FilePreset, FileProblem, FileSetlist, file_name, unused
from .kept import Kept
from .placeword import place_word
from .preset import PresetError
from .presetstore import LONGEST_NAME, WAIT, Held, PresetStore, Spot, damaged, ranges, spoken, where
from .protocol import PRESETS_PER_SETLIST
from .userdefaults import UserDefaults
from .whole import write_new

log = logging.getLogger(__name__)

BUSY = "Another file job is still running."
JOURNAL = "restore.json"
NAMED = 24                                                  # places a question names one by one; all others by their numbers
CANCEL = "Cancel"
POD_GO = ".pgp"
CONTINUE = "File > Continue the Stopped Restore"
REST = "The others were not written."
OTHER = "Another {} was loaded while you chose the file. Nothing was exported."


class FilesArea(Area):
    """catalog: catalog.Catalog, as it is now. data: our folder. kept: for copies of what an import replaces. stored(): the Floor's stored presets are others now.
    defaults: the user defaults of models, which a backup holds too."""

    def __init__(self, jobs: FloorJobs, catalog: Any, facts: FloorFacts, data: Path, kept: Kept,
                 stored: Callable[[], None] = lambda: None, defaults: Optional[UserDefaults] = None):
        super().__init__()
        self._jobs, self._catalog, self._facts, self._data, self._kept, self._stored = jobs, catalog, facts, Path(data), kept, stored
        self._defaults = defaults
        self._store = PresetStore(lambda: self.session.client, jobs, catalog)
        self._running, self._telling = threading.Lock(), threading.Lock()
        self._stop = threading.Event()
        self._question: Optional[str] = None
        self._answered = threading.Event()
        self._answer: Any = None
        self.own = {"filesStop": lambda page, value: self._stop.set(),
                    "restoreContinue": lambda page, value: self._start(self._continue)}
        self.chooses = {kind: self._with_paths(do) for kind, do in {
            "exportBundle": self._export_bundle, "backup": self._back_up, "importSetlist": self._import_setlist,
            "importBundle": self._import_bundle, "extractBackup": self._extract, "restoreBackup": self._restore}.items()}
        self.chooses.update({"exportPreset": self._with_paths(self._export_preset, "seen"), "exportSetlist": self._with_paths(self._export_setlist, "seen"),
                             "importPresets": self._with_paths(self._import_presets, "to"),
                             **dict.fromkeys(("exportStored", "exportSeveral"), self._with_paths(self._export_stored, "places"))})
        self.chooses["answer"] = self._hear
        self.chooses["dragPreset"] = self._drag

    def attached(self) -> None:
        self._tell_menu()

    def _tell_menu(self) -> None:
        """What the File menu can do now (CONTRACT.md 2, files)."""
        with self._telling:                                 # (looked at and sent as one: the last line sent is what is so)
            self.send({"type": "files", "running": self._running.locked(), "stopped": restore.Journal.load(self._note) is not None})

    def close(self) -> None:
        self._stop.set()
        if self._running.acquire(timeout=1.5):              # (the place that is being written is finished)
            self._running.release()

    # -- jobs
    def _with_paths(self, do: Callable[..., None], *more: str) -> Callable[[dict], None]:
        """more: what else of the value it takes, by name."""
        def chosen(value: dict) -> None:
            paths = [Path(path) for path in value.get("paths") or () if isinstance(path, str) and path]
            if paths:
                self._start(do, paths, *(value.get(name) for name in more))
        return chosen

    def _drag(self, value: dict) -> None:
        """Stored presets as files for a drag out of the window: {id, paths: [a file or a folder of ours], places}. `dragMade` when
        it is over, with what could be made or not."""
        def made() -> None:
            self.send({"type": "dragMade", "id": value.get("id")})

        def export(paths: list, places: Any) -> None:
            try:
                self._export_stored(paths, places, dragged=True)
            finally:
                made()
        paths = [Path(path) for path in value.get("paths") or () if isinstance(path, str) and path]
        # (nobody asked for anything yet: nothing is said of another job that runs)
        if paths and (self._running.locked() or not self._start(export, paths, value.get("places"))):
            made()

    def _start(self, do: Callable, *given: Any) -> bool:
        """False: another file job runs."""
        if not self._running.acquire(blocking=False):
            self.say(BUSY)
            return False
        self._stop.clear()
        self._tell_menu()

        def work() -> None:
            try:
                with self._jobs.work.doing(*self._runs(do), self._stop.set), self._jobs.asked():     # (what is read in the background waits: both would go at half the speed)
                    do(*given)
            except Stopped as stopped:
                self.say(str(stopped) or f"Stopped. {'Nothing on the Floor was changed' if do in self._writes else 'No file was made'}.")
            except LinkLost as error:
                log.warning("%s", error)
                self.say("The connection to the Floor was lost: the file job has ended.")
            except (FileProblem, PresetError, JobBusy) as error:
                self.say(_sentence(str(error)))
            except (OSError, FloorError, ValueError, KeyError) as error:
                log.warning("a file job: %s", error, exc_info=True)
                self.say(f"This did not work: {in_words(error)}.")
            except Exception:                               # (a file can hold anything)
                log.exception("a file job")
                self.say("This did not work. The editor's log says more.")
            finally:
                self._running.release()
                self._tell_menu()
        threading.Thread(target=work, name="files", daemon=True).start()
        return True

    @contextmanager
    def beside(self) -> Iterator[Callable[[], bool]]:
        """Round the import of IRs (area_library.py), which is a file job too; whether it is to stop is asked between two IRs."""
        if not self._running.acquire(blocking=False):
            raise JobBusy(BUSY)
        self._stop.clear()
        self._tell_menu()
        try:
            yield self._stop.is_set
        finally:
            self._running.release()
            self._tell_menu()

    @property
    def _writes(self) -> tuple:
        """The jobs that change the Floor."""
        return self._restore, self._continue, self._import_presets, self._import_setlist, self._import_bundle

    @contextmanager
    def _how_far(self, words: Callable[[], str]) -> Iterator[None]:
        """Round the writing of several files: whatever ends it, words() says how many there are."""
        try:
            yield
        except Stopped as stopped:
            raise Stopped(f"Stopped: {words()} {REST}") from stopped
        except (OSError, FloorError, JobBusy) as error:
            log.warning("files: %s", error)
            raise FileProblem(f"{'the connection to the Floor was lost' if isinstance(error, LinkLost) else in_words(error)}: {words()} {REST}") from error

    def _runs(self, do: Callable) -> tuple:
        """What it is and what a stop leaves, for the question at a close."""
        if do in (self._restore, self._continue):
            return "A backup is being put on your Floor.", f"Stopped now, {CONTINUE} goes on from there later."
        if do in self._writes:
            return "Presets are being put on your Floor.", "Stopped now, those already written stay there and the others are not written."
        return "A file is being made.", "Stopped now, it is not whole, or not there."

    def _check(self) -> None:
        if self._stop.is_set():
            raise Stopped

    def _ask(self, title: str, text: str, detail: str, buttons: Sequence[str]) -> int:
        """The app's message box; the button's number. Stopped for Cancel, which is added as the last."""
        self._answered.clear()
        self._answer, self._question = None, secrets.token_hex(8)
        self.send({"type": "ask", "id": self._question, "title": title, "text": text, "detail": detail,
                   "buttons": [*buttons, CANCEL], "cancel": len(buttons)})
        while not self._answered.wait(0.1):
            self._check()
        self._question = None
        if type(self._answer) is not int or not 0 <= self._answer < len(buttons):
            raise Stopped("Stopped.")
        return self._answer

    def _hear(self, value: dict) -> None:
        if self._question is not None and value.get("id") == self._question:
            self._answer = value.get("button")
            self._answered.set()

    def _reader(self) -> FloorReader:
        return FloorReader(lambda: self.session.client, self._jobs, self._catalog, self._store, self.say, self._check)

    def _everything(self) -> Taken:
        """What a backup holds: the Floor, and the user defaults kept here."""
        taken = self._reader().everything()
        if self._defaults:
            taken.backup = replace(taken.backup, defaults=self._defaults.all())
        return taken

    def _place(self) -> Any:
        view = self.session.view
        if not view.connected or view.place is None or view.preset is None:
            raise FileProblem(view.problem or "The Floor is not connected.")
        return view.place

    def _whole(self) -> None:
        """Not while the loaded preset or an IR slot holds something for a moment only."""
        if why := self.session.no_save():
            raise FileProblem(why)

    def _names(self) -> tuple:
        return self.session.view.setlists

    # -- out of the Floor; nothing on it is written
    def _export_preset(self, paths: list, seen: Any) -> None:
        """The loaded preset as it is now, with changes that are not saved. seen: the one its dialog was opened for."""
        place = self._place()
        self._whole()
        with self._jobs.turn(WAIT):
            blob, now = self.session.client.read_edit_buffer(), self.session.client.current()
        if (now.setlist, now.preset) != (place.setlist, place.number) or not _same_place(seen, place, "setlist", "number"):
            raise FileProblem(OTHER.format("preset"))
        write_file(paths[0], hxfiles.write_preset(FilePreset.of(place.name, blob, self._catalog)))
        self.say(f"Exported to {paths[0].name}")

    def _export_stored(self, paths: list, places: Any, dragged: bool = False) -> None:
        """places: those picked in the list, each as it is stored. paths: a file for one, or a folder: there, no file is replaced.
        dragged: for a drag out, so only what is not as asked is said."""
        loaded = self._place()
        spots = [place_of(place) for place in places] if isinstance(places, list) else []
        if not spots or None in spots:
            return
        into = paths[0].is_dir()                            # (looked at once: no preset takes the place of a folder that goes)
        if not into and len(spots) > 1:
            raise FileNotFoundError(paths[0])
        if not into:
            try_place(paths[0])
        names = {setlist: self._store.names(setlist) for setlist in {setlist for setlist, _ in spots}}
        done, empty, left_out, bad = 0, 0, [], []
        with self._how_far(lambda: f"{done} of {_count(len(spots), 'preset')} {'is' if done == 1 and len(spots) == 1 else 'are'} in {paths[0].name}."):
            for spot in spots:
                self._check()
                try:
                    held = self._store.read(*spot, names[spot[0]])
                    if held and damaged(held.blob):
                        bad.append(spot)
                        continue
                    data = held and hxfiles.write_preset(FilePreset.of(held.name, held.blob, self._catalog))
                except LinkLost:
                    raise
                except (FloorError, PresetError):
                    left_out.append(spot)
                    continue
                if data is None:
                    empty += 1
                    continue
                if into:
                    write_new(paths[0] / f"{spot[1]:03d} {file_name(held.name, 'Preset')}.hlx", data)
                else:
                    write_file(paths[0], data)
                done += 1
        own = " The loaded preset is in it as it is stored, without the changes that are not saved." \
            if (loaded.setlist, loaded.number) in spots and self.session.unsaved else ""
        count = (f"{_count(done, 'preset')} exported to {paths[0].name}." if not dragged else "") if done else "Nothing was exported."
        said = ((f"Not exported, because damaged: {spoken(bad, self._names())}. " if bad else "") + count
                + (f" {_count(empty, 'place')} {'is' if empty == 1 else 'are'} empty." if empty else "") + self._missing(left_out) + own * bool(done))
        if said:
            self.say(said.strip())

    def _export_setlist(self, paths: list, seen: Any) -> None:
        place, left_out = self._place(), []
        if not _same_place(seen, place, "setlist"):
            raise FileProblem(OTHER.format("setlist"))
        try_place(paths[0])
        number = place.setlist
        setlist = self._reader().setlist(number, self._names()[number], left_out)
        write_file(paths[0], hxfiles.write_setlist(setlist))
        self._exported(paths[0], {number: setlist}, left_out)

    def _export_bundle(self, paths: list) -> None:
        self._place()
        try_place(paths[0])
        left_out: list = []
        setlists = [self._reader().setlist(number, name, left_out) for number, name in enumerate(self._names())]
        write_file(paths[0], hxfiles.write_bundle(paths[0].stem, setlists))
        self._exported(paths[0], dict(enumerate(setlists)), left_out)

    def _exported(self, path: Path, setlists: dict[int, FileSetlist], left_out: list) -> None:
        count = sum(preset is not None for setlist in setlists.values() for preset in setlist.presets)
        bad = self._damaged(setlists)                       # (said first: a notice can be cut at its end)
        self.say((f"Not exported, because damaged: {bad}. " if bad else "") + f"{_count(count, 'preset')} exported to {path.name}." + self._missing(left_out))

    def _damaged(self, setlists: dict[int, FileSetlist]) -> str:
        """The places of damaged presets, or ""."""
        return spoken([(number, place) for number, setlist in setlists.items() for place in setlist.damaged], self._names())

    def _missing(self, spots: Iterable[Spot]) -> str:
        spots = list(spots)
        return f" Not in the file, because they could not be read: {self._listed(spots)}." if spots else ""

    def _back_up(self, paths: list) -> None:
        self._place()
        self._whole()
        try_place(paths[0])
        taken = self._everything()
        save_backup(paths[0], taken.backup)
        count = sum(preset is not None for setlist in taken.backup.setlists for preset in setlist.presets)
        lost = f" IR slots that could not be read: {', '.join(str(slot + 1) for slot in taken.irs)}." if taken.irs else ""
        bad = spoken([(number, place) for number, setlist in enumerate(taken.backup.setlists) for place in setlist.damaged
                      if (number, place) not in taken.odd], self._names())
        odd = f"Kept only as raw bytes: {spoken(taken.odd, self._names())}. " if taken.odd else ""
        self.say((f"Damaged, so only kept as raw bytes: {bad}. " if bad else "") + odd + f"Backup made: {_count(count, 'preset')}, {_count(len(taken.backup.irs), 'IR')} and the settings are in {paths[0].name}."
                 + self._missing(taken.presets) + lost)

    # -- files out of a backup; the Floor is not needed
    def _extract(self, paths: list) -> None:
        """paths: the backup and a folder; everything goes into a new folder there."""
        if len(paths) < 2:
            return
        backup = hxbackup.read(paths[0].read_bytes())
        folder = unused(paths[1], file_name(paths[0].stem, "Backup"))
        folder.mkdir()
        files, count, done = [], 0, 0                       # (the file, what makes its content, of what)
        for number, setlist in enumerate(backup.setlists):
            name = f"{number + 1} {file_name(setlist.name, 'Setlist')}"
            files.append((folder / f"{name}.hls", lambda of: hxfiles.write_setlist(of, backup.made), setlist))
            presets = [(folder / name / f"{place:03d} {file_name(preset.name, 'Preset')}.hlx", lambda of: hxfiles.write_preset(of, backup.made), preset)
                       for place, preset in enumerate(setlist.presets) if preset]
            files += presets
            count += len(presets)
        files += [(folder / "IRs" / f"{slot + 1:03d} {file_name(name, 'IR')}.wav", lambda of: irfile.wav_from_ir(of[1], of[0]), (name, samples))
                  for slot, (name, samples) in backup.irs.items()]
        files += [(folder / "Favourites" / f"{n:03d} {file_name(favfile.name_of(data), 'Favourite')}.fav", favfile.write_one, data)
                  for n, data in enumerate(backup.favourites, 1)]
        files.append((folder / "settings.json", hxfiles.text_of, backup.settings))
        with self._how_far(lambda: f"{done} of {_count(len(files), 'file')} are in the folder {folder.name}."):
            for path, content, of in files:
                self._check()
                path.parent.mkdir(exist_ok=True)
                write_file(path, content(of))
                done += 1
        bad = spoken([(number, place) for number, setlist in enumerate(backup.setlists) for place in setlist.damaged],
                     tuple(setlist.name for setlist in backup.setlists))
        self.say((f"Damaged in the backup, so left out: {bad}. " if bad else "")
                 + f"{_count(count, 'preset')}, {_count(len(backup.setlists), 'setlist')}, {_count(len(backup.irs), 'IR')} "
                 + f"and {_count(len(backup.favourites), 'favourite')} are in the folder {folder.name}.")

    # -- presets onto the Floor
    def _import_presets(self, paths: list, to: Any = None) -> None:
        """STORAGE. to: the place picked in the list, the first of a row for several files; without it from the loaded place on, or to the
        setlist's first empty places."""
        place, picked = self._place(), place_of(to)
        setlist, first = picked or (place.setlist, place.number)
        made, notes = [], []
        for path in sorted(paths):
            try:
                if path.suffix.lower() == POD_GO:
                    raise FileProblem("it is a preset of a POD Go, which cannot be brought to a Helix Floor")
                made.append(self._made(hxfiles.read_preset(path.read_bytes()), path.name, notes))
            except (FileProblem, PresetError, OSError) as error:
                notes.append(f"{path.name} is left out: {in_words(error)}.")
        if not made:
            raise FileProblem(" ".join(notes))
        row = [(setlist, number) for number in range(first, first + len(made))]
        there = self._store.read_all(row) if row[-1][1] < PRESETS_PER_SETLIST else None
        free = [] if picked else self._empty(setlist, len(made))
        ways = [(f"{'Replace' if any(there.values()) else 'Import to'} {ranges(n for _, n in row)}", there)] if there else []
        ways += [(f"Use the empty {'place' if len(made) == 1 else 'places'} {ranges(n for _, n in free)}", dict.fromkeys(free))] if free else []
        if not ways and picked:
            raise FileProblem(f"{_count(len(made), 'preset')} do not fit from {where(picked, self._names())} on: the setlist ends at {place_word(PRESETS_PER_SETLIST - 1)}.")
        if not ways:
            raise FileProblem(f"There is no room for {_count(len(made), 'preset')}: neither from the loaded place on nor in empty places of this setlist.")
        detail = [f"{where(spot, self._names())}: {new.name} takes the place of {_told(held) if held else 'nothing'}"
                  for (spot, held), new in list(zip((there or {}).items(), made))[:NAMED]]
        if len(made) > NAMED:
            detail.append(f"and the places up to {place_word(row[-1][1])}")
        if any((there or {}).values()):
            detail.append(KEPT)
        way = self._ask("Import presets", f"Where do the {len(made)} presets go?" if len(made) > 1 else f"Where does {made[0].name} go?",
                        "\n".join([*detail, *notes]), [words for words, _ in ways])
        self._put(dict(zip(ways[way][1], made)), ways[way][1])

    def _empty(self, setlist: int, count: int) -> list[Spot]:
        """The first empty places of a setlist; [] when there are not that many."""
        names, found = self._store.names(setlist), []
        for number in range(PRESETS_PER_SETLIST):
            self._check()
            if self._store.read(setlist, number, names) is None:
                found.append((setlist, number))
                if len(found) == count:
                    return found
        return []

    def _import_setlist(self, paths: list) -> None:
        """STORAGE: over the loaded setlist, place by place."""
        self._import_setlists("Import a setlist", {self._place().setlist: hxfiles.read_setlist(paths[0].read_bytes())})

    def _import_bundle(self, paths: list) -> None:
        """STORAGE: over all setlists."""
        self._place()
        self._import_setlists("Import a bundle", dict(enumerate(hxfiles.read_bundle(paths[0].read_bytes()))))

    def _import_setlists(self, title: str, setlists: dict[int, FileSetlist]) -> None:
        new, notes = {}, []
        for setlist, content in setlists.items():
            for number, preset in enumerate(content.presets):
                self._check()
                if preset is None:
                    continue
                spot = (setlist, number)
                try:
                    new[spot] = self._made(preset, where(spot, self._names()), notes)
                except PresetError as error:
                    notes.append(f"{where(spot, self._names())} is left as it is: {error}")
        if not new:
            raise FileProblem(" ".join(["The file has no preset for this Floor.", *notes[:3]]))
        self.say("Reading what is on the Floor now ...")
        there = {}
        for spot in new:
            self._check()
            there.update(self._store.read_all([spot]))
        used = [spot for spot, held in there.items() if held]
        detail = [*self._replaced(there), *([KEPT] if used else []), "Places that are empty in the file stay as they are.", *notes[:NAMED]]
        if len(notes) > NAMED:
            detail.append(f"and {len(notes) - NAMED} more like these")
        others = {number: name for number, content in setlists.items() if (name := _floor_name(content.name)) and name != self._names()[number]}
        detail[:0] = [f"The setlist {self._names()[number]} is called {name} in the file." for number, name in others.items()]
        way = self._ask(title, f"{_count(len(new), 'preset')} from the file: {len(used)} of them replace a preset on the Floor.", "\n".join(detail),
                        ["Replace", *(["Replace, and take the file's name" + "s" * (len(setlists) > 1)] if others else [])])
        if self._put(new, there) and way == 1:
            self._name_setlists(others)

    def _name_setlists(self, names: dict[int, str]) -> None:
        """STORAGE."""
        done = 0
        with self._how_far(lambda: f"all presets were imported, and {done} of {_count(len(names), 'setlist')} got the name of the file."):
            for number, name in names.items():
                self._check()
                self._restorer().setlist(number, name, self._names()[number])
                done += 1
        self.say(f"The {'setlists have the names' if len(names) > 1 else 'setlist has the name'} of the file now: {', '.join(names.values())}.")

    def _replaced(self, there: dict[Spot, Optional[Held]], told: Callable[[Held], str] = lambda held: _told(held)) -> list[str]:
        """Every place that is replaced: the first ones with their names, all with their numbers."""
        used = [(spot, held) for spot, held in there.items() if held]
        return [f"{where(spot, self._names())} {told(held)}" for spot, held in used] if len(used) <= NAMED else \
            [f"Replaced: {self._listed(spot for spot, _ in used)}"]

    def _listed(self, spots: Iterable[Spot]) -> str:
        spots = list(spots)
        return "; ".join(f"{self._names()[setlist]} {ranges(restore.numbers(spots, setlist))}" for setlist in sorted({s for s, _ in spots}))

    def _made(self, preset: FilePreset, what: str, notes: list) -> Held:
        made, told = preset.preset(self._catalog)
        notes += [f"{what}: {note}" for note in told]
        return Held(_floor_name(preset.name) or "New Preset", made.encode())

    def _put(self, new: dict[Spot, Held], there: dict[Spot, Optional[Held]]) -> bool:
        """Whether all went."""
        done, spot, problem, progress = [], None, "", self._quarters(len(new), "imported")
        try:
            for spot, preset in new.items():
                self._check()
                if there[spot] and not self._store.same(there[spot], preset):
                    self._kept.keep(*spot, there[spot].name, there[spot].blob)
                self._store.write(spot, preset, there[spot])
                done.append(spot)
                progress(len(done))
        except Stopped:
            problem = "Stopped: the others were not written."
        except (FloorError, JobBusy) as error:
            problem = f"{where(spot, self._names())}: {str(error).rstrip('.')}."
            log.warning("import: %s", error)
        except OSError as error:
            log.error("no copy of a stored preset: %s", error)
            problem = f"{where(spot, self._names())}: {NO_COPY}"
        finally:
            self._written(done)
        self.say(f"{len(done)} of {_count(len(new), 'preset')} imported{': ' + self._listed(done) if done else ''}. {problem}".strip())
        return len(done) == len(new)

    def _quarters(self, total: int, word: str) -> Callable[[int], None]:
        """progress(count), which is said at each quarter of a long job."""
        told = 0

        def progress(count: int) -> None:
            nonlocal told
            if count * 4 // total > told and count < total:
                told = count * 4 // total
                self.say(f"{count} of {total} {word} ...")
        return progress

    def _written(self, spots: Iterable[Spot]) -> None:
        """The stored presets are others."""
        spots = set(spots)
        if not spots:
            return
        self._stored()
        self._show_names({setlist for setlist, _ in spots})
        self.session.written(spots)

    def _show_names(self, setlists: Iterable[int]) -> None:
        """The preset list has the new names, if it is open (CONTRACT.md 7)."""
        for setlist in setlists:
            try:
                names = self._store.names(setlist)
            except (FloorError, JobBusy) as error:          # (it reads them again when it is opened)
                log.info("the names of a setlist: %s", error)
                return
            self.send({"type": "post", "page": "workbench", "message": {
                "type": "places", "what": "names", "setlist": setlist, "names": [names.get(n, "") for n in range(PRESETS_PER_SETLIST)]}})

    # -- a whole backup onto the Floor
    @property
    def _note(self) -> Path:
        return self._data / JOURNAL

    def _restore(self, paths: list) -> None:
        self._place()
        data, stopped = paths[0].read_bytes(), restore.Journal.load(self._note)
        if stopped and self._ask("Restore", "An earlier restore was stopped before its end.", "", ["Continue that one", "Begin with this file"]) == 0:
            if restore.digest(data) == stopped.digest:      # (the same backup, wherever it was then)
                replace(stopped, source=str(paths[0].resolve())).save(self._note)
            self._continue()
            return
        wanted = hxbackup.read(data)
        parts = self._parts(wanted)
        if parts == restore.Parts(favourites=True) and not wanted.favourites:
            raise FileProblem("The backup holds no favourites.")
        self._whole()
        own = self._data / "backups" / f"before restore {datetime.now():%Y-%m-%d %H%M%S}.hxb"
        own.parent.mkdir(parents=True, exist_ok=True)
        try_place(own)
        self.say("First a backup of the Floor as it is now ...")
        taken = self._everything()
        save_backup(own, taken.backup)
        # Compared with the file on the disk, which is all there is to go back to.
        now = hxbackup.read(own.read_bytes())
        if missing := [spot for spot in (*taken.presets, *taken.odd) if spot[0] in parts.setlists]:
            raise FileProblem(f"Nothing was restored: the backup of now lacks presets that could not be read ({self._listed(missing)}).")
        if parts.irs and taken.irs:
            raise FileProblem("Nothing was restored: the backup of now lacks IRs that could not be read.")
        plan = self._plan(wanted, now, parts)
        if not len(plan):
            self.say(f"The Floor has all of this already.{self._not_written(plan)}")
            return
        self._ask("Restore", f"Replace {self._sum(plan)}?", self._detail(plan, now, own), ["Restore"])
        journal = restore.Journal(str(paths[0].resolve()), restore.digest(data), str(own), parts)
        journal.save(self._note)
        self._run(plan, now, str(own))

    def _continue(self) -> None:
        """What is done is seen by a new look at the Floor; what may be replaced is still the first own backup's."""
        journal = restore.Journal.load(self._note)
        if journal is None:
            raise FileProblem("There is no restore to continue.")
        self._place()
        wanted, now = journal.files()
        self._ask("Restore", "Continue the restore that was stopped?", f"What was on the Floor before it is in {journal.own}", ["Continue"])
        self._run(self._plan(wanted, now, journal.parts), now, journal.own)

    def _plan(self, wanted: hxbackup.Backup, now: hxbackup.Backup, parts: restore.Parts) -> restore.Plan:
        return restore.plan(wanted, now, parts, self._catalog, self._store, self._may_set)

    def _run(self, plan: restore.Plan, now: hxbackup.Backup, own: str) -> None:
        result = restore.Result()
        try:
            self._restorer(self._quarters(len(plan), "restored")).run(plan, now, result)
        except (Stopped, LinkLost, JobBusy) as error:
            why = "Stopped" if isinstance(error, Stopped) else "The Floor is busy" if isinstance(error, JobBusy) else "The Floor went away"
            self.say(f"{why}: {result.done} of {len(plan)} are as in the backup, the others are not. To go on: {CONTINUE}.")
        else:
            self._note.unlink(missing_ok=True)
            failed = "; ".join(f"{where(what, self._names()) if isinstance(what, tuple) else what}: {why}" for what, why in result.failed[:5])
            more = f" What was there before: {Path(own).name}. Not restored: {len(result.failed)} ({failed})." if failed else ""
            self.say(f"Restored: {result.done} of {len(plan)}.{more}{self._not_written(plan)}")
        finally:
            self._written(plan.presets)
            if plan.irs:
                self._list_irs()
            if plan.favourites:
                self.session.favourites_changed()

    def _restorer(self, told: Callable[[int], None] = lambda done: None) -> restore.Restorer:
        return restore.Restorer(lambda: self.session.client, self._jobs, self._catalog, self._store, self._set, self.session.rename_setlist, self._check, told,
                                *([self._defaults.restore] if self._defaults else []))

    def _list_irs(self) -> None:
        try:
            with self._jobs.turn(WAIT):
                self.session.irs_are(tuple(self.session.client.irs()))
        except (FloorError, JobBusy) as error:              # (a new connection reads them)
            log.info("the IR list: %s", error)

    def _parts(self, wanted: hxbackup.Backup) -> restore.Parts:
        every = tuple(range(min(len(wanted.setlists), len(self._names()))))
        made = f"{datetime.fromtimestamp(wanted.made):%Y-%m-%d %H:%M}" if wanted.made else "an unknown day"
        what = self._ask("Restore", f"What of the backup of {made} goes onto the Floor?", "Before anything is replaced, a backup of the Floor as it is "
                         "now is made and you are shown what would change.", ["Everything", "Presets", "IRs", "Settings", "Favourites",
                          *(["User Defaults"] if wanted.defaults else [])])
        if what == 1:
            which = self._ask("Restore", "Which presets?", "", ["All setlists", *(f"{n + 1}: {wanted.setlists[n].name}" for n in every)])
            return restore.Parts(every if which == 0 else (every[which - 1],))
        return restore.Parts(every if what == 0 else (), what in (0, 2), what in (0, 3), what in (0, 4), what in (0, 5))

    def _sum(self, plan: restore.Plan) -> str:
        counted = [(len(plan.presets), "preset"), (len(plan.irs), "IR"), (len(plan.settings), "setting"),
                   (len(plan.names), "setlist name"), (len(plan.favourites), "favourite")]
        on_it = ", ".join(_count(count, word) for count, word in counted if count)
        here = f"{_count(len(plan.defaults), 'user default')} on this PC" if plan.defaults else ""
        return " and ".join(part for part in (on_it and f"{on_it} on the Floor", here) if part)

    def _detail(self, plan: restore.Plan, now: hxbackup.Backup, own: Path) -> str:
        lines = []
        if plan.presets:
            there = {(s, n): Held(p.name, b"") if (p := now.setlists[s].presets[n]) else Held(f"{bad[0]} (damaged)", b"")
                     if (bad := now.setlists[s].damaged.get(n)) else None for s, n in plan.presets}
            lines += self._replaced(there, lambda held: held.name)
            if empty := [spot for spot, held in there.items() if held is None]:
                lines.append(f"Empty now: {self._listed(empty)}")
        if plan.irs:
            lines.append("IR slots: " + ", ".join(str(slot + 1) for slot in sorted(plan.irs)))
        if plan.settings:
            names = {number: "Global EQ " * (part == "EQ") + name for part, all in hxbackup.SETTINGS.items() for name, (group, number) in all.items() if group != 3}
            lines.append("Settings: " + ", ".join(names[number] for number in sorted(plan.settings)))
        if plan.defaults:
            lines.append("User defaults, kept on this PC: " + ", ".join(sorted({record["model"] for record in plan.defaults.values()})))
        if plan.names:
            lines.append("Setlist names: " + ", ".join(f"{now.setlists[n].name} becomes {name}" for n, name in sorted(plan.names.items())))
        if put := [f"{number + 1} {new[0]}" for number, new in sorted(plan.favourites.items()) if new]:
            lines.append("Favourites from the backup: " + _some(put))
        if plan.gone:
            lines.append("Favourites on the Floor that go, as they are not in the backup: " + _some(plan.gone))
        return "\n".join([*lines, self._not_written(plan).strip(), f"What is there now is kept in {own}"])

    def _not_written(self, plan: restore.Plan) -> str:
        out = ""
        if plan.refused:
            why = next(iter(plan.refused.values()))
            out += f" Left as they are: {self._listed(plan.refused)} ({why})."
        if plan.left_out:
            left = [f"{name} ({why})" for name, why in plan.left_out]
            out += f" Favourites that cannot be put on the Floor: {_some(left)}."
        if plan.by_hand:
            out += f" {_count(len(plan.by_hand), 'setting')} can only be set on the Floor: {', '.join(plan.by_hand[:NAMED])}."
        if plan.others:
            out += f" {_count(plan.others, 'user default')} of the Floor's own in this backup: they cannot be put back from here."
        return out

    # -- settings, by the settings page's own rules and its own four steps
    def _row(self, number: int, value: Any) -> Optional[tuple]:
        changes = self._facts.changes
        rule = _change_rules()
        if changes is None or not isinstance(value, (bool, int)):
            return None
        row = changes.rows.get(number)
        if not row or row.get("pack") is not None or number not in changes.shown or not rule.changeable(row) or not rule.of_type(row, value):
            return None
        return changes.checked({"id": number, "to": rule.number(value), "from": rule.number(changes.values.get(number))}) \
            if number in changes.values else None

    def _may_set(self, number: int, value: Any) -> bool:
        return geq.fits(number, value, geq.RESTORED) is not None or self._row(number, value) is not None

    def _set(self, number: int, value: Any, was: Any) -> str:
        """WRITES STORAGE: read, one write, read again (floor_settings_change). "" when the Floor has it."""
        if number in geq.RESTORED:
            return self._set_direct(number, geq.fits(number, value, geq.RESTORED), was)
        changes = self._facts.changes
        if changes is None:
            return "the settings are not read"
        if changes.values.get(number) == value and type(changes.values.get(number)) is type(value):
            return ""                                       # (done before a stop)
        if changes.values.get(number) != was:
            return "it was changed in the meantime"
        asked = self._row(number, value)
        if asked is None or not changes._serial.acquire(timeout=5):
            return "it cannot be changed now"
        try:
            changes.change(*asked)
        finally:
            changes._serial.release()
            changes.changed()
        return "" if changes.values.get(number) == value else "the Floor did not take it"


    def _set_direct(self, number: int, value: Any, was: Any) -> str:
        """As _set, for the Global EQ and the tuner, which are no part of the settings page (geq.py)."""
        with self._jobs.turn(WAIT):
            client = self.session.client
            now = client.setting(number)
            if geq.same(value, now):
                return ""                                   # (done before a stop)
            if not geq.same(was, now):
                return "it was changed in the meantime"
            client.write_setting(number, value)
            return "" if geq.same(value, client.setting(number)) else "the Floor did not take it"


def _change_rules() -> Any:
    from .editor import module
    return module("floor_settings_change")


def _same_place(seen: Any, place: Any, *what: str) -> bool:
    """seen: the app's {setlist, number}, or None: not said."""
    return not isinstance(seen, dict) or all(seen.get(part) == getattr(place, part) for part in what)


def _floor_name(name: str) -> str:
    """As the Floor's own name entry gives them."""
    return floor_name(name)[:LONGEST_NAME].strip()


def _told(held: Held) -> str:
    return held.name + " (damaged)" * damaged(held.blob)


def _some(words: list) -> str:
    more = len(words) - NAMED
    return ", ".join(words[:NAMED]) + (f" and {more} more" if more > 0 else "")


def _count(count: int, word: str) -> str:
    return f"{count} {word}{'s' * (count != 1)}"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "." * (not text.endswith("."))
