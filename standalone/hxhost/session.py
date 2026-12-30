"""The one owner of what is known of the Floor. The Floor is the truth: a small notice is applied, after anything larger
the edit buffer is read again.

All of it runs on one thread, the worker, from one queue. A page's request is a function given to ask(); inside it the
methods from select() on may be called. They raise FloorError or PresetError; the worker then tells the player.

A read is due after a load, a snapshot, a written buffer or a change the notices do not describe. Until it is done the
requests wait and notices are taken first, so one read serves many of them. Some time after a written buffer it is read once
more, with nobody waiting: the Floor then has put its own names on the footswitches, and tells nobody.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any, Optional

from . import edits, notices
from .blockids import BlockIds
from .client import FloorClient, GlobalEq
from .echoes import Echoes
from .edits import PEDALS, Command, Edit, engines, moved_by_itself, values_path
from .errors import AnswerTimeout, FloorError, FloorNotFound, LinkBusy, LinkLost, OtherPreset
from .floorusb import ForThePlayer
from .inbox import Inbox
from .journal import BufferStep, Journal, OwnStep, SnapshotStep, Step
from .platforms import WINDOWS
from .preset import Preset, PresetError, leaf, leaf_like, node_of
from .protocol import N, TEMPO_SETTING
from .view import Looking, Place, Rename, SessionView

log = logging.getLogger(__name__)

ROOM_ERROR = -306                                       # a block that goes over its DSP's load or places for IRs and cabs
NO_ROOM = "The Floor has no room for this on that path. Remove a block there first, or use the other path."
NOT_SAVED = "Not saved: the Floor has changed to another preset."
OTHER_NOW = "Nothing was changed: the Floor has changed to another preset."
STORED_NOW = "The stored copy of the loaded preset is another one now. The changes you have not saved are still here."
AFTER_LOAD = 1.0                                        # s in which the Floor itself may set a value of the preset it has loaded
LOADED_ANEW = "The Floor has this preset as it is stored now. Changes that were not saved before the connection was lost are gone."


@dataclass(frozen=True)
class Pace:
    """Seconds."""
    retry: float = 1.0                                  # between two tries to connect
    settle: float = 0.05                                # more notices of one change at the unit may come
    done: float = 1.0                                   # for the notice that ends what was asked; then it is read anyway
    labels: float = 0.3                                 # from a written buffer to the Floor's own labels in it
    told: float = 3.0                                   # a written buffer's own notice comes within this time (0.7 was seen)
    late: float = 0.7                                   # from a command to what the Floor changes after it (0.6 was seen)
    show: float = 0.05                                  # between two views while more is waiting
    turn: float = 1.0                                   # a value turned at the unit is one step until it rests this long
    end: float = 1.0                                    # for the worker to finish at close()


@dataclass
class Hooks:
    """What others want to be told, on the worker. They must not wait; asking the Floor is for ask()."""
    loaded: list = field(default_factory=list)          # (): another preset, or the same anew; view has it
    saved: list = field(default_factory=list)           # (before, after): the Places, equal but for a Save As
    stored: list = field(default_factory=list)          # (setlist, number): just before and just after a stored preset is written here, on any thread
    moved: list = field(default_factory=list)           # ([(before, after)]): the Places of stored presets that moved, or have a new name
    notice: list = field(default_factory=list)          # (notice): each one, before it is worked in here
    unsaved: list = field(default_factory=list)         # (): whether an area has a change of the loaded preset that view.changed does not tell
    asks_load: list = field(default_factory=list)       # (setlist, number): True: that preset is not loaded now, the player is asked first
    no_save: list = field(default_factory=list)         # (): why the edit buffer must not be stored or copied now, for the player; "": it may


class Session:
    """on_change gets each new SessionView, on_say a line for the player. Both run on the worker (on_say also on the thread
    of an ask() that is refused at once)."""

    def __init__(self, client: FloorClient, on_change: Callable[[SessionView], None], on_say: Callable[[str], None],
                 pace: Pace = Pace(), ask_firmware: Callable[[], Any] = lambda: None):
        self._client, self._on_change, self._on_say, self._pace = client, on_change, on_say, pace
        self._ask_firmware, self.hooks = ask_firmware, Hooks()
        self._told_at: Optional[float] = None           # when the notice that is worked off now was heard
        self._inbox, self._journal, self._echoes = Inbox(), Journal(self._time), Echoes(self._time)
        self._view = self._shown = SessionView()
        self._shown_at = 0.0
        self._drag: Optional[tuple] = None              # (block, half, value) and a number of its own
        self._drags = 0
        self._settling = 0.0                            # until when AFTER_LOAD lasts
        self._due: Optional[float] = None               # when the buffer is to be read again
        self._again: Optional[float] = None             # when to read once more after a written buffer
        self._unseen = False                            # ours, too, are the values told until the next reading: read_again()
        self._replaced: Optional[Preset] = None         # what was known before the readings for a change of ours
        self._written: list[float] = []                 # until when each buffer written here may still be told as loaded
        self._first: set = set()                        # the values set here in a block just made, until the Floor tells ours
        self._cause: Optional[str] = None               # why: load, reconnect, snapshot, own; None: something at the unit
        self._own_snapshot: Optional[int] = None        # asked for, not yet told
        self._stepped: Optional[Preset] = None          # the preset before the last step that a reading made
        self._lists_at = 0.0                            # when names that could not be read are asked for again
        self._changing = False                          # a snapshot is being recalled: between its two notices
        self._unread = False                            # a change at the unit was still to be read when it began
        self._recalled: Optional[Preset] = None         # what it recalls, while it is; None: not known
        self._recalls: set[tuple] = set()               # what of that was told
        self._turned: list[tuple] = []                  # told while a preset is being loaded
        self._stored: Optional[tuple] = None
        self._own_store: Optional[tuple] = None         # stored by save(), its notice not yet here
        self._store_told: tuple = (None, 0.0)           # the place last told as stored, and until when that is just now
        self._before: Optional[Preset] = None           # the preset before chain(), until the Floor's result is read
        self._watchers: list[Callable[[int], None]] = []
        self._favourite_watchers: list = []
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, name="session", daemon=True)
        client.on_stored = lambda setlist, number: self._tell(self.hooks.stored, setlist, number)
        client.on_notice = self._hear
        client.on_lost = lambda error: self._inbox.tell(lambda: self._client.connected or self._lose(error))

    @property
    def view(self) -> SessionView:
        """As the worker knows it now."""
        return self._view

    @property
    def client(self) -> FloorClient:
        """For an area's own requests, inside ask(); its long jobs (IR files, reading stored presets) on a thread of its own."""
        return self._client

    def start(self) -> None:
        self._worker.start()

    def close(self) -> None:
        """Ends the worker and the link; gives up on a worker that waits for a Floor."""
        self._stop.set()
        self._inbox.tell(lambda: None)
        self._worker.join(self._pace.end)

    def ask(self, job: Callable[[], None], merge: Optional[Hashable] = None, dropped: Callable[[], None] = lambda: None) -> None:
        """Runs job on the worker. merge: it takes the place of the last waiting request with the same key. dropped(): job is not run,
        as the Floor is not there."""
        if self._view.connected:
            self._inbox.ask(job, merge, dropped)
            return
        dropped()
        if merge is None:                               # (said once, not for each move of a drag)
            self._on_say(self._view.problem or "The Floor is not connected.")

    def irs_are(self, irs: tuple) -> None:
        """The Floor's IR list as an area has just read it."""
        self._inbox.tell(lambda: self._know(irs=irs))

    def refresh(self) -> None:
        """What an area puts into the pages' state has changed: they get it anew."""
        def show() -> None:
            self._view = self._shown = replace(self._view)
            self._on_change(self._view)
        self._inbox.tell(show)

    @property
    def unsaved(self) -> bool:
        """The loaded preset has changes that a load would lose."""
        return self._view.changed or any(ask() for ask in self.hooks.unsaved)

    @property
    def marked(self) -> bool:
        """Changes of the player's, as the pages mark them: not the Floor's word, which stays after an undo and is there for a snapshot that is only chosen."""
        return self._before is not None or self._journal.unsaved or self._view.left_unsaved or any(ask() for ask in self.hooks.unsaved)

    def no_save(self) -> str:
        """Why the edit buffer must not be stored now, for the player; "": it may."""
        return next((why for ask in self.hooks.no_save if (why := ask())), "")

    def written(self, spots: Iterable[tuple]) -> None:
        """Stored presets, (setlist, number), are others now: the loaded one of them is loaded again, but for changes of the player's.
        From any thread."""
        spots = set(spots)

        def again() -> None:
            place = self._view.place
            if place and (place.setlist, place.number) in spots:
                # (the Floor's word alone, with no step here to explain it: made at the unit before the preset was read, or by a pedal)
                if self.marked or self._view.changed and not self.steps:
                    self._journal.lost()
                    self._on_say(STORED_NOW)
                else:
                    self.load(place.setlist, place.number)
        if spots and self._view.connected:
            self.ask(again)

    # -- requests, inside ask()
    def here(self) -> None:
        """A check for the client's writes, inside ask(): OtherPreset when the Floor is on another preset than the one known here."""
        if self._view.place is None:
            raise PresetError("no preset is loaded")
        self._client.still_on(self._view.place.setlist, self._view.place.number)

    def select(self, grid: int) -> None:
        """The view has it at once: the preset is known, and the Floor takes a moment to answer."""
        was = self._view.selected
        self._know(selected=grid)
        self._show()
        try:
            self._command(Command("select_block", {"block": grid}))
        except FloorError:
            self._know(selected=was)
            raise

    def set_value(self, grid: int, param: int, value: Any, phase: str = "single", half: int = 0) -> None:
        """begin, move ..., end: one step of undo. Where only a whole new buffer changes the value, the end does it."""
        key = (grid, half, param)
        if phase in ("move", "end"):
            if self._drag is None or self._drag[0] != key:      # (its preset has gone meanwhile)
                return
        elif phase == "begin":
            self._drags += 1
            self._drag = (key, self._drags)
        else:
            self._drag = None
        token = self._drag
        if phase == "end":
            self._drag = None
        edit = edits.set_value(self._preset(), grid, param, value, half)
        if edit.do_command or phase in ("single", "end"):
            self.edit(edit, token)

    def set_bypass(self, grid: int, on: bool) -> None:
        self.edit(edits.set_bypass(self._preset(), grid, on))

    def set_tempo(self, bpm: float) -> None:
        self.edit(edits.set_tempo(self._preset(), bpm))

    def add_step(self, step: OwnStep) -> None:
        """A change of the present preset that was made on this PC."""
        self._drag = None
        self._journal.add(step)

    def moved(self, moves: Sequence[tuple]) -> None:
        """Stored presets were written to other places, or under other names: [(before, after)], as Places."""
        self._tell(self.hooks.moved, moves)

    @property
    def steps(self) -> tuple:
        """The steps of undo and redo there are."""
        return self._journal.steps

    @property
    def last_step(self) -> Optional[Step]:
        """The one undo takes back."""
        return self._journal.last

    @property
    def moves(self) -> int:
        """Another number after each step, undo and redo."""
        return self._journal.moves

    def amend(self, change: Callable[[Step], Optional[Step]], but: tuple = ()) -> None:
        """Every step not in `but` becomes change(step), where something lent to the preset is taken back. One that gives None
        cannot be told without it: then there is nothing to undo any more."""
        self._journal.amend(change, but)

    def set_unkept(self, command: Command) -> None:
        """Sets a value of the Floor's own buffer, whatever is known of it here: no step of undo, and its echo is known as ours.
        read_again() is to follow."""
        self._command(command)

    def read_again(self) -> None:
        """The buffer was changed by us, but not through here."""
        self._unseen = True
        self._read_in(0, "own")

    def edit(self, edit: Edit, token: Optional[Hashable] = None, kept: bool = True) -> None:
        """Makes an edit of the present preset, on the Floor and here. kept False: no step of undo (it is put back soon)."""
        if edit.empty:
            return
        after = edit.do(self._preset())
        self._send(edit.do_command, after)
        if kept:
            self._journal.add(edit, token)
            self._journal.wait(after)
        self._now_is(after)

    def show_again(self) -> None:
        """What an area adds to the pages' state has changed, the preset has not."""
        self._know_undo()
        self._know()                                    # (another view, or the pages take it for the one they have)
        self._shown = self._view
        self._on_change(self._view)

    def chain(self, steps: Sequence[Edit]) -> None:
        """Edits that belong together, each made for the result of the one before: one step of undo, from the preset before to
        the one the Floor then has. Where one of them has no small command, the result is written as a whole."""
        steps = [step for step in steps if step.do_command or not step.empty]    # (what seems the same here may differ there)
        if not steps:
            return
        self._drag = None
        before = after = self._preset()
        for step in steps:
            after = step.do(after)
        self._before = before
        if any(step.do_command is None for step in steps):
            try:
                self._send(None, after)
            except AnswerTimeout:                       # (it may have been done: the read tells)
                raise
            except FloorError:
                self._before = None
                raise
        else:
            made: set = set()
            for step in steps:
                command = step.do_command
                if command.name in ("add_block", "set_model"):
                    made.add(command.args["block"])
                elif command.name == "set_value" and command.args["block"] in made:
                    self._first.add(("value", command.args["block"], 0, command.args["param"]))
                try:
                    self._command(command)
                except (AnswerTimeout, LinkLost):
                    raise
                except FloorError:
                    self._before = None
                    if step is not steps[0]:
                        self._send(None, before)
                    raise
            self._read_in(self._pace.settle, "own")
        self._now_is(after)

    def save(self, seen: tuple, to: Optional[Place] = None, ready: Callable[[], None] = lambda: None) -> bool:
        """WRITES STORAGE: the edit buffer to the place that is loaded, under its name, or to another place and name; the
        Floor then is on that one. seen: (setlist, number, loads) of the preset the player saw when asking; nothing is stored
        when another one is loaded by now, while no_save() has a reason, nor when ready(), called just before the store, raises.
        Whether it is stored."""
        if self._again is not None:                     # (the Floor's own labels are still to come)
            self._stop.wait(max(0.0, self._again - time.monotonic()))
        place = self._view.place
        self._preset()
        if seen != (place.setlist, place.number, self._view.undo.loads):
            self._on_say("Not saved: another preset was loaded meanwhile.")
            return False
        if why := self.no_save():
            self._on_say(why)
            return False
        self._know(rename=None)
        held = self._preset()
        to = to or Place(place.setlist, place.number, self._client.current().name)

        def still() -> None:
            nonlocal held
            ready()
            self.here()
            held = Preset.decode(self._client.read_edit_buffer())       # (it may have waited: the player goes on at the unit)
        try:
            self._client.store_edit_buffer(to.setlist, to.number, to.name, still)
        except OtherPreset:
            self._on_say(NOT_SAVED)
            self._read_in(0)
            return False
        self._stored = self._own_store = (to.setlist, to.number)
        self._turned_to(held)
        self._journal.cut()
        if self._drag is not None:                      # what is still to come of it is a step after the save
            self._drags += 1
            self._drag = (self._drag[0], self._drags)
        self._read_in(0, "own")
        blob = self._client.read_stored_preset(to.setlist, to.number)
        try:
            stored = Preset.decode(blob) if blob is not None else None
        except PresetError as error:
            log.error("what was stored is damaged: %s", error)
            stored = None
        if stored is None:
            self._on_say("The Floor did not store the preset. Save it again.")
            self._stored = None
            self._journal.lost()
        elif _sound(stored) != _sound(held):            # (the Floor changed in the moment between the look and the store)
            self._stored = None
            after = Preset.decode(self._client.read_edit_buffer())
            self._now_is(after)
            self._journal.add(BufferStep(held, after))
            self._journal.lost()
            self._on_say("What the Floor stored is not what was here. Undo brings that back; then save again.")
        else:                                           # (what is turned from here on is not stored, also before it is read again)
            self._journal.stored()
            self._know(left_unsaved=False)
        return self._stored is not None

    def _turned_to(self, held: Preset) -> None:
        """What was changed at the unit while a save waited is a step before the save: its notices are still in the queue. (Another
        snapshot is told by its own.)"""
        was = self._preset()
        if held.current_snapshot == was.current_snapshot and _sound(held) != _sound(was):
            self._journal.add(BufferStep(was, held))
            self._now_is(held)

    def rename(self, setlist: int, number: int, name: str) -> None:
        """WRITES STORAGE: the stored name of the loaded preset."""
        def told(state: str) -> None:
            self._know(rename=Rename(setlist, number, name, state))
        told("asked")
        self._show()
        try:
            self._client.rename_preset(setlist, number, name, lambda: self._client.still_on(setlist, number))
            names = tuple(entry.name for entry in self._client.preset_names(setlist))
        except LinkLost:
            told("failed")
            raise
        except FloorError as error:
            log.warning("rename: %s", error)
            told("failed")
            return
        self._know(names=names)
        if names[number] == name:
            self._know(place=replace(self._view.place, name=name))
        told("ok" if names[number] == name else "failed")

    def copy_snapshot(self) -> None:
        """The current snapshot, into the Floor's own clipboard."""
        self._preset()
        self._client.copy_snapshot()

    def paste_snapshot(self) -> None:
        """The copied snapshot over the current one: one step of undo, from the preset before to the one the Floor then has."""
        self._drag, self._before = None, self._preset()
        self._await("snapshot")
        try:
            self._client.paste_snapshot()
        except AnswerTimeout:                           # (it may have been done: the read tells)
            raise
        except FloorError:
            self._before = None
            raise

    def end_drag(self) -> None:
        self._drag = None

    def snapshot(self, number: int, kept: bool = True) -> None:
        before = self._preset().current_snapshot
        self._choose_snapshot(number)
        if kept and number != before:
            self._journal.add(SnapshotStep(before, number))

    def load(self, setlist: int, number: int) -> None:
        self._drag = None
        self._await("load")
        self._client.load_preset(setlist, number)

    def look(self, setlist: int) -> None:
        """Another setlist's names, into view.looking (_read_lists)."""
        self._know(looking=Looking(setlist, "reading"))
        self._show()
        if self._lists_in() == 0:
            self._read_lists()

    def _lists_in(self) -> Optional[float]:
        """Seconds until the names that are missing can be read, None where none are. For some seconds after a load they cannot
        (client.py): the preset is shown meanwhile, and what the player does goes on."""
        looking = self._view.looking
        if self._view.names is not None and (looking is None or looking.state != "reading"):
            return None
        return max(self._client.rest(), self._lists_at - time.monotonic(), 0.0)

    def _read_lists(self) -> None:
        looking, place = self._view.looking, self._view.place
        if looking is not None and looking.state == "reading":
            try:
                names = tuple(entry.name for entry in self._client.preset_names(looking.setlist))
            except LinkLost:
                raise
            except FloorError as error:
                log.warning("setlist %d: %s", looking.setlist, error)
                self._know(looking=Looking(looking.setlist, "failed"))
            else:
                self._know(looking=Looking(looking.setlist, "ok", names))
        elif self._view.names is None and place is not None:
            try:
                self._know(names=tuple(entry.name for entry in self._client.preset_names(place.setlist)))
            except LinkLost:
                raise
            except FloorError as error:
                log.warning("the names of setlist %d: %s", place.setlist, error)
                self._lists_at = time.monotonic() + self._pace.retry

    # -- favourites and setlist names
    def watch_favourites(self, told: Callable[[], None]) -> None:
        """told is called when the Floor says its favourites have changed, on the worker."""
        self._favourite_watchers.append(told)

    def favourites_changed(self) -> None:
        """They were written by a job beside the session: the Floor tells nothing of that."""
        self.ask(lambda: self._tell(self._favourite_watchers))

    def use_favourite(self, grid: int, number: int, check: Callable[[], None] = lambda: None) -> None:
        """The block becomes the favourite: one step of undo. check(): that the number is still the favourite meant."""
        def still() -> None:
            check()
            self.here()
        self._drag = None
        self._before = self._preset()
        try:
            self._client.use_favourite(grid, number, still)
        except (AnswerTimeout, LinkLost):
            raise
        except Exception:
            self._before = None
            raise
        self._read_in(0, "own")
        self._know_undo()

    def rename_setlist(self, setlist: int, name: str) -> None:
        """WRITES STORAGE, and reads the names back. From any thread."""
        try:
            self._client.rename_setlist(setlist, name)
        finally:
            names = tuple(entry.name for entry in self._client.setlists())
            self._inbox.tell(lambda: self._know(setlists=names))

    def undo(self) -> None:
        self._go(self._journal.last, back=True)

    def redo(self) -> None:
        self._go(self._journal.next, back=False)

    # -- the Floor's settings: not the preset's, so no steps of undo
    def watch_settings(self, told: Callable[[int], None]) -> None:
        """told gets the number of each setting the Floor says has changed, on the worker."""
        self._watchers.append(told)

    def setting(self, setting: int) -> object:
        return self._client.setting(setting)

    def global_eq(self) -> GlobalEq:
        return self._client.global_eq()

    def write_setting(self, setting: int, value: Any) -> object:
        """WRITES STORAGE. What the Floor has afterwards."""
        self._client.write_setting(setting, value)
        return self._client.setting(setting)

    # -- undo and redo
    def _go(self, step: Optional[Step], back: bool) -> None:
        self._drag = None
        if step is None:
            return
        if isinstance(step, SnapshotStep):
            self._choose_snapshot(step.before if back else step.after)
        elif isinstance(step, OwnStep):
            (step.back if back else step.forth)()
        else:
            if back:                                    # (what was done at the unit just after the step kept it from being settled)
                self._journal.settle(self._preset(), self._preset())
                step = self._journal.last
            try:
                command, preset = self._way(step, back)
            except PresetError:
                self._journal.clear()                   # (what lies before it does not fit either)
                self._on_say("The preset has changed since: this cannot be undone any more.")
                return
            if preset != self._preset():
                self._send(command, preset)
                self._now_is(preset)
        if back:
            self._journal.undone()
        else:
            self._journal.redone()
        self._journal.wait(self._preset(), again=back)
        self._know_undo()

    def _way(self, step: Step, back: bool) -> tuple[Optional[Command], Preset]:
        """The command and the preset that one step back or forth gives."""
        now = self._preset()
        if isinstance(step, BufferStep):
            return None, step.before if back else step.after
        command = step.undo_command if back else step.do_command
        try:
            return command, step.undo(now) if back else step.do(now)
        except PresetError:
            # The unit changed something of it, a lamp or a snapshot's copy: the same value again, on the preset as it is.
            if command is None or command.name not in ("set_value", "set_bypass"):
                raise
            return command, edits.made(now, command).do(now)

    # -- to the Floor
    def _preset(self) -> Preset:
        if self._view.preset is None:
            raise PresetError("no preset is loaded")
        return self._view.preset

    def _send(self, command: Optional[Command], after: Preset) -> None:
        if self._replaced is not None:                  # (what the Floor did before this may still be to be told)
            try:
                small = command is not None and command.name in ("set_value", "set_bypass")
                self._replaced = edits.made(self._replaced, command).do(self._replaced) if small else None
            except PresetError:
                self._replaced = None
        if command:
            self._command(command)
        else:
            self._await("own")
            self._written.append(time.monotonic() + self._pace.told)
            try:
                self._client.write_edit_buffer(selecting(after, self._view.selected).encode(), self.here)
            except OtherPreset:                         # (nothing was written: no notice of ours comes)
                self._written.pop()
                self._due = self._cause = None
                raise
            self._know(written=self._view.written + 1)
            self._again = time.monotonic() + self._pace.labels

    def _command(self, command: Command) -> None:
        waits = {"check": self.here} if command.name == "set_tempo" else {}
        was = self._had(command)
        took = getattr(self._client, command.name)(**command.args, **waits)
        args = command.args
        if command.name == "set_value":
            self._echoes.sent(("value", args["block"], 0, args["param"]), args["value"], was)
            if took != args["value"]:
                self._read_in(0, "own")
        elif command.name == "set_bypass":
            self._echoes.sent(("bypass", args["block"]), args["on"], was)
        elif command.name == "select_block":
            self._echoes.sent("select", args["block"])
        else:
            self._read_in(self._pace.settle, "own")     # (what follows such a change is the Floor's to say,
            self._again = time.monotonic() + self._pace.late           # and some of it, a moved block's assignments, later)

    def _had(self, command: Command) -> Any:
        """What is known where a value or a bypass is to be set; None: nothing (a chain has yet to make the block)."""
        try:
            if command.name == "set_bypass":
                return edits.made(self._preset(), command).undo_command.args["on"]
            return edits.made(self._preset(), command).undo_command.args["value"] if command.name == "set_value" else None
        except PresetError:
            return None

    def _choose_snapshot(self, number: int) -> None:
        self._drag = None
        self._await("snapshot")
        self._own_snapshot = number
        try:
            self._client.select_snapshot(number)
        except (AnswerTimeout, LinkLost):               # (it may have been done, and is told then)
            raise
        except FloorError:
            self._own_snapshot = None
            raise

    # -- from the Floor
    def _hear(self, n: notices.Notice) -> None:
        """On the client's thread."""
        at = time.monotonic()
        self._inbox.tell(lambda: self._heard(n, at))

    def _heard(self, n: notices.Notice, at: float) -> None:
        self._told_at = at
        try:
            self._notice(n)
        finally:
            self._told_at = None

    def _time(self) -> float:
        """Of a notice, when it was heard: what belongs together does not depend on when this PC comes to it."""
        return time.monotonic() if self._told_at is None else self._told_at

    def _notice(self, n: notices.Notice) -> None:
        self._tell(self.hooks.notice, n)
        ours = isinstance(n, notices.BufferLoaded) and self._written_here()
        if isinstance(n, notices.SettingChanged):
            for told in self._watchers:
                told(n.setting)
        if isinstance(n, notices.BufferLoaded) and self._cause == "own" and self._again is not None:
            self._due = self._cause = None              # (it holds what was written)
            if self._before is not None:
                self._read_in(0, "own")
        elif ours:                                      # (told only after it was read again)
            if self._cause != "load":                   # (a load asked for since then ends by its own notice, or in time)
                self._read_in(0, self._cause or "own")
        elif isinstance(n, notices.BufferLoaded):
            self._read_in(0, self._cause if self._cause in ("load", "own", "reconnect") else "load")
        elif isinstance(n, notices.PresetLoads):
            if (n.setlist, n.preset) != self._just_stored():        # (a Save As tells of the place it is on now in the same way)
                self._await(self._cause if self._cause in ("own", "reconnect") else "load")
                self._turned = [key for key in self._echoes.waiting() if key != "select"]      # (ours that met the new preset)
        elif isinstance(n, notices.PresetLoaded):
            if self._cause in ("load", "own", "reconnect"):
                self._read_in(0, self._cause)
            elif self._cause is None and (n.setlist, n.preset) != self._just_stored():
                self._read_in(0, "reconnect")           # (it was read before its end: it began before the connection, or took long)
        elif isinstance(n, notices.SnapshotBegins):
            self._unread = self._unread or self._due is not None and self._cause is None
            self._snapshot_begins(n.snapshot)
            if self._cause != "load":
                self._await("snapshot")
        elif isinstance(n, notices.SnapshotDone):
            self._changing = False
            if self._cause != "load":
                self._read_in(0, "snapshot")
        elif isinstance(n, notices.ValueChanged):
            self._told(("value", n.block, n.sub, n.param), n.value, lambda p: edits.set_value(p, n.block, n.param, n.value, n.sub))
        elif isinstance(n, notices.BypassChanged):
            self._told(("bypass", n.block), n.on, lambda p: edits.set_bypass(p, n.block, n.on))
        elif isinstance(n, notices.Selected):
            if self._echoes.take("select", n.block) is None and self._due is None:
                self._know(selected=n.block)
        elif isinstance(n, notices.PresetStored):
            own, self._own_store = self._own_store, None
            self._store_told = (n.setlist, n.preset), self._time() + self._pace.done
            if own != (n.setlist, n.preset):
                self._stored = (n.setlist, n.preset)
                self._read_in(self._pace.settle)
                place = self._view.place
                if place and (place.setlist, place.number) == self._stored:      # (what comes after this notice is not stored)
                    self._journal.stored(self._journal.later(self._echoes.waiting()), self._view.preset)
                    self._know(left_unsaved=False)
        elif isinstance(n, notices.PresetNamed):
            self._name(n)
        elif isinstance(n, notices.SetlistNamed):
            names = self._view.setlists
            if 0 <= n.setlist < len(names):
                self._know(setlists=names[:n.setlist] + (n.name,) + names[n.setlist + 1:])
        elif isinstance(n, notices.FavouritesChanged):
            self._tell(self._favourite_watchers)
        elif isinstance(n, (notices.ModelChanged, notices.BlockCleared, notices.Assigned, notices.ControllerAssigned,
                            notices.SnapshotPasted, notices.SwitchChanged, notices.SnapshotNamed, notices.SnapshotColoured,
                            notices.BlockMoved, notices.SplitChanged, notices.Routed, notices.InputChanged, notices.OutputChanged)) \
                or isinstance(n, notices.SettingChanged) and n.setting == TEMPO_SETTING \
                or n.kind in (None, N.COMMAND_TYPE, N.COMMAND_VALUE, N.SWITCH):       # (None: it could not be read)
            # (assignments that change and blocks that move this soon after a change of ours: it is still at work on that, no step of its own)
            follows = isinstance(n, (notices.Assigned, notices.ControllerAssigned, notices.BlockMoved)) and self._again is not None
            self._read_in(self._pace.settle, "own" if follows and self._cause is None else None)

    def _snapshot_begins(self, number: int) -> None:
        """Another snapshot is on, chosen here or at the unit. What it recalls is known, so what is told after its end is a change
        of its own; the reading brings the rest."""
        own, self._own_snapshot, self._changing = self._own_snapshot == number, None, True
        known = self._view.preset
        if self._replaced is not None:
            if known.current_snapshot != number and known.current_snapshot == self._replaced.current_snapshot:
                self._replaced = None                   # (the last reading was before this, so all it had was told)
            else:                                       # (it had this, or one after it, before that is told)
                known = self._replaced
        self._recalled, self._recalls = known, set()
        if known is None or known.current_snapshot == number:
            return
        step = SnapshotStep(known.current_snapshot, number)
        try:
            after = edits.recalled(known, number)
        except (PresetError, LookupError) as error:     # (a preset whose snapshots do not fit it: the reading brings all)
            self._recalled = None
            log.warning("what snapshot %d recalls is not known: %s", number, error)
            if not own:
                self._drag = None
                self._journal.add(step)
            return
        self._recalled = after
        if not own:
            # The Floor tells in its own order, and a change of ours can be answered before an earlier notice is heard.
            later = self._journal.later(self._echoes.waiting())
            if self._drag is not None:                  # (it goes on in this snapshot, as a step after it)
                self._drags += 1
                self._drag = (self._drag[0], self._drags)
            after = self._journal.add_under(step, later, known, self._drag)
        if self._replaced is not None:
            self._replaced = after
        else:
            self._now_is(after)

    def _just_stored(self) -> Optional[tuple]:
        place, until = self._store_told
        return place if self._time() <= until else None

    def _written_here(self) -> bool:
        """Whether a buffer written here is still to be told as loaded; it is now."""
        now = self._time()
        self._written = [until for until in self._written if until >= now]
        return bool(self._written) and self._written.pop(0) >= now

    @staticmethod
    def _tell(hooks: list, *what: Any) -> None:
        for hook in hooks:
            try:
                hook(*what)
            except Exception:
                log.exception("a hook failed")

    def _told(self, key: tuple, value: Any, make: Callable[[Preset], Edit]) -> None:
        """A value or a bypass, as the Floor has it now."""
        if self._changing and self._is_recalled(key, make):
            return
        last = self._echoes.take(key, value)
        first = key in self._first and last is None and key in self._echoes.waiting()
        self._first.discard(key)
        if first:                                       # (the Floor's own start of the new block, told before ours: no step)
            self._read_in(self._pace.settle, "own")
            return
        if last is None and self._cause == "load":
            self._turned.append(key)
        # (while the Floor is still at work on a change of ours, or a reading is due for a store only, what the player turns there
        # is a step of its own; not when a buffer of ours is on its way, which replaces it)
        beside = (self._cause in ("own", "snapshot") or self._cause is None and self._stored is not None) \
            and last is None and self._before is None and not self._unseen \
            and not any(until >= self._time() for until in self._written)
        if self._due is not None and not beside or last is False or self._view.preset is None:
            return                                      # (a read brings it; or a later one of ours has replaced it)
        try:
            edit = make(self._view.preset)
        except PresetError:
            self._read_in(0)
            return
        step = edit if last else self._since_replaced(edit, make)
        if step.empty:
            if last is None and self._due is None and self._turned_in_load([key]) and not self._in_a_step(make):
                self._know(left_unsaved=True)
            return
        if last:                                        # our own, but not what is known here
            self._read_in(0, "own")
            return
        by_floor = self._by_floor(self._client.current().edited)
        self._now_is(edit.do(self._view.preset), changed=not by_floor)
        edit = step
        if by_floor or self._under_a_pedal(key):
            return
        if self._own_snapshot is not None:
            self._journal.add_before_snapshot(edit, self._own_snapshot)
        else:
            self._journal.add_told(edit, self._journal.later(self._echoes.waiting()), ("unit", key) if key[0] == "value" else None, self._pace.turn)

    def _in_a_step(self, make: Callable[[Preset], Edit]) -> bool:
        """Whether a change told only now is in the step that a reading made: undo takes it back, so it is not left unsaved."""
        try:
            return self._stepped is not None and not make(self._stepped).empty
        except PresetError:
            return False

    def _is_recalled(self, key: tuple, make: Callable[[Preset], Edit]) -> bool:
        """Whether this is told as a part of the snapshot, between its two notices (0.14 s were seen); the player can turn
        something there, too: that has another value, or is told once more."""
        if self._recalled is None:
            return True
        try:
            if key in self._recalls or not make(self._recalled).empty:
                return False
        except PresetError:
            return False
        self._recalls.add(key)
        return True

    def _by_floor(self, edited: bool) -> bool:
        """Whether a change told now is the Floor's own, just after a load."""
        return self._time() < self._settling and not edited

    def _turned_in_load(self, keys: Iterable[tuple]) -> bool:
        """Whether these, told while a preset was loaded, are the player's: the reading had them already, so there is no step."""
        return self._time() < self._settling and any(not self._under_a_pedal(key) for key in keys) and self._client.current().edited

    def _since_replaced(self, edit: Edit, make: Callable[[Preset], Edit]) -> Edit:
        """The step of a change at the unit that a reading may have had before it was told: from what was known before that."""
        if self._replaced is None:
            return edit
        try:
            whole = make(self._replaced)
        except PresetError:                             # (that preset had no such value)
            return edit
        self._replaced = whole.do(self._replaced)
        return edit if whole.empty else whole

    def _under_a_pedal(self, key: tuple) -> bool:
        """Or set by the Floor itself: no change of the player's."""
        preset = self._view.preset
        return key[0] == "value" and key[1:] in moved_by_itself(preset)

    def _name(self, n: notices.PresetNamed) -> None:
        def named(names: Optional[tuple]) -> Optional[tuple]:
            return names[:n.preset] + (n.name,) + names[n.preset + 1:] if names else names
        place, looking = self._view.place, self._view.looking
        if place and place.setlist == n.setlist:
            self._know(names=named(self._view.names))
            if place.number == n.preset:
                self._know(place=replace(place, name=n.name))
        if looking and looking.setlist == n.setlist:
            self._know(looking=replace(looking, names=named(looking.names)))

    # -- reading again
    def _read_in(self, seconds: float, cause: Optional[str] = None) -> None:
        """The buffer is read after this time at the latest; a cause that is known stays."""
        at = time.monotonic() + seconds
        # While the end of something asked is awaited, only that end makes the read come sooner.
        if self._due is None or seconds == 0 or self._cause is None:
            self._due = at if self._due is None else min(at, self._due)
        if cause is not None:
            self._cause = cause

    def _await(self, cause: str) -> None:
        """Something is asked whose end the Floor tells."""
        self._due, self._cause = time.monotonic() + self._pace.done, cause

    def _read(self) -> None:
        cause, stored, was, replaced = self._cause, self._stored, self._view, self._replaced
        self._due = self._cause = self._stored = self._replaced = None      # (a snapshot asked for may still be to be told)
        unseen, self._unseen, self._changing = self._unseen, False, False
        turned, self._turned = self._turned, []
        unread, self._unread = self._unread, False
        if self._again is not None and time.monotonic() >= self._again:
            self._again = None
        now = self._client.current()
        blob = self._client.read_edit_buffer()
        try:
            preset = Preset.decode(blob)
        except PresetError as error:
            self._know(preset=None, ids=None)
            if not self._view.connected:
                raise
            log.warning("the loaded preset is not understood: %s", error)
            self._on_say(DAMAGED)
            return
        place = Place(now.setlist, now.preset, now.name)
        moved = was.place is None or was.preset is None or (place.setlist, place.number) != (was.place.setlist, was.place.number)
        saved = stored == (place.setlist, place.number) and not now.edited
        again = cause == "reconnect"
        differs = moved or (_at_rest(preset) != _at_rest(was.preset) if again else _content(preset) != _content(was.preset))
        gone = again and was.changed and not now.edited         # (no changes any more: loaded anew meanwhile, or stored)
        if gone and differs and not moved and (was.unsaved or any(ask() for ask in self.hooks.unsaved)):
            self._on_say(LOADED_ANEW)
        loaded = cause == "load" or (moved and not saved) or (cause == "reconnect" and differs)
        before, self._before = self._before, None
        if loaded:
            self._own_store = self._own_snapshot = self._stepped = None
            self._journal.clear()
            self._journal.stored()
            self._drag, self._settling = None, time.monotonic() + AFTER_LOAD
            self._know(looking=None, undo=replace(was.undo, loads=was.undo.loads + 1))
        elif before is not None:
            if _placed(was.preset) - _placed(before) - _placed(preset):
                self._on_say("The Floor did not take this change. The preset is as it was.")
                self._send(None, before)
                preset = before
            elif _content(before) != _content(preset):
                self._journal.add(BufferStep(before, preset))
        elif (cause is None or cause == "snapshot" and unread) and not saved and differs and not self._by_floor(now.edited):
            self._journal.add(BufferStep(was.preset, preset))
            self._stepped = was.preset
        elif cause == "own":
            self._journal.settle(was.preset, preset, rests=self._again is None)
            self._replaced = None if unseen else replaced or was.preset     # (two readings may have come before what was done by foot is told)
        elif cause == "snapshot" or saved:              # (after a store, too, the buffer can have what is not told yet)
            self._replaced = replaced or was.preset
        if saved or gone:
            self._journal.stored()
        elif stored == (place.setlist, place.number) and self._journal.may_be_later:     # (changed since)
            self._journal.lost()
        if saved:
            self._know(undo=replace(self._view.undo, saves=was.undo.saves + 1, saved_at=self._journal.at,
                                    saved_key=f"{place.setlist}:{place.number}"))
        ids = BlockIds.of(preset) if loaded or was.ids is None else was.ids.follow(was.preset, preset)
        # (a load just made is as stored, whatever the Floor calls it; a preset met at a connection is as the Floor says)
        left = was.left_unsaved
        if was.place is None or cause == "reconnect" and loaded:
            left = now.edited
        elif loaded or saved or gone:
            left = False
        self._know(place=place, preset=preset, ids=ids, changed=now.edited, left_unsaved=left, selected=preset.selection, loads=now.loads)
        if loaded and self._turned_in_load(turned):
            self._know(left_unsaved=True)
        if saved and was.place is not None:
            self._tell(self.hooks.saved, was.place, place)
        elif loaded:
            self._tell(self.hooks.loaded)
        if was.names is None or was.place is None or was.place.setlist != place.setlist:
            looked = was.looking                        # (a preset picked in the list of another setlist: its names are at hand)
            self._know(names=looked.names if looked and looked.state == "ok" and looked.setlist == place.setlist else None)
            if self._lists_in() == 0:
                self._read_lists()

    # -- the view
    def _now_is(self, preset: Preset, changed: bool = True) -> None:
        """The loaded preset after a change."""
        self._know(preset=preset, ids=self._view.ids.follow(self._view.preset, preset), changed=changed)
        self._know_undo()                               # (the view may be shown at any time: never without its undo)

    def _know(self, **changes: Any) -> None:
        self._view = replace(self._view, **changes)

    def _know_undo(self) -> None:
        journal = self._journal
        pending = self._before is not None              # (a step already: what is asked waits for the Floor's result)
        undo = replace(self._view.undo, can_undo=pending or journal.last is not None,
                       can_redo=not pending and journal.next is not None, at=journal.at + pending)
        unsaved = pending or journal.unsaved or self._view.left_unsaved
        if undo != self._view.undo or unsaved != self._view.unsaved:
            self._know(undo=undo, unsaved=unsaved)

    def _show(self) -> None:
        self._know_undo()
        self._shown_at = time.monotonic()
        if any(_differ(getattr(self._view, f.name), getattr(self._shown, f.name)) for f in fields(SessionView)):
            self._shown = self._view
            self._on_change(self._view)

    # -- the worker
    def _run(self) -> None:
        while not self._stop.is_set():
            self._guard(self._turn)
        self._guard(self._client.close)

    def _turn(self) -> None:
        if not self._view.connected:
            if not self._connect():
                self._show()
                self._stop.wait(self._pace.retry)
            return
        if self._due is None and (self._inbox.empty or time.monotonic() - self._shown_at >= self._pace.show):
            self._show()
        if self._due is None and self._again is not None and time.monotonic() >= self._again:
            self._due, self._cause = self._again, "own"
        lists = self._lists_in() if self._due is None and self._view.place is not None else None
        if lists == 0:
            self._read_lists()
            return
        until = self._again if self._due is None else self._due
        waiting = None if until is None else max(0.0, until - time.monotonic())
        waiting = lists if waiting is None or lists is not None and lists < waiting else waiting
        job = self._inbox.take(asks=self._due is None, timeout=waiting)
        if job:
            job()
            return
        if self._due is None:
            return
        try:
            self._read()
        except LinkLost:
            raise
        except FloorError as error:
            log.warning("reading the preset: %s", error)
            self._read_in(self._pace.retry)

    def _guard(self, job: Callable[[], None]) -> None:
        try:
            job()
        except LinkLost as error:
            self._lose(error)
        except AnswerTimeout as error:                  # it may have been done
            log.warning("%s", error)
            self._on_say("The Floor did not answer in time.")
            self._read_in(self._pace.settle if self._due is None else self._pace.done)
        except OtherPreset as error:
            log.info("%s", error)
            self._on_say(OTHER_NOW)
            self._read_in(0)
        except FloorError as error:
            log.warning("%s", error)
            self._on_say(NO_ROOM if getattr(error, "error", None) == ROOM_ERROR else "The Floor refused this.")
            self._read_in(0, "own")                     # (whatever was awaited does not come)
        except PresetError as error:
            log.warning("%s", error)
            self._on_say("This cannot be done with this preset.")
        except Exception:
            log.exception("a request or a notice failed")
            self._on_say("Something went wrong in the editor. Its log says more.")

    def _connect(self) -> bool:
        self._inbox.clear()
        self._echoes.clear()
        self._first.clear()
        try:
            self._client.connect()
            self._client.hello_librarian()
            self._know(firmware=self._firmware())
            self._cause = "reconnect"
            self._read()
            self._know(setlists=tuple(entry.name for entry in self._client.setlists()), irs=tuple(self._client.irs()))
        except Exception as error:                      # (a Floor that is starting can answer oddly: try again)
            log.info("no connection: %s", error, exc_info=not isinstance(error, (FloorError, PresetError)))
            self._client.close()
            self._know(connected=False, problem=_problem(error))
            return False
        self._know(connected=True, problem="")
        return True

    def _firmware(self) -> Any:
        try:
            return self._ask_firmware()
        except FloorError:
            raise
        except Exception:                               # (the presets are there without it)
            log.exception("the Floor's firmware is not known")
            return None

    def _lose(self, error: LinkLost) -> None:
        log.warning("the link is lost: %s", error)
        if self._before is not None and self._view.preset is not None and _content(self._before) != _content(self._view.preset):
            self._journal.add(BufferStep(self._before, self._view.preset))
        self._drag = self._due = self._cause = self._again = self._before = self._own_store = self._own_snapshot = self._stored = None
        self._written.clear()
        self._changing, self._turned, self._unread = False, [], False
        self._know(connected=False, names=None, looking=None, problem="The connection to the Floor is lost. The editor connects again by itself.")
        self._show()
        self._inbox.clear()


def _differ(one: Any, other: Any) -> bool:
    if isinstance(one, Preset):                         # (equal bytes would be told by writing them all)
        return one is not other
    return one != other


def _content(preset: Preset) -> Preset:
    """The preset without what follows by itself: an engine's number, the selection, the automatic labels, whether a snapshot is
    called used, and the current snapshot's copy of values and bypass."""
    used = ((10, 10, n, 0) for n in range(len(preset.value((10, 10)) or [])))
    for path in ((6,), *used, *((10, 10, preset.current_snapshot, key) for key in (2, 3))):
        if preset.value(path) is not None:
            preset = preset.replace(path, leaf(None))
    for grid, half, param in engines(preset):
        preset = preset.replace((*values_path(preset, grid, half), param), leaf(None))
    switches = preset.value((3, 8))
    return preset.replace((3, 8), node_of(edits.unlabelled((3, 8), switches))) if switches else preset


def _at_rest(preset: Preset) -> Preset:
    """The same without the values a pedal may move at any time."""
    for c in preset.controllers():
        if c.source in PEDALS and c.param is not None:
            path = (*values_path(preset, c.grid, c.half), c.param)
            if preset.value(path) is not None:
                preset = preset.replace(path, leaf(None))
    return _content(preset)


def _placed(preset: Preset) -> set:
    return {(block.grid, block.model) for block in preset.blocks()}


def _sound(preset: Preset) -> dict:
    """The blocks and their values, but for values a pedal may move at any time."""
    moved = moved_by_itself(preset)
    return {b.grid: (b.model, b.cab, b.enabled, *([None if (b.grid, half, n) in moved else v for n, v in enumerate(values)]
                                                  for half, values in enumerate((b.values, b.cab_values)))) for b in preset.blocks()}


DAMAGED = "The preset loaded on the Floor is damaged and cannot be shown. Choose another one on the Floor."
NO_FLOOR = ("No Helix Floor found. Is it switched on, and is its USB cable connected?"
            + (" A PC that never had a Line 6 editor gets the USB driver from the installer of HX Edit." if WINDOWS else ""))


def _problem(error: Exception) -> str:
    if isinstance(error, LinkBusy):
        return "Another program is using the Floor. Close HX Edit or the other editor."
    if isinstance(error, ForThePlayer):
        return str(error)
    if isinstance(error, FloorNotFound):
        return NO_FLOOR
    if isinstance(error, PresetError):
        return DAMAGED
    return "The Floor does not answer. Trying again."


def selecting(preset: Preset, grid: Optional[int]) -> Preset:
    """The preset with this place selected: the Floor takes the selection of a buffer that is written, and a block selected
    since the buffer was read is not in ours."""
    if grid is None or grid == preset.selection:
        return preset
    for path, value in (((6, 98), grid), ((6, 26), 0)):
        preset = preset.replace(path, leaf_like(preset.node(path), value))
    return preset
