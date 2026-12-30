"""A capture heard on a NAM block of the loaded preset before it is kept, on a Floor whose NAM blocks play IR slots.

begin(): what IR slot 128 holds is copied to a file, the note (previewnote.py) is written, and only then the capture goes into slot
128 and the block is set to it, in the edit buffer. No step of undo, nothing stored but the slot.
put_back(): the block first, then the slot. It goes by what the Floor holds and the note says, so it can stop anywhere and be done again:
at the end of a preview, when the program closes, at each new connection.
"""
from __future__ import annotations

import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

from . import edits, irfile
from .client import FloorClient
from .errors import FloorError, LinkLost
from .floorjobs import FloorJobs, JobBusy
from .irs import IrLibrary
from .irslots import PREVIEW, hash_of
from .journal import BufferStep, Step
from .onworker import on_worker
from .placeword import place_word
from .preset import Preset, PresetError
from .presetstore import damaged
from .protocol import K
from .previewnote import HeldIr, Note, NoteFile, write_through

log = logging.getLogger(__name__)
SLOT = PREVIEW - 1                                      # as the Floor counts
WAIT = 15.0                                             # s for the session, or for another job, to make room
PLAYING = "A capture is being tried on a block of this preset. Stop the preview first."
OTHER = "Another preset or block is there now. Nothing was changed."
NO_NOTE = "The note of an earlier preview cannot be read. Look at IR slot 128 and at the preset's NAM blocks; the note is kept as {}."


class PreviewRefused(Exception):
    """In words for the player."""


class SlotTaken(PreviewRefused):
    """Slot 128 holds something of the player's: he is asked first. name: the IR's."""

    def __init__(self, name: str):
        super().__init__(f"IR slot 128 holds “{name}”.")
        self.name = name


class Preview:
    """session(): the session.Session. plays_slot(model number): whether that is a NAM block that plays an IR slot. slots_of(preset): every
    IR slot it plays, by any block, in any snapshot, under any controller. irs_changed(): the IR list is another one.
    All but `on`, no_save and note_there wait for the Floor: not for the session's worker."""

    def __init__(self, session: Callable[[], Any], jobs: FloorJobs, data: Path, plays_slot: Callable[[int], bool],
                 slots_of: Callable[[Preset], set], irs_changed: Callable[[], None]):
        self._session, self._jobs, self._data = session, jobs, Path(data)
        self._plays_slot, self._slots_of, self._irs_changed = plays_slot, slots_of, irs_changed
        self._file = NoteFile(self._data)
        self._steps: tuple = ()                         # of undo, from before the preview
        self.on: Optional[Note] = None                  # what plays now
        self.loads = 0                                  # which load of a preset it plays in (view.undo.loads)

    @property
    def note_there(self) -> bool:
        return self._file.path.exists()

    def no_save(self) -> str:
        """Hooks.no_save."""
        preset = self._session().view.preset
        return PLAYING if self.note_there and preset is not None and self.lent(preset) else ""

    def lent(self, preset: Preset) -> list[int]:
        """The places of the blocks that play the preview slot."""
        return [b.grid for b in preset.blocks() if self._plays_slot(b.model) and b.values[:1] == [PREVIEW]]

    def forget(self) -> None:
        """The link is lost: the note stays, put_back() does the rest at the next connection."""
        self.on = None

    # -- to the Floor
    def begin(self, grid: int, name: str, samples: bytes, replace_held: bool = False) -> None:
        """WRITES STORAGE: IR slot 128. SlotTaken unless replace_held."""
        if self.note_there and (words := self.put_back()):
            log.info("before a preview: %s", words)
        seen, original = self._on_worker(lambda: self._look(grid))
        note = Note(seen[0], seen[1], original, _tagged(name), irfile.digest(samples).rstrip(b"\0").decode())
        try:
            with self._jobs.asked(), self._jobs.irs(WAIT):
                irs = IrLibrary(self._client)
                note = replace(note, held=self._copied(irs, replace_held))
                self._file.write(note)                  # (from here on it is put back, come what may)
                if note.held:
                    irs.clear(SLOT, irfile.digest(_samples_of(note.held)))
                irs.write(SLOT, note.name, samples)
            self._on_worker(lambda: self._set(grid, seen, PREVIEW, False, original))
        except SlotTaken:
            raise
        except (FloorError, JobBusy, PreviewRefused, OSError, ValueError) as error:
            words = self._after_failure()
            raise PreviewRefused(f"The preview did not start: {_plain(error)} {words}".strip()) from error
        finally:
            self._irs_changed()
        self.loads, self.on = seen[2], note

    def put_back(self) -> str:
        """The preset's block and slot 128 as before the preview, by the note; what the player should know, or "". PreviewRefused when it
        is not all done: the note stays."""
        try:
            note = self._file.read()
        except ValueError as error:
            aside = self._file.path.with_name(f"preview {time.strftime('%Y%m%d-%H%M%S')}.unread")
            self._file.path.replace(aside)
            raise PreviewRefused(NO_NOTE.format(aside)) from error
        if note is None:
            self.on = None
            return ""
        try:
            words = self._put_back(note)
        except (FloorError, JobBusy, PresetError, OSError, ValueError) as error:
            raise PreviewRefused(f"The preview is not put back yet: {_plain(error)}") from error
        self._file.remove()
        self.on, self._steps = None, ()
        return " ".join(words)

    def install(self, grid: int, slot: int, name: str, samples: bytes) -> str:
        """WRITES STORAGE: a free IR slot, 1 to 127, for good. Then the block plays it, one step of undo. What came of it, in words."""
        seen, _ = self._on_worker(lambda: self._look(grid))
        try:
            with self._jobs.work.doing("An IR is being put on your Floor."), self._jobs.asked(), self._jobs.irs(WAIT):
                if not 1 <= slot < PREVIEW or slot - 1 in IrLibrary(self._client).entries():
                    raise PreviewRefused(f"IR slot {slot} is not free any more. Nothing was written.")
                IrLibrary(self._client).write(slot - 1, irfile.printable(name)[:irfile.NAME_LIMIT].rstrip(), samples)
        except (FloorError, JobBusy) as error:
            raise PreviewRefused(f"It was not put on the Floor: {_plain(error)}") from error
        finally:
            self._irs_changed()
        try:
            self._on_worker(lambda: self._set(grid, seen, slot, True))
        except PreviewRefused as error:
            return f"It is in IR slot {slot}, but the block does not play it: {_plain(error)}"
        return f"In your library, and on the Floor in IR slot {slot}. The preset is not saved yet."

    # -- the steps of begin()
    @property
    def _client(self) -> FloorClient:
        return self._session().client

    def _on_worker(self, do: Callable[[], Any]) -> Any:
        return on_worker(self._session(), do, WAIT, PreviewRefused)

    def _look(self, grid: int) -> tuple:
        """((setlist, number, loads), the slot the block plays), if a preview may be lent to it."""
        session, view = self._session(), self._session().view
        if why := session.no_save():
            raise PreviewRefused(why)
        block = view.preset.block(grid)
        slot = block.values[0] if block and self._plays_slot(block.model) and block.values else None
        if type(slot) is float and slot.is_integer():   # (a block added here has its number so)
            slot = int(slot)
        if view.place is None or type(slot) is not int:
            raise PreviewRefused("Select a NAM block that plays an IR slot.")
        if not 1 <= slot < PREVIEW or PREVIEW in self._slots_of(view.preset):
            raise PreviewRefused("This preset plays IR slot 128, the one for previews. Choose another slot for that block first.")
        if any((c.grid, c.half, c.param) == (grid, 0, 0) for c in view.preset.controllers()):
            raise PreviewRefused("Snapshots or a pedal choose what this block plays. Take that assignment off, or use another block.")
        stored = self._client.read_stored_preset(view.place.setlist, view.place.number)
        if damaged(stored):
            raise PreviewRefused("This preset is damaged where it is stored. Save it first.")
        if stored is not None and PREVIEW in self._slots_of(Preset.decode(stored)):
            raise PreviewRefused("This preset, as it is stored, plays IR slot 128, the one for previews.")
        return (view.place.setlist, view.place.number, view.undo.loads), slot

    def _copied(self, irs: IrLibrary, replace_held: bool) -> Optional[HeldIr]:
        """What slot 128 holds now, once a copy of it is on this PC."""
        entry = irs.entries().get(SLOT)
        if entry is None:
            return None
        if not replace_held:
            raise SlotTaken(entry.name)
        samples, word = self._client.read_ir(SLOT), hash_of(entry)
        if irfile.digest(samples).rstrip(b"\0").decode() != word:
            raise PreviewRefused("IR slot 128 was not read right.")
        path = self._data / "kept-irs" / f"{time.strftime('%Y%m%d-%H%M%S')} {secrets.token_hex(2)} slot 128.wav"
        write_through(path, irfile.wav_from_ir(samples, entry.name))
        held = HeldIr(entry.name, word, str(path))
        _samples_of(held)
        return held

    def _set(self, grid: int, seen: tuple, slot: int, kept: bool, original: Optional[int] = None) -> None:
        """original: what the block must play yet. kept: with a step of undo."""
        session, view = self._session(), self._session().view
        block = view.preset.block(grid)
        now = self._client.current()
        if (view.place.setlist, view.place.number, view.undo.loads) != seen or (now.setlist, now.preset) != seen[:2] \
                or block is None or not self._plays_slot(block.model) or original not in (None, block.values[0]):
            raise PreviewRefused(OTHER)
        if not kept:
            self._steps = session.steps
        session.edit(edits.set_value(view.preset, grid, 0, slot), kept=kept)
        session.read_again()                            # (what else the Floor changes with it)

    def _after_failure(self) -> str:
        if not self.note_there:
            return ""
        try:
            return self.put_back()
        except PreviewRefused as error:
            return str(error)

    # -- the steps of put_back()
    def _put_back(self, note: Note) -> list[str]:
        words: list[str] = []
        with self._jobs.asked(), self._jobs.irs(WAIT):
            entry = IrLibrary(self._client).entries().get(SLOT)
        if entry is None or hash_of(entry) == note.hash:    # (anything else there is not ours: nor is a block that plays it)
            words += self._on_worker(lambda: self._take_back(note))
        try:
            with self._jobs.asked(), self._jobs.irs(WAIT):
                words += self._slot_back(note)
        finally:
            self._irs_changed()
        return words + self._stored_with_it(note)

    def _take_back(self, note: Note) -> list[str]:
        """On the worker. By the Floor's own edit buffer: what is known here may be older."""
        session, client = self._session(), self._client
        blob, now = client.read_edit_buffer(), client.current()     # (in this order: the reading may have to wait for another job)
        if (now.setlist, now.preset) != (note.setlist, note.number):
            return []
        preset = Preset.decode(blob)
        grids = self.lent(preset)
        for grid in grids:
            session.set_unkept(edits.set_value(preset, grid, 0, note.original).do_command)
        session.amend(lambda step: self._without(step, note), self._steps)
        if not grids:
            return []
        session.read_again()
        after = Preset.decode(client.read_edit_buffer())
        if self.lent(after):
            raise PreviewRefused("the Floor did not give the block its own capture back.")
        if PREVIEW in self._slots_of(after):
            return ["A snapshot or a pedal still chooses IR slot 128 in this preset: change that assignment."]
        return []

    def _slot_back(self, note: Note) -> list[str]:
        irs, held = IrLibrary(self._client), note.held
        entry = irs.entries().get(SLOT)
        if entry is not None:
            if held and (entry.name, hash_of(entry)) == (held.name, held.hash):
                return []
            if hash_of(entry) != note.hash:
                kept = f" What it held before is kept as {held.file}." if held else ""
                return [f"IR slot 128 holds something else now, “{entry.name}”: it was left there.{kept}"]
        samples = _samples_of(held) if held else b""    # (before anything is cleared)
        if entry is not None:
            irs.clear(SLOT, entry.raw.get(K.HASH))
        if held:
            irs.write(SLOT, held.name, samples)
        return []

    def _stored_with_it(self, note: Note) -> list[str]:
        """The preset may have been stored at the unit while the preview played. Only said: a stored preset is the player's to write."""
        try:
            blob = self._client.read_stored_preset(note.setlist, note.number)
            stored = blob is not None and bool(self.lent(Preset.decode(blob)))
        except LinkLost:
            raise
        except (FloorError, PresetError) as error:
            log.warning("the stored preset was not looked at: %s", error)
            return []
        return [f"Preset {place_word(note.number)} was saved while the preview played: its NAM block plays IR slot 128 there. Load it, set the block "
                f"to slot {note.original} and save it."] if stored else []

    def _without(self, step: Step, note: Note) -> Optional[Step]:
        """A step made during the preview, as it would be without it."""
        def own(preset: Preset) -> Preset:
            for grid in self.lent(preset):
                preset = edits.set_value(preset, grid, 0, note.original).do(preset)
            return preset
        if isinstance(step, BufferStep):
            return BufferStep(own(step.before), own(step.after))
        if not isinstance(step, edits.Edit):
            return step
        # A whole block or a new number for it: undo would set a block to the empty slot.
        if any(path[1:2] == (22,) and (len(path) <= 3 or PREVIEW in (old.plain(), new.plain())) for path, old, new in step.changes):
            return None
        return step


def _samples_of(held: HeldIr) -> bytes:
    samples = irfile.samples_of(Path(held.file).read_bytes())
    if irfile.digest(samples).rstrip(b"\0").decode() != held.hash:
        raise ValueError(f"{held.file} is not the IR that was in slot 128")
    return samples


def _tagged(name: str) -> str:
    """The name in the slot's list, no other one's."""
    tag = " " + secrets.token_hex(3)
    return irfile.printable(name)[:irfile.NAME_LIMIT - len(tag)].rstrip(" .") + tag


def _plain(error: Exception) -> str:
    text = str(error) or type(error).__name__
    return text[0].upper() + text[1:].rstrip(".") + "."
