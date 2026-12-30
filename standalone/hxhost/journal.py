"""Undo and redo: the steps made on the loaded preset, and the position the pages tell a changed preset by."""
from __future__ import annotations

import time
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Optional, Union

from .edits import Command, Edit, made, recalled
from .preset import Preset, PresetError, raw_of

MOST = 200


@dataclass(frozen=True)
class SnapshotStep:
    """Another snapshot was chosen."""
    before: int
    after: int


@dataclass(frozen=True)
class BufferStep:
    """A change only seen by reading the preset again: made at the unit, or by a command that did more than was known."""
    before: Preset
    after: Preset


@dataclass(frozen=True)
class OwnStep:
    """A change kept on this PC, no part of the preset: a look."""
    back: Callable[[], None]
    forth: Callable[[], None]


Step = Union[Edit, SnapshotStep, BufferStep, OwnStep]


def _of_a_value(step: Edit) -> bool:
    return bool(step.do_command) and step.do_command.name in ('set_value', 'set_bypass')


def _value(command: Command) -> Any:
    return command.args['on' if command.name == 'set_bypass' else 'value']


def with_value(command: Command, value: Any) -> Command:
    return replace(command, args={**command.args, 'on' if command.name == 'set_bypass' else 'value': value})


def _had(waiting: dict, step: Edit, back: bool) -> Optional[tuple]:
    """Whether the echo of this step's end, or of its undo, is still to come: (what the Floor had there before those of its values
    that are to come,). They are taken out of waiting."""
    end, start = (step.undo_command, step.do_command) if back else (step.do_command, step.undo_command)
    args = end.args
    values = waiting.get(('bypass', args['block']) if end.name == 'set_bypass' else ('value', args['block'], 0, args['param']), [])
    at = next((n for n in reversed(range(len(values))) if values[n][0] == _value(end)), None)
    if at is None:
        return None
    while at and values[at][1] != _value(start) and values[at - 1][0] == values[at][1]:
        at -= 1
    had = values[at][1]
    del values[at:]
    return had,


def joined(first: Edit, second: Edit) -> Edit:
    """Two edits of the same value, one after the other, as one."""
    changes: dict = {}
    for path, before, after in first.changes + second.changes:
        changes[path] = (changes[path][0] if path in changes else before, after)
    kept = tuple((path, *ends) for path, ends in changes.items() if raw_of(ends[0]) != raw_of(ends[1]))
    return replace(first, changes=kept, do_command=second.do_command)


class Journal:
    """at: one up for each step and redo, one down for each undo. A load empties the history and leaves it. moves: one up for each of
    these, and for each value that joins a step. unsaved: whether the preset is another than the stored one, by the steps between them;
    which snapshot is chosen does not count, nor a change kept on this PC."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._done: list[Step] = []
        self._undone: list[Step] = []
        self._token: Optional[Hashable] = None
        self._until = 0.0
        self._open: dict = {}                           # id(step): (the step, the preset as made here), until settled at rest
        self.at = self.moves = 0
        self._stored: Optional[int] = 0                 # how many steps were done at what is stored; None: no undo or redo leads there

    @property
    def last(self) -> Optional[Step]:
        """What undo takes back."""
        return self._done[-1] if self._done else None

    @property
    def next(self) -> Optional[Step]:
        """What redo makes again."""
        return self._undone[-1] if self._undone else None

    @property
    def steps(self) -> tuple:
        return (*self._done, *self._undone)

    @property
    def unsaved(self) -> bool:
        return self._stored is None or self._changed_between()

    @property
    def may_be_later(self) -> bool:
        """Whether the last step counts as stored and has no echo that would tell whether it was made before the store."""
        return self._stored == len(self._done) and (isinstance(self.last, BufferStep) or isinstance(self.last, Edit) and not _of_a_value(self.last))

    def _changed_between(self) -> bool:
        done = len(self._done)
        between = self._done[self._stored:] if self._stored <= done else self._undone[done - self._stored:]
        return any(not isinstance(step, (SnapshotStep, OwnStep)) for step in between)

    def stored(self, later: Sequence = (), known: Optional[Preset] = None) -> None:
        """The preset as it is now is the stored one, or as it was before the `later` of our steps (known: with them). What comes
        is a step of its own."""
        self._stored = len(self._done) + sum(1 if back else -1 for _, back, _ in later)
        if later and not later[-1][1] and later[-1][2] != _value(later[-1][0].undo_command):
            edit, _, had = later[-1]                    # (stored in the middle of a drag: two steps)
            start = made(known, edit.undo_command).do(known)
            first = made(start, with_value(edit.do_command, had))
            self._done[self._stored:self._stored + 1] = [first, made(first.do(start), edit.do_command)]
            self._stored += 1
            self.at += 1
        self.cut()

    def lost(self) -> None:
        """What is stored is none of the steps."""
        self._stored = None

    def amend(self, change: Callable[[Step], Optional[Step]], but: tuple = ()) -> None:
        """Each step but those becomes change(step); a None empties the history."""
        same = {id(step) for step in but}
        done, undone = ([step if id(step) in same else change(self._closed(step)) for step in steps] for steps in (self._done, self._undone))
        self.cut()
        if None in done or None in undone:
            self.clear()
        else:
            self._done, self._undone = done, undone

    def later(self, waiting: dict) -> list:
        """Of the last values and bypasses set, undone or made again here, the ones the Floor took only after what it tells now:
        their echoes are among waiting (Echoes.waiting()). [(step, whether undone, what the Floor had there)], the last first."""
        done, undone, found = list(self._done), list(self._undone), []
        while True:
            for steps, others, back in ((undone, done, True), (done, undone, False)):
                step = steps[-1] if steps else None
                if isinstance(step, Edit) and _of_a_value(step) and (had := _had(waiting, step, back)):
                    found.append((step, back, *had))
                    steps.pop()
                    if back:                            # (it was done before it was undone)
                        others.append(step)
                    break
            else:
                return found
            if not back and had[0] != _value(step.undo_command):
                return found                            # (a drag the Floor took in part: what lies before it was before)

    def add_under(self, step: SnapshotStep, later: list, known: Preset, token: Optional[Hashable] = None) -> Preset:
        """A snapshot chosen before the `later` of our steps: what the Floor took before it is a step under it, the rest lies over
        it, each made on that snapshot. known: the preset with all of them; gives the one with the snapshot. token: the last one's."""
        over, place = [], self._stored
        for edit, back, had in later:
            over.append(edit.undo_command if back else edit.do_command)
            known = made(known, with_value(over[-1], had)).do(known)
            if back:
                self.redone()
                continue
            self._done.pop()
            self.at -= 1
            if had != _value(edit.undo_command):
                start = made(known, edit.undo_command).do(known)
                self._done.append(made(start, with_value(edit.do_command, had)))
                self.at += 1
        under = len(self._done)
        if place is not None and place > under:         # (it was stored with some of these done: found again below)
            self._stored = None
        self.add(step)
        known, kept = recalled(known, step.after), []
        for n, command in enumerate(reversed(over), 1):
            edit = made(known, command)
            kept.append(not edit.empty)
            if not edit.empty:
                self.add(edit, token if n == len(over) else None)
                known = edit.do(known)
        if place is not None and under < place <= under + len(over) and not any(back for _, back, _ in later):
            self._stored = len(self._done) - sum(kept[place - under:])
        return known

    def add_told(self, step: Edit, later: list, token: Optional[Hashable] = None, within: float = float('inf')) -> None:
        """A change at the unit, told now: under the `later` of our steps, which the Floor took after it. One of the same value, an undo
        among them or a store before them stays below it."""
        def of(one: Edit) -> tuple:
            return tuple(one.do_command.args.get(key) for key in ('block', 'param')) if one.do_command else ()
        over = []
        for one, back, had in later:
            if back or had != _value(one.undo_command) or of(one) == of(step):
                break
            over.insert(0, one)
        under = len(self._done) - len(over)
        if not over or self._stored is not None and self._stored > under:
            self.add(step, token, within)
            return
        last = self._token, self._until
        del self._done[under:]
        self._token = None
        self.add(step)
        self._done += over
        self._token, self._until = last

    def add_before_snapshot(self, step: Step, snapshot: int) -> None:
        """What was done at the unit just before the snapshot that was asked for here, the last step, undo or redo."""
        last, following = self.last, self.next
        if isinstance(last, SnapshotStep) and last.after == snapshot:
            if self._stored == len(self._done):         # (a snapshot is no change)
                self._stored -= 1
            self._done.pop()
            self.at -= 1
        elif isinstance(following, SnapshotStep) and following.before == snapshot:
            self.redone()
            last = SnapshotStep(following.after, following.before)
        else:
            last = None
        self.add(step)
        if last is not None:
            self.add(last)

    def _closed(self, step: Step) -> Step:
        """The step, as the two presets where it is still to be settled."""
        _, made = self._open.pop(id(step), (None, None))
        try:
            return BufferStep(step.undo(made), made) if made else step
        except PresetError:
            return step

    def add(self, step: Step, token: Optional[Hashable] = None, within: float = float('inf')) -> None:
        """An Edit whose token is that of the step before it, made no more than `within` seconds after it, becomes one
        with it; the step goes when nothing is left of it."""
        now = self._clock()
        self.moves += 1
        if token is not None and token == self._token and now <= self._until and self._done:
            self._done[-1] = joined(self._done[-1], step)
            if self._done[-1].empty:
                self._done.pop()
                self.at -= 1
                token = None
        else:
            if self._stored is not None and self._stored > len(self._done):      # (the steps that lead there are gone now)
                self._stored = None if self._changed_between() else len(self._done)
            over = max(0, len(self._done) + 1 - MOST)
            if self._stored is not None and over > self._stored:
                self._stored = 0 if not any(not isinstance(s, (SnapshotStep, OwnStep)) for s in self._done[self._stored:over]) else None
            elif self._stored is not None:
                self._stored -= over
            self._done = self._done[over:] + [step]
            self._undone = []
            if self._open:
                self._open = {id(step): self._open[id(step)] for step in self._done if id(step) in self._open}
            self.at += 1
        self._token, self._until = token, now + within

    def wait(self, known: Preset, again: bool = False) -> None:
        """The last step is still to be settled: known is the preset after it, as it was made here. again: an undo came back to
        it, and one that waits already goes on as it is."""
        if isinstance(self.last, Edit) and not _of_a_value(self.last) and not (again and id(self.last) in self._open):
            self._open[id(self.last)] = self.last, known

    def settle(self, known: Preset, floors: Preset, rests: bool = False) -> None:
        """The Floor made the last step its own way (known: as it was made here): where undo would not know its work again,
        the step becomes the two presets. rests: nothing more of it is to come. What was done before that lies over the step:
        it is settled when the undo has come back to it."""
        if isinstance(self.last, BufferStep) and self.last.after == known:
            self._done[-1] = replace(self.last, after=floors)
        if not isinstance(self.last, Edit) or _of_a_value(self.last):
            return                                      # (a value is set again whatever else has changed)
        _, made = self._open.get(id(self.last), (None, known))
        for before in (floors, known, made):
            try:
                back = self.last.undo(before)
            except PresetError:                         # (more has changed since)
                continue
            if before is not floors:
                self._open.pop(id(self.last), None)
                self._done[-1] = BufferStep(back, floors)
            elif rests:
                self._open.pop(id(self.last), None)
            return

    def cut(self) -> None:
        """The next step is one of its own, whatever its token."""
        self._token = None

    def undone(self) -> None:
        self.moves += 1
        self._undone.append(self._done.pop())
        self.at -= 1
        self._token = None

    def redone(self) -> None:
        self.moves += 1
        self._done.append(self._undone.pop())
        self.at += 1
        self._token = None

    def clear(self) -> None:
        self._stored = None if self.unsaved else 0
        self._done, self._undone, self._token = [], [], None
        self._open.clear()
