"""Save As, and stored presets copied, pasted (over, before and after), moved and renamed: everything that writes a place other than the loaded one.

A write takes two requests. The first is only read and checked; it is answered by a question that names every place and
says what is lost there. "go" with that question's ticket does exactly what was asked, once. Just before each write the
place is read again: when it does not hold what the question said, nothing is written. What it holds is first copied to this
PC (kept.py). After the write it is read back.

Answers: {type: "places", what, ...} for the app's own windows (CONTRACT.md 7).
"""
from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Optional

from .area import Area
from .errors import FloorError, LinkLost
from .floorjobs import FloorJobs, JobBusy
from .kept import Kept
from .placeword import place_word
from .preset import Preset, PresetError
from .presetstore import damaged
from .protocol import PRESETS_PER_SETLIST
from .session import _sound
from .view import Place, SessionView

log = logging.getLogger(__name__)

SETLISTS = 8
WAIT = 2.0                                              # s for another job on the Floor to end: the session waits too
OTHER_LOADED = "Not saved: another preset was loaded on the Floor meanwhile. To save that one, close this and choose Save As again."
BAD_NAME = "A name has 1 to 16 letters, digits and signs, and no space at its end."
COPY_AGAIN = "Copy the presets again: the editor or the Floor was started anew since. Nothing was written."
COPY_CHANGED = "The presets on the Floor have changed while they were copied. Copy them again."
FOR_GOOD = "A place that has been used cannot be made empty again."
KEPT = "The editor keeps a copy of what is replaced on this PC."
NO_COPY = "The preset that is there could not be copied to this PC, so nothing was written."
WRITING = "Presets are being written to the Floor."
LOADED = "{} is loaded now. Load another preset first."
RENAME_LOADED = "{} is loaded now: close this window and press F2 to rename it."
DAMAGED = "{} is damaged. Replace it with another preset instead."
STALE = "Nothing was written: this was not asked, or it was asked again since."


class Stopped(Exception):
    """Why a write was not made, in words for the player."""


@dataclass(frozen=True)
class Write:
    """blob None: the edit buffer (Save As). old: what the place holds, None when it is empty."""
    setlist: int
    number: int
    name: str
    blob: Optional[bytes]
    old: Optional[bytes]
    old_name: str


@dataclass(frozen=True)
class Plan:
    ticket: str
    writes: tuple
    seen: Optional[tuple] = None                        # Save As: the preset it was asked for
    setlist: Optional[tuple] = None                     # a setlist's (number, name now, new name)
    moving: bool = False                                # presets move along: the writes go from the last place forwards
    order: bool = False                                 # only the order changes: all of it, or it is put back
    moves: tuple = ()                                   # the presets that then are elsewhere, or named otherwise: (before, after)


@dataclass
class Copying:
    """A copy being read, a place at a time."""
    asked: list                                         # as the page named them
    sources: list
    names: dict
    blobs: list = field(default_factory=list)
    changed: bool = False                               # one of them is written meanwhile


class PlacesArea(Area):
    """named(): a Save As has stored the loaded preset under the name the player gave there."""

    def __init__(self, kept: Optional[Kept], jobs: FloorJobs, named: Callable[[], None] = lambda: None):
        super().__init__()
        self._kept, self._jobs, self._named = kept, jobs, named
        self._plan: Optional[Plan] = None
        self._copied: list[tuple] = []                  # (place, name, blob) as they were when they were copied: whatever moves or is written since
        self._copying: Optional[Copying] = None         # the copy still being read; whatever is asked next ends it
        self._sent: list[Write] = []                    # the stored places that "go" has written to, or tried to
        self.asks = {"places:names": lambda value: self._answering(self._names, value), "places:copy": self._reading(self._copy), "places:saveAs": self._reading(self._save_as),
                     "places:paste": self._reading(self._paste), "places:insert": self._reading(self._insert),
                     "places:move": self._reading(self._move), "places:rename": self._reading(self._rename),
                     "places:renameSetlist": self._reading(self._rename_setlist), "places:go": self._go, "places:cancel": self._cancel}
        # (cut off, a move leaves presets missing)
        self.through = {"places:go": lambda job: self._jobs.work.ask(self.session, job, WRITING, "They are all written first.")}

    def attached(self) -> None:
        self.session.hooks.stored.append(self._stored_now)

    def _stored_now(self, setlist: int, number: int) -> None:
        """Session.hooks.stored."""
        if (copying := self._copying) and (setlist, number) in copying.sources:
            copying.changed = True

    def seen(self, view: SessionView) -> None:
        if not view.connected:
            self._copied = []                           # (another Floor may come)

    # -- what is asked
    def _reading(self, do: Callable[[dict], None]) -> Callable[[dict], None]:
        def ask(value: dict) -> None:
            self._copying = None
            self._answering(do, value)
        return ask

    def _answering(self, do: Callable, *given: Any) -> None:
        """Answers also when the Floor does not."""
        try:
            do(*given)
        except FloorError:
            self._no_answer()
            raise

    def _no_answer(self) -> None:
        self._copying = None
        self._answer("no", text="The Floor did not answer. Nothing was written.")

    def _names(self, value: dict) -> None:
        if _whole(value.get("setlist"), SETLISTS):
            self._show_names(value["setlist"])

    def _save_as(self, value: dict) -> None:
        self._plan, view, place = None, self.session.view, place_of(value)
        if place is None or view.preset is None:
            return
        if not self._good(value.get("name")):
            self._answer("no", text=BAD_NAME)
            return
        seen = place_of(value.get("seen"))
        if seen and seen != (view.place.setlist, view.place.number):
            self._answer("no", text=OTHER_LOADED)
            return
        write = Write(*place, value["name"], None, self._stored(*place), self._listed(place[0])[place[1]])
        self._ask((write,), f"Save this preset as \u201c{write.name}\u201d?", [self._lost(write)], "Save here",
                  (view.place.setlist, view.place.number, view.undo.loads))

    def _copy(self, value: dict) -> None:
        """from: places, in order. What they hold now is what a paste writes. Read one at a time: what else is asked goes between."""
        self._copied, sources = [], places_of(value.get("from"))
        if sources:
            self._copying = copying = Copying(value["from"], sources, {})
            copying.names = self._names_of(sources)
            self._copy_next(copying)

    def _copy_next(self, copying: Copying) -> None:
        if self._copying is not copying:
            return
        if not copying.changed:
            copying.blobs.append(self._stored(*copying.sources[len(copying.blobs)]))
        if not copying.changed and len(copying.blobs) < len(copying.sources):
            self.session.ask(lambda: self._answering(self._copy_next, copying), dropped=lambda: self._copying is copying and self._no_answer())
            return
        changed = copying.changed or self._names_of(copying.sources) != copying.names       # (at the unit; the last look)
        self._copying = None
        if changed or copying.changed:
            self._answer("no", text=COPY_CHANGED, again=True)
            return
        self._copied = [(place, copying.names[place], blob) for place, blob in zip(copying.sources, copying.blobs)]
        self._answer("copied", **{"from": copying.asked})

    def _names_of(self, places: list) -> dict:
        lists = {setlist: self._listed(setlist) for setlist in {place[0] for place in places}}
        return {(setlist, number): lists[setlist][number] for setlist, number in places}

    def _held(self, sources: list) -> bool:
        """Whether these are the places copied last; else that is said."""
        if [place for place, _, _ in self._copied] == sources:
            return True
        self._answer("no", text=COPY_AGAIN, again=True)
        return False

    def _paste(self, value: dict) -> None:
        """from: the places copied, in order; to: the first of the places in a row they go to."""
        self._plan = None
        sources, first = places_of(value.get("from")), place_of(value.get("to"))
        if first is None or not sources or not self._held(sources):
            return
        targets = [(first[0], first[1] + n) for n in range(len(sources))]
        if targets[-1][1] >= PRESETS_PER_SETLIST:
            self._answer("no", text=f"{len(sources)} presets do not fit from {self._where(*first)} on: the setlist ends at "
                                    f"{place_word(PRESETS_PER_SETLIST - 1)}.")
            return
        names = {first[0]: self._listed(first[0])}
        read = [(name, blob, target) for (_, name, blob), target in zip(self._copied, targets)]
        bad = [source for source, (_, blob, _) in zip(sources, read) if damaged(blob)]
        full = [(name, blob, target) for source, (name, blob, target) in zip(sources, read) if blob is not None and source not in bad]
        if not full:
            self._nothing_to_paste(bad)
            return
        loaded = self._loaded()
        if any(target == loaded for _, _, target in full):
            self._answer("no", text=LOADED.format(self._where(*loaded)))
            return
        writes = tuple(Write(*target, name, blob, self._stored(*target), names[target[0]][target[1]])
                       for name, blob, target in full)
        lines = [f"\u201c{write.name}\u201d to {self._lost(write)}" for write in writes]
        lines += self._left_out(bad)
        if count := sum(blob is None for _, blob, _ in read):
            lines.append(f"{count} of the copied places {'is' if count == 1 else 'are'} empty: nothing is written for it.")
        if loaded in sources and self.session.unsaved:
            lines.append("Of the loaded preset the stored one is pasted, without the changes that are not saved.")
        self._ask(writes, f"Paste {_presets(len(writes))}?", lines, "Paste")

    def _insert(self, value: dict) -> None:
        """Paste Before ("after": False) or Paste After the place "at": the presets from there on move along. An empty place
        takes up one step of the move, since no place can be made empty, and so does a damaged one: its bytes go nowhere else.
        What would be pushed off the end has to be blank.
        The writes go from the last place forwards, so whatever stops them, every preset is still somewhere."""
        self._plan = None
        sources, spot = places_of(value.get("from")), place_of(value.get("at"))
        if spot is None or not sources or not self._held(sources):
            return
        setlist, first = spot[0], spot[1] + (value.get("after") is True)
        if first + len(sources) > PRESETS_PER_SETLIST:
            self._answer("no", text=f"{_presets(len(sources))} do not fit there: the setlist ends at "
                                    f"{place_word(PRESETS_PER_SETLIST - 1)}.")
            return
        bad = [place for place, _, blob in self._copied if damaged(blob)]
        copied = [(name, blob) for place, name, blob in self._copied if blob is not None and place not in bad]
        if not copied:
            self._nothing_to_paste(bad)
            return
        names = self._listed(setlist)
        held = [(names[n], self._stored(setlist, n)) for n in range(first, PRESETS_PER_SETLIST)]
        gaps = [k for k, (_, blob) in enumerate(held) if blob is None or damaged(blob)][:len(copied)]
        moved = [(first + k, item) for k, item in enumerate(held) if k not in gaps]     # (from, what)
        after = copied + [item for _, item in moved]
        after, lost = after[:len(held)], moved[len(held) - len(copied):]
        for number, (name, blob) in lost:
            if blob is not None and not _blank(name, blob):
                self._answer("no", text=f"\u201c{name}\u201d at {self._where(setlist, number)} would be pushed off the end of the "
                                        "setlist. Nothing was written. Move it somewhere else first.")
                return
        writes = tuple(Write(setlist, first + k, name, blob, held[k][1], held[k][0])
                       for k, (name, blob) in reversed(list(enumerate(after)))
                       if blob is not None and not _already(name, blob, *held[k]))
        loaded = self._loaded()
        if any((write.setlist, write.number) == loaded for write in writes):
            self._answer("no", text=f"{self._where(*loaded)} is loaded now and would be written. Load a preset before "
                                    f"{self._where(setlist, first)} first.")
            return
        if not writes:
            self._answer("no", text="The setlist already reads like that: nothing to write.")
            return
        lines = [f"\u201c{name}\u201d is pasted at {self._where(setlist, first + k)}." for k, (name, _) in enumerate(copied)]
        lines += self._left_out(bad)
        lines += [f"The damaged preset at {place_word(first + k)} is replaced." for k in gaps if held[k][1] is not None]
        empty = [first + k for k in gaps if held[k][1] is None]
        blanks, moves = 0, []
        for position, (number, (name, blob)) in enumerate(moved[:len(held) - len(copied)]):
            to = first + len(copied) + position
            if to == number or blob is None:
                continue
            moves.append((Place(setlist, number, name), Place(setlist, to, name)))
            if _blank(name, blob):
                blanks += 1
            else:
                lines.append(f"\u201c{name}\u201d moves from {place_word(number)} to {place_word(to)}.")
        if blanks:
            lines.append(f"{blanks} blank \u201cNew Preset\u201d {'place moves' if blanks == 1 else 'places move'} along too.")
        if lost:
            lines.append(f"Pushed off the end: the blank \u201cNew Preset\u201d at {', '.join(place_word(n) for n, _ in lost)}.")
        elif empty:
            lines.append(f"The empty place at {', '.join(map(place_word, empty))} takes up the move: "
                         "nothing is pushed off.")
        if loaded in sources and self.session.unsaved:
            lines.append("Of the loaded preset the stored one is pasted, without the changes that are not saved.")
        self._ask(writes, f"Paste {_presets(len(copied))} {'after' if value.get('after') is True else 'before'} "
                          f"{self._where(*spot)}?", lines, "Paste", moving=True, moves=moves)

    def _move(self, value: dict) -> None:
        """from: places of one setlist, which go before ("after": False) or behind the place "at", in the order they have now.
        No place is spare, so the presets moved are off the Floor for a moment (their copies are on this PC): the others go
        first, each to a place already copied, then those moved."""
        self._plan = None
        sources, spot = places_of(value.get("from")), place_of(value.get("at"))
        if spot is None or not sources or len(set(sources)) < len(sources) or {s for s, _ in sources} != {spot[0]}:
            return
        setlist, picked = spot[0], sorted(number for _, number in sources)
        cut = spot[1] + (value.get("after") is True)
        order = [n for n in range(cut) if n not in picked] + picked + [n for n in range(cut, PRESETS_PER_SETLIST) if n not in picked]
        going = {source: to for to, source in enumerate(order) if source != to}
        if not going:
            self._answer("no", text="They are there already: nothing to move.")
            return
        loaded = self._loaded()
        if loaded[0] == setlist and loaded[1] in going:
            self._answer("no", text=f"{self._where(*loaded)} is loaded now and would move. Load a preset outside "
                                    f"{place_word(min(going))} to {place_word(max(going))} first.")
            return
        names = self._listed(setlist)
        held = {n: (names[n], self._stored(setlist, n)) for n in sorted(going)}
        empty = next((n for n, (_, blob) in held.items() if blob is None), None)
        if empty is not None:
            self._answer("no", text=f"{self._where(setlist, empty)} is empty and would have to move: {FOR_GOOD[0].lower()}{FOR_GOOD[1:]}")
            return
        if bad := [n for n, (_, blob) in held.items() if damaged(blob)]:
            self._answer("no", text=f"{self._where(setlist, bad[0])} is damaged and would have to move. Replace it with another preset first.")
            return
        others = [n for n in going if n not in picked]
        steps = sorted(n for n in others if going[n] < n) + sorted((n for n in others if going[n] > n), reverse=True)
        writes = tuple(Write(setlist, going[n], *held[n], held[going[n]][1], held[going[n]][0])
                       for n in steps + [n for n in picked if n in going]
                       if not _already(*held[n], *held[going[n]]))
        if not writes:
            self._answer("no", text="The setlist already reads like that: nothing to write.")
            return
        lines = [f"\u201c{held[n][0]}\u201d moves from {place_word(n)} to {place_word(going[n])}." for n in picked if n in going]
        if others:
            lines.append(f"{_presets(len(others))} between {'makes' if len(others) == 1 else 'make'} room.")
        self._ask(writes, f"Move {_presets(len(picked))} {'after' if value.get('after') is True else 'before'} "
                          f"{self._where(*spot)}?", lines, "Move", order=True,
                  moves=[(Place(setlist, n, held[n][0]), Place(setlist, going[n], held[n][0])) for n in going])

    def _rename(self, value: dict) -> None:
        self._plan, place = None, place_of(value)
        if place is None:
            return
        if not self._good(value.get("name")):
            self._answer("no", text=BAD_NAME)
            return
        if place == self._loaded():
            self._answer("no", text=RENAME_LOADED.format(self._where(*place)))
            return
        name, blob = self._listed(place[0])[place[1]], self._stored(*place)
        if blob is None:
            self._answer("no", text=f"{self._where(*place)} is empty: there is nothing to rename.")
            return
        if damaged(blob):
            self._answer("no", text=DAMAGED.format(self._where(*place)))
            return
        self._ask((Write(*place, value["name"], blob, blob, name),), f"Rename \u201c{name}\u201d to \u201c{value['name']}\u201d?",
                  [f"The preset at {self._where(*place)} is written again with the new name."], "Rename",
                  moves=[(Place(*place, name), Place(*place, value["name"]))])

    def _rename_setlist(self, value: dict) -> None:
        self._plan, number, new = None, value.get("setlist"), value.get("name")
        if not _whole(number, SETLISTS):
            return
        if not self._good(new):
            self._answer("no", text=BAD_NAME)
            return
        old = self._setlist_name(number)
        self._plan = Plan(secrets.token_hex(16), (), setlist=(number, old, new))
        self._answer("ask", ticket=self._plan.ticket, title=f"Rename the setlist \u201c{old}\u201d to \u201c{new}\u201d?",
                     lines=["Only its name changes: its presets stay as they are."], button="Rename")

    def _setlist_name(self, number: int) -> str:
        return self.session.client.setlists()[number].name

    def _renamed(self, setlist: tuple) -> None:
        number, old, new = setlist
        ok, text = False, "Something went wrong in the editor. Its log says more."
        try:
            if self._setlist_name(number) != old:
                text = "The setlist has another name since you were asked. Nothing was written."
            else:
                self.session.rename_setlist(number, new)
                names = [entry.name for entry in self.session.client.setlists()]
                ok = names[number] == new
                text = "" if ok else "The Floor did not take this name."
                self._answer("setlists", setlists=names)
        except FloorError:
            text = "The Floor did not confirm the new name. Look at the setlists before you go on."
            raise
        finally:
            self._answer("done", ok=ok, text=text)

    def _cancel(self, _: Any) -> None:
        self._plan = self._copying = None

    # -- what is done
    def _go(self, value: dict) -> None:
        plan, self._plan = self._plan, None
        if plan is None or value.get("ticket") != plan.ticket:
            self._answer("done", ok=False, text=STALE)
            return
        if plan.setlist is not None:
            self._renamed(plan.setlist)
            return
        if plan.seen:                                   # (Save As is no job of the Floor's librarian)
            self._write(plan)
            return
        try:
            with self._jobs.asked(), self._jobs.irs(WAIT):
                self._write(plan)
        except JobBusy as busy:
            self._answer("done", ok=False, text=f"{busy} Nothing was written.")

    def _write(self, plan: Plan) -> None:
        self._sent = []
        done, why = 0, "Something went wrong in the editor. Its log says more."
        try:
            for write in plan.writes:
                if write.blob is None:
                    self._store(plan, write)
                else:
                    self._put(write)
                done += 1
                self._answer("progress", done=done, of=len(plan.writes))
            names = self._show_names(plan.writes[0].setlist)
            wrong = [write for write in plan.writes if names[write.number] != write.name]
            if wrong:
                raise Stopped(f"The Floor did not take the name of {self._where(wrong[0].setlist, wrong[0].number)}.")
            why = ""
        except Stopped as stopped:
            why = str(stopped)
        except FloorError as error:
            log.warning("a stored place: %s", error)
            why = f"The Floor did not confirm {self._where(write.setlist, write.number)}. Look at that place before you go on."
            raise                                       # (the session looks after the link)
        finally:
            some = f" {done} of {len(plan.writes)} were written." if why and len(plan.writes) > 1 else ""
            if why and plan.order:
                some = " " + self._put_back(self._sent) if self._sent else ""
            elif why and plan.moving and done:
                last = plan.writes[done - 1]
                some += (f" From {self._where(last.setlist, last.number)} on the presets are in their new places; before it they "
                         f"are as they were, so \u201c{last.name}\u201d is there twice. No preset is gone.")
            self._answer("done", ok=not why, text=why + some)
            there = plan.writes[done - 1].number if plan.moving and done else PRESETS_PER_SETLIST
            if moved := [move for move in plan.moves if not why or move[1].number >= there]:
                self.session.moved(moved)
            # (one that was loaded at the unit just before it was written)
            self.session.written((write.setlist, write.number) for write in self._sent)

    def _store(self, plan: Plan, write: Write) -> None:
        if not self.session.save(plan.seen, Place(write.setlist, write.number, write.name), lambda: self._ready(write)):
            raise Stopped("The preset was not saved there.")
        self._named()

    def _put(self, write: Write) -> None:
        now = self.session.client.current()
        if (now.setlist, now.preset) == (write.setlist, write.number):
            raise Stopped(LOADED.format(self._where(write.setlist, write.number)))

        def still() -> None:
            self._ready(write)
            if write not in self._sent:
                self._sent.append(write)
        self.session.client.write_stored_preset(write.setlist, write.number, write.name, write.blob, still)
        blob = self._stored(write.setlist, write.number)
        if blob is None or not _same(blob, write.blob):
            raise Stopped(f"What the Floor now has at {self._where(write.setlist, write.number)} is not what was sent. "
                          "The preset that was there is kept on this PC.")

    def _put_back(self, writes: list) -> str:
        """The places written by a move that stopped, back to what they held; what to tell the player. The last of writes
        may have reached the Floor, or not, or not whole. A place of the others that holds something else by now is not
        touched; what cannot be put back does not keep the rest from it."""
        left = []
        try:
            names = self._listed(writes[0].setlist)
            for write in reversed(writes):
                try:
                    self._put_one_back(write, names[write.number], write is writes[-1])
                except LinkLost:
                    raise
                except (Stopped, FloorError) as error:
                    log.error("%d:%d could not be put back: %s", write.setlist, write.number, error)
                    left.append(write)
            now = self._show_names(writes[0].setlist)
            left += [write for write in writes if write not in left and now[write.number] != write.old_name]
        except FloorError as error:
            log.error("a move could not be put back: %s", error)
            left = writes
        if not left:
            return "The presets were put back as they were."
        lost = ", ".join(f"\u201c{write.old_name}\u201d" for write in left)
        return f"The presets could not be put back. Look for {lost}: a copy of each is in {self._kept.folder if self._kept else 'no folder'}."

    def _put_one_back(self, write: Write, name: str, last: bool) -> None:
        now = self._stored(write.setlist, write.number)
        if now == write.old and name == write.old_name:
            return
        if not last and (now is None or not _same(now, write.blob)):
            raise Stopped("not ours")

        def still() -> None:
            if self._stored(write.setlist, write.number) != now:
                raise Stopped("not ours")
        self.session.client.write_stored_preset(write.setlist, write.number, write.old_name, write.old, still)
        if self._stored(write.setlist, write.number) != write.old:
            raise Stopped("not taken")

    def _ready(self, write: Write) -> None:
        """The place still holds what the question said, and a copy of that is on this PC."""
        blob = self.session.client.read_stored_preset(write.setlist, write.number, write.old_name)
        if blob != write.old:
            raise Stopped(f"{self._where(write.setlist, write.number)} has changed since you were asked. Nothing was written there.")
        if blob is None:
            return
        try:
            if self._kept is None:
                raise OSError("no folder for the copies")
            self._kept.keep(write.setlist, write.number, write.old_name, blob)
        except OSError as error:
            log.error("no copy of a stored preset: %s", error)
            raise Stopped(NO_COPY) from None

    # -- to the app's windows
    def _answer(self, what: str, **more: Any) -> None:
        # (sent whether or not the Workbench is there: the app takes these for Save As, which waits for the end of a write)
        self.send({"type": "post", "page": "workbench", "message": {"type": "places", "what": what, **more}})

    def _show_names(self, setlist: int) -> list:
        names = self._listed(setlist)
        self._answer("names", setlist=setlist, names=names)
        return names

    def _ask(self, writes: tuple, title: str, lines: list, button: str, seen: Optional[tuple] = None, moving: bool = False,
             order: bool = False, moves: Iterable = ()) -> None:
        self._plan = Plan(secrets.token_hex(16), writes, seen, moving=moving, order=order, moves=tuple(moves))
        if any(write.old is None for write in writes):
            lines = [*lines, FOR_GOOD]
        if any(write.old is not None for write in writes):
            lines = [*lines, KEPT]
        self._answer("ask", ticket=self._plan.ticket, title=title, lines=lines, button=button)

    # -- places
    def _listed(self, setlist: int) -> list:
        return [entry.name for entry in self.session.client.preset_names(setlist)]

    def _stored(self, setlist: int, number: int) -> Optional[bytes]:
        return self.session.client.read_stored_preset(setlist, number)

    def _loaded(self) -> tuple[int, int]:
        now = self.session.client.current()
        return now.setlist, now.preset

    def _good(self, name: Any) -> bool:
        return isinstance(name, str) and bool(self.rules.PRESET_NAME.fullmatch(name)) and name == name.strip()

    def _lost(self, write: Write) -> str:
        where = self._where(write.setlist, write.number)
        if write.old is None:
            return f"{where}, which is empty."
        return f"{where}. It replaces {'the damaged ' if damaged(write.old) else ''}\u201c{write.old_name}\u201d."

    def _left_out(self, bad: list) -> list[str]:
        return [f"{self._where(*place)} is damaged: it is not pasted." for place in bad]

    def _nothing_to_paste(self, bad: list) -> None:
        self._answer("no", text=DAMAGED.format(self._where(*bad[0])) if bad else "The copied places are empty: there is nothing to paste.")

    def _where(self, setlist: int, number: int) -> str:
        names = self.session.view.setlists
        return f"{place_word(number)} in {names[setlist] if setlist < len(names) else f'setlist {setlist + 1}'}"


def _presets(count: int) -> str:
    return "1 preset" if count == 1 else f"{count} presets"


def _whole(value: Any, below: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < below


def place_of(value: Any) -> Optional[tuple[int, int]]:
    """{setlist, number}"""
    if isinstance(value, dict) and _whole(value.get("setlist"), SETLISTS) and _whole(value.get("number"), PRESETS_PER_SETLIST):
        return value["setlist"], value["number"]
    return None


def places_of(value: Any) -> list:
    """[{setlist, number}, ...]; [] when one of them is no place, or there are more than a setlist has."""
    places = [place_of(place) for place in value] if isinstance(value, list) and len(value) <= PRESETS_PER_SETLIST else []
    return [] if None in places else places


def _already(name: str, blob: bytes, there: str, held: Optional[bytes]) -> bool:
    """The place holds it: nothing to write. Only the very same, or two blank places: presets that merely sound alike differ."""
    return held is not None and name == there and (blob == held or _blank(name, blob) and _blank(there, held))


def _blank(name: str, blob: bytes) -> bool:
    """A "New Preset" with no blocks."""
    try:
        return name == "New Preset" and not Preset.decode(blob).blocks()
    except PresetError:
        return False


def _same(one: bytes, other: bytes) -> bool:
    """Equal, but for what the Floor writes its own way."""
    if one == other:
        return True
    try:
        a, b = Preset.decode(one), Preset.decode(other)
    except PresetError:
        return False
    return _sound(a) == _sound(b) and [(s.name, s.bypass) for s in a.snapshots()] == [(s.name, s.bypass) for s in b.snapshots()]
