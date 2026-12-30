"""What the Level page's work (src/nam_level_flow.py) asks of the editor, by our session: which preset and snapshot is on, its
inputs and outputs onto USB for measuring and back, and the final outputs' Level. Numbers of inputs and outputs are HX Edit's lists'."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

from . import edits_assign as assign
from . import edits_route as route
from .edits import Edit, set_value, unlabelled, values_path
from .onworker import on_worker
from .placeword import place_word
from .preset import Preset
from .presetstore import damaged
from .protocol import Source
from .session import PEDALS, _sound

USB_78, USB_12 = 16, 10                                 # an input's source, an output's target
INTO_PATH_2 = (2, 3, 4)
OWN_INPUT_B, OWN_OUTPUT_B = (3, 4), (2, 4)              # topologies
KEYS = ("gain", "pan")
LOWEST, HIGHEST, MOST = -120.0, 20.0, 12.0              # dB; the most one change may be
MEASURING = "Not saved: Level is measuring this preset. Save it when that is done, or close Level first."
UNSAVED = "Save or undo your changes to this preset first."
CHANGED = "Preset {} was changed meanwhile. Save or undo that first."
HALF = " The new Level is in it too, not saved."
MOVED = "Another preset was chosen meanwhile."
WAIT = 20.0                                             # s for the session to do one thing


class LevelRefused(Exception):
    """In words for the player."""


@dataclass
class _Job:
    """An Apply or an Undo of several presets, for as long as runs(). total: how many. at: (setlist, number) that may be loaded, and
    where a load of ours goes. mark: Session.moves when we last looked, None after a load of ours,
    which empties the history; loads: the load our Level went into; ours: the preset as we left it, None after a load."""
    runs: Callable[[], bool]
    total: int
    back: bool
    at: set
    mark: Optional[int]
    ours: Optional[Preset]
    loads: Optional[int] = None
    saved: int = 0
    just_saved: bool = False
    stopped: str = ""

    def done(self) -> str:
        """What is done so far, in words."""
        what = "have their old levels back" if self.back else "are changed and saved"
        if self.saved == self.total:
            return f"All {self.total} {what}." if self.total > 1 else "Its Level is saved."
        return f"{self.saved} of {self.total} presets {what}." if self.saved else "No preset was saved."


class LevelDesk:
    """session(): the session.Session. shown: the PageState (names of blocks and values to places). Called as LevelFlow calls its
    command, from any thread but the session's."""

    def __init__(self, session: Callable[[], Any], shown: Callable[[], Any]):
        self._session, self._shown = session, shown
        self._measured: Optional[dict] = None           # what measuring changed, to be put back
        self._undo: Optional[dict] = None               # what the last Apply changed
        self._saves = 0                                 # (a knob turned just after a store hides it from the session's own count)
        self._job: Optional[_Job] = None
        self.half: Optional[dict] = None                # the last change of an Apply or Undo: {preset, levels it gives, back}
        self._looked: Optional[tuple] = None            # what _mark() was when _unsaved() was last asked
        self._clean: Optional[tuple] = None             # the load, position and last step at which a scan met a preset without unsaved changes

    def __call__(self, action: str, **data: Any) -> dict:
        return self._on_worker(lambda: getattr(self, "_" + action)(data))

    def no_save(self) -> str:
        """Hooks.no_save: while the loaded preset's inputs and outputs are on USB for measuring. On the session's worker."""
        return MEASURING if self._measured and self._view.place and self._is_on(self._measured["preset"]) else ""

    def load(self, number: int) -> None:
        """A preset of the present setlist, for LevelFlow's load_preset."""
        self._on_worker(lambda: self._load(int(number)))

    def _on_worker(self, do: Callable[[], Any]) -> Any:
        return on_worker(self._session(), do, WAIT, LevelRefused)

    def begin(self, total: int, back: bool, runs: Callable[[], bool]) -> None:
        """An Apply, or with `back` its Undo, that loads and stores presets begins: LevelRefused while the loaded one has changes that
        are not saved. Until it ends each load, change and store looks first whether the player did something meanwhile; then it stops
        and leaves him where he is."""
        def look() -> None:
            self._job = None
            if self._preset is not None and self._unsaved():
                raise LevelRefused(UNSAVED)
            place = self._view.place
            self._job = _Job(runs, total, back, {(place.setlist, place.number)}, self._session().moves, self._preset)
        self._on_worker(look)

    def still_unsaved(self) -> bool:
        """Whether what an Apply was refused for is there still."""
        return self._on_worker(lambda: self._preset is not None and self._unsaved())

    def moved_on(self) -> bool:
        """Whether that is to be asked anew: something was done since. Quick, on the session's worker."""
        return self._looked != self._mark()

    def _mark(self) -> tuple:
        return self._view.undo.loads, self._session().moves, self._view.changed, self._session().marked

    def end(self) -> None:
        """What begins now looks at nothing: a scan, or a change of the loaded preset that is not stored."""
        self._job = None

    # -- the player's own changes. All that follows runs on the session's worker
    def _unsaved(self) -> bool:
        """Whether a load would lose something. The Floor calls a preset changed too whose routing a scan has put back, one with
        everything undone, one a pedal has moved and one on another snapshot."""
        session, view = self._session(), self._view
        self._looked = self._mark()
        if not session.unsaved or self._as_scanned():
            return False
        if view.left_unsaved or any(ask() for ask in session.hooks.unsaved):
            return True
        blob = session.client.read_stored_preset(view.place.setlist, view.place.number)
        if blob is None or damaged(blob):
            return True
        stored, now = Preset.decode(blob), Preset.decode(session.client.read_edit_buffer())
        return not _same(stored, now) or self._set_by_hand(stored, now)

    def _set_by_hand(self, stored: Preset, now: Preset) -> bool:
        """Whether a value that a pedal moves too is not the stored one, and stands where a step of the player's has put it."""
        pedalled = {_path(now, c) for c in now.controllers() if c.param is not None and c.source in PEDALS}
        return any(path in pedalled and _near(now.value(path)) != _near(stored.value(path))
                   and _near(now.value(path)) in [_near(end.plain()) for end in ends if end is not None]
                   for step in self._session().steps if isinstance(step, Edit) for path, *ends in step.changes)

    def _now(self) -> tuple:
        return self._view.undo.loads, self._view.undo.at, self._session().last_step

    def _as_scanned(self) -> bool:
        """The step itself is looked at: after an undo another change comes to the same position."""
        return self._clean is not None and self._clean[:2] == self._now()[:2] and self._clean[2] is self._now()[2] \
            and not any(ask() for ask in self._session().hooks.unsaved)

    def _several(self) -> Optional[_Job]:
        return self._job if self._job and self._job.runs() else None

    def _stop(self, job: _Job, why: str) -> None:
        """What is seen first is what is said, whatever is still asked for after it."""
        job.stopped = job.stopped or f"{why} {job.done()}"
        raise LevelRefused(job.stopped)

    def _still_there(self, job: _Job) -> None:
        now = self._session().client.current()          # (the view hears of it a little later)
        if job.stopped or (now.setlist, now.preset) not in job.at:
            self._stop(job, MOVED)

    def _still_ours(self, job: _Job) -> None:
        """Nothing in the loaded preset is the player's."""
        self._still_there(job)
        view, session = self._view, self._session()
        ours, known = job.loads in (None, view.undo.loads), job.ours or self._preset
        stepped = session.steps if job.mark is None else session.moves != job.mark
        if not ours or stepped or any(ask() for ask in session.hooks.unsaved) \
                or not self._alike(known, Preset.decode(session.client.read_edit_buffer()), whole=job.loads is None):
            self._stop(job, CHANGED.format(place_word(view.place.number)) + HALF * (ours and job.loads is not None))

    def _alike(self, one: Preset, other: Preset, whole: bool = True) -> bool:
        """whole False: one is as we have made it, and the Floor may write what does not sound in its own way."""
        return self._look(one) == self._look(other) and (not whole or _same(one, other))

    def _look(self, preset: Preset) -> tuple:
        def near(value: Any) -> Any:                    # (the Floor's own numbers have fewer digits)
            return [near(each) for each in value] if isinstance(value, (list, tuple)) else round(value, 3) if isinstance(value, float) else value
        return preset.current_snapshot, near(preset.tempo), _sound(preset), \
            [(r.topology, r.inputs, [o.target for o in r.outputs]) for r in preset.routing()], near(self._levels(preset))

    def _just_as(self, job: _Job, before: Preset) -> None:
        """Just before the store, which the Floor may let wait: what is turned meanwhile is not told here yet."""
        self._still_there(job)
        if not self._alike(before, Preset.decode(self._session().client.read_edit_buffer())):
            self._stop(job, CHANGED.format(place_word(self._view.place.number)) + HALF)

    def _load(self, number: int) -> None:
        setlist = self._view.place.setlist
        if job := self._several():
            self._still_ours(job)
            job.at = {(self._view.place.setlist, self._view.place.number), (setlist, number)}
            job.loads = job.ours = job.mark = None
        self._session().load(setlist, number)

    # -- what is there
    @property
    def _view(self) -> Any:
        return self._session().view

    @property
    def _preset(self) -> Preset:
        if self._view.preset is None or self._view.place is None:
            raise LevelRefused("No preset is loaded.")
        return self._view.preset

    def _place(self) -> dict:
        place = self._view.place
        return {"setlist": place.setlist, "preset": place.number, "name": place.name}

    def _is_on(self, preset: Any) -> bool:
        now = self._place()
        return bool(preset) and all(preset.get(key) == now[key] for key in ("setlist", "preset"))

    def _expect(self, preset: Any) -> None:
        if not self._is_on(preset):
            raise LevelRefused("A different preset is loaded now; nothing was changed.")

    def _at(self, dsp: int, key: str) -> tuple:
        """(place, number) of a value of a path's output A."""
        return self._shown().target(self._view, dsp, "outputA")[0], self._shown().param(self._view, dsp, "outputA", key)

    def _inputs(self) -> list:
        """[dsp, name, source] of the inputs that play."""
        return [[r.dsp, name, r.inputs[lane].source] for r in self._preset.routing() for lane, name in enumerate(("inputA", "inputB"))
                if r.inputs[lane].source and (lane == 0 or r.topology in OWN_INPUT_B)]

    def _outputs(self) -> list:
        """[dsp, target] of the outputs that are heard: path 2's when path 1 feeds it or it has an input."""
        first, second = (r.outputs[0].target for r in self._preset.routing())
        fed = first in INTO_PATH_2
        found = [] if fed else [[0, first]]
        return found + ([[1, second]] if fed or any(dsp == 1 for dsp, *_ in self._inputs()) else [])

    def _refuse_output_b(self) -> None:
        plays = {dsp for dsp, _ in self._outputs()} | {0}
        for r in self._preset.routing():
            if r.dsp in plays and r.topology in OWN_OUTPUT_B:
                raise LevelRefused(f"Preset {place_word(self._view.place.number)}: lane B of path {r.dsp + 1} has an output of its own. Level measures "
                                   "and changes output A only, so it leaves this preset alone.")

    def _controller(self, preset: Preset, dsp: int, key: str) -> Any:
        grid, param = self._at(dsp, key)
        return next((c for c in preset.controllers() if (c.grid, c.param, c.half) == (grid, param, 0)), None)

    def _value(self, dsp: int, key: str) -> float:
        return float(self._preset.routing()[dsp].outputs[0].values[self._at(dsp, key)[1]])

    def _levelState(self, data: dict) -> dict:
        if job := self._several():
            if not job.just_saved:                      # (that one is stored: LevelFlow is to know it first)
                self._still_there(job)
            job.just_saved = False
        preset = self._preset
        finals = [dsp for dsp, _ in (self._measured["outputs"] if self._measured else self._outputs())]
        return {"snapshot": preset.current_snapshot + 1, "preset": self._place(), "prepared": self._measured is not None,
                "snapshots": [{"number": s.index + 1, "name": s.name, "valid": s.valid} for s in _sounding(preset)],
                "saved": self._measured, "savedAt": self._saves + 1, "gain": self._value(finals[0], "gain") if data.get("gain") and finals else None,
                "canUndo": self._undo is not None and self._is_on(self._undo["preset"])}

    # -- measuring: no step of undo, nothing stored
    def _levelBegin(self, data: dict) -> dict:
        self._expect(data.get("preset"))
        if self._measured and not self._is_on(self._measured["preset"]):
            raise LevelRefused("Level still holds the routing of another preset; open Level on that preset to put it back.")
        if not self._measured:
            self._clean = self._now() if not self._session().unsaved or self._as_scanned() else None
            self._refuse_output_b()
            inputs, outputs = self._inputs(), self._outputs()
            if not inputs or not outputs:
                raise LevelRefused(f"This preset has no {'input to play into' if not inputs else 'output to measure'}.")
            self._measured = {"inputs": inputs, "outputs": outputs, "snapshot": self._preset.current_snapshot + 1, "preset": self._place()}
        return self._levelState({})

    def _levelPrepare(self, data: dict) -> dict:
        self._levelBegin(data)
        for dsp, _ in self._measured["outputs"] if data.get("outputs") is not False else ():
            self._route(dsp, "outputA", USB_12)
        for dsp, name, _ in self._measured["inputs"]:
            self._route(dsp, name, USB_78)
        return self._levelState({})

    def _route(self, dsp: int, name: str, number: int) -> None:
        change = route.set_input if name.startswith("input") else route.set_output
        self._session().edit(change(self._preset, self._shown().target(self._view, dsp, name)[0], number), kept=False)

    def _put_back(self, record: dict) -> int:
        """Only what is still on USB for measuring. -> how many."""
        now = {(dsp, name): number for dsp, name, number in self._inputs()}
        now.update({(r.dsp, "outputA"): r.outputs[0].target for r in self._preset.routing()})
        wanted = [(dsp, "outputA", target, USB_12) for dsp, target in record.get("outputs") or ()]
        wanted += [(dsp, name, source, USB_78) for dsp, name, source in record.get("inputs") or ()]
        found = [(dsp, name, number) for dsp, name, number, usb in wanted if number != usb and now.get((dsp, name)) == usb]
        for dsp, name, number in found:
            self._route(dsp, name, number)
        return len(found)

    def _levelRestore(self, data: dict) -> dict:
        record = self._measured
        if record is None:
            return self._levelState({})
        if not self._is_on(record["preset"]):
            self._measured = None
            return {**self._levelState({}), "other": True, "kept": record}
        self._put_back(record)
        self._measured = None
        if record["snapshot"] != self._preset.current_snapshot + 1:
            self._recall(record["snapshot"])
        return {**self._levelState({}), "restored": True}

    def _levelDrop(self, data: dict) -> dict:
        self._measured = None
        return {"dropped": True}

    def _levelRecover(self, data: dict) -> dict:
        kept, self._measured = self._measured, None
        record = data if data.get("preset") else kept or {}
        if not self._is_on(record.get("preset")):
            return {"other": True, "kept": kept}
        fixed = self._put_back(record)
        return {**self._levelState({}), "recovered": fixed > 0, "kept": None}

    def _levelRecall(self, data: dict) -> dict:
        if data["snapshot"] not in range(1, 9):
            raise LevelRefused("Unknown snapshot.")
        if self._measured is None and data["snapshot"] - 1 == self._preset.current_snapshot:
            return {"recalled": data["snapshot"]}       # (a recall can take back what was just turned)
        if job := self._several():
            self._still_ours(job)
        self._recall(data["snapshot"])
        return {"recalled": data["snapshot"]}

    def _recall(self, number: int) -> None:
        self._session().snapshot(number - 1, kept=False)

    # -- an output's Level and Pan on a controller, which another target takes from it
    def _levelTies(self, data: dict) -> dict:
        finals, preset = self._measured["outputs"] if self._measured else self._outputs(), self._preset
        return {"snapshot": preset.current_snapshot + 1, "ties": [
            {"dsp": dsp, "controllers": {key: c.source for key in KEYS if (c := self._controller(preset, dsp, key))},
             "values": {key: {"type": 8, "value": self._value(dsp, key)} for key in KEYS}} for dsp, _ in finals]}

    def _levelTie(self, data: dict) -> dict:
        self._expect(data.get("preset"))
        dsp, key = data["dsp"], data["key"]
        held = self._controller(self._preset, dsp, key)
        if held is None or held.source != data["controller"]:
            self._session().edit(self._tied(self._preset, dsp, key, data["controller"]), kept=False)
        return {"tied": True}

    def _tied(self, preset: Preset, dsp: int, key: str, source: int) -> Any:
        low, high = self._shown().ends(self._view, dsp, "outputA", key)
        return assign.set_controller(preset, *self._at(dsp, key), source, low, high, label=key)

    def _levelPut(self, data: dict) -> dict:
        self._expect(data.get("preset"))
        value = float(data["value"]["value"])
        self._session().edit(assign.value_in_snapshot(self._preset, data["snapshot"] - 1, *self._at(data["dsp"], data["key"]), value), kept=False)
        return {"put": True}

    # -- Apply and its Undo: one edit each, no snapshot is recalled for it
    def _levelApplyPlan(self, data: dict) -> dict:
        if job := self._several():
            self._still_ours(job)
        self._expect(data.get("preset"))
        if self._measured:
            raise LevelRefused("Measuring is still in progress.")
        self._refuse_output_b()
        preset = self._preset
        trims = {int(n): float(dB) for n, dB in (data.get("trims") or {}).items() if int(n) in range(1, 9) and abs(float(dB)) <= MOST}
        if not trims or len(trims) != len(data.get("trims") or {}):
            raise LevelRefused("Nothing to apply, or a change that is too large.")
        sounding = {s.index + 1 for s in _sounding(preset)}
        trims = {n: dB for n, dB in trims.items() if n in sounding}
        if not trims:
            raise LevelRefused("Nothing to apply: these snapshots were never used, so they have no sound of their own.")
        whole = set(trims) == sounding and len(set(trims.values())) == 1
        entries, makers = [], []
        for dsp, _ in self._outputs():
            held, now = self._controller(preset, dsp, "gain"), self._value(dsp, "gain")
            if held and held.source != Source.SNAPSHOTS:
                raise LevelRefused(f"Path {dsp + 1}'s output Level is on a pedal or another controller (not Snapshots). Level would replace "
                                   "that, so it leaves this preset alone.")
            entry: dict = {"dsp": dsp, "assigned": not held and not whole, "whole": not held and whole, "original": now, "before": {}}
            entries.append(entry)
            if entry["whole"]:
                makers.append(self._maker(dsp, None, _level(now + next(iter(trims.values())))))
                continue
            if entry["assigned"]:
                makers.append(lambda p, dsp=dsp: self._tied(p, dsp, "gain", Source.SNAPSHOTS))
            for n, dB in trims.items():
                there = preset.snapshots()[n - 1].values.get(held.number) if held and n - 1 != preset.current_snapshot else None
                entry["before"][str(n)] = float(now if there is None else there)
                makers.append(self._maker(dsp, n, _level(entry["before"][str(n)] + dB)))
        self._change(preset, makers, False)
        now = preset.current_snapshot
        first = not preset.snapshots()[now].valid and self._preset.snapshots()[now].valid      # (Apply is what made it used)
        self._undo = {"snapshot": now + 1, "outputs": entries, "preset": self._place(), "unused": {str(now): _holds(self._preset, now)} if first else {}}
        return {"visit": [], "outputs": [entry["dsp"] for entry in entries]}

    def _maker(self, dsp: int, snapshot: Optional[int], value: float) -> Callable[[Preset], Any]:
        at = self._at(dsp, "gain")
        return lambda p: set_value(p, *at, value) if snapshot is None else assign.value_in_snapshot(p, snapshot - 1, *at, value)

    def _levelApplyEnd(self, data: dict) -> dict:
        if data.get("forget"):
            self._undo = None
        return {**self._levelState({}), "record": self._undo}

    def _levelUndoLoad(self, data: dict) -> dict:
        self._expect(data["record"].get("preset"))
        self._undo = data["record"]
        return self._levelState({})

    def _levelUndoPlan(self, data: dict) -> dict:
        if not self._undo:
            raise LevelRefused("Nothing to undo.")
        if job := self._several():
            self._still_ours(job)
        self._expect(self._undo["preset"])
        preset, makers = self._preset, []
        unused = [int(n) for n, held in (self._undo.get("unused") or {}).items() if _holds(preset, int(n)) == held]    # (as Apply left it)
        for entry in self._undo["outputs"]:
            dsp, held = entry["dsp"], self._controller(preset, entry["dsp"], "gain")
            if entry["assigned"] and held and held.source == Source.SNAPSHOTS:
                makers.append(lambda p, at=self._at(dsp, "gain"): assign.remove_controller(p, *at))
            if entry["whole"] or entry["assigned"]:
                makers.append(self._maker(dsp, None, entry["original"]))
            else:
                makers += [self._maker(dsp, int(n), value) for n, value in entry["before"].items()]
        makers += [lambda p, n=n: assign.never_used(p, n) for n in unused]
        self._change(preset, makers, True)
        return {"visit": [], "snapshot": None}

    def _change(self, preset: Preset, makers: list, back: bool) -> None:
        edit = assign.together("levels", preset, makers)
        self.half = {"preset": self._place(), "levels": _near(self._levels(edit.do(preset))), "back": back}
        self._session().edit(edit)
        if job := self._several():
            job.mark, job.loads, job.ours = self._session().moves, self._view.undo.loads, self._preset

    def _levelSave(self, data: dict) -> dict:
        """WRITES STORAGE: the preset that is on, to its own place, and reads it back."""
        job = self._several()
        if job:
            self._still_ours(job)
        self._expect(data.get("preset"))
        if self._measured:
            raise LevelRefused("Measuring is still in progress.")
        place, wanted = self._view.place, self._levels(self._preset)
        before = Preset.decode(self._session().client.read_edit_buffer()) if job else None
        ready = {"ready": lambda: self._just_as(job, before)} if job else {}
        saved = self._session().save((place.setlist, place.number, self._view.undo.loads), **ready)
        blob = self._session().client.read_stored_preset(place.setlist, place.number)
        if not saved or blob is None or damaged(blob) or self._levels(Preset.decode(blob)) != wanted:
            raise LevelRefused(f"The Floor did not store preset {place_word(place.number)} as it is here.")
        self._saves += 1
        if job:
            job.ours = before
            job.mark, job.loads, job.saved, job.just_saved = self._session().moves, None, job.saved + 1, True
        return {"saved": True}

    def _levelFound(self, data: dict) -> dict:
        """Where the change `half` is: in the loaded preset, and in the stored one."""
        half, client = data["half"], self._session().client
        place = half["preset"]

        def has(blob: Any) -> bool:
            return blob is not None and not damaged(blob) and _near(self._levels(Preset.decode(blob))) == half["levels"]
        return {"loaded": self._is_on(place) and has(client.read_edit_buffer()),
                "stored": has(client.read_stored_preset(place["setlist"], place["preset"]))}

    def _levels(self, preset: Preset) -> list:
        """The values of both outputs A, now and in each snapshot, but for those a pedal moves."""
        values, held = [list(r.outputs[0].values) for r in preset.routing()], []
        for dsp in (0, 1):
            for key in KEYS:
                if (c := self._controller(preset, dsp, key)) and c.source in PEDALS:
                    values[dsp][c.param] = None
                elif c:
                    held.append(c.number)
        return [values, [[s.values.get(number) for number in held] for s in preset.snapshots()]]


def _sounding(preset: Preset) -> list:
    """The snapshots with a sound of their own. One never used has none: it takes over what is there when it is chosen."""
    return [s for s in preset.snapshots() if s.valid or s.index == preset.current_snapshot]


def _holds(preset: Preset, snapshot: int) -> list:
    """What a snapshot holds, but for what a pedal moves; as it comes back from a file."""
    held, moved = preset.snapshots()[snapshot], {c.number for c in preset.controllers() if c.source in PEDALS}
    return [held.bypass, _near([[number, value] for number, value in sorted(held.values.items()) if number not in moved])]


def _path(preset: Preset, controller: Any) -> tuple:
    return (*values_path(preset, controller.grid, controller.half), controller.param)


def _near(value: Any) -> Any:
    """The Floor writes a number anew with another last digit."""
    if isinstance(value, dict):
        return {key: _near(each) for key, each in value.items()}
    return [_near(each) for each in value] if isinstance(value, (list, tuple)) else float(f"{value:.5g}") if isinstance(value, float) else value


def _same(one: Preset, other: Preset) -> bool:
    """Whether a load of the one would lose nothing of the other. Which snapshot is chosen does not count, nor what a pedal moves;
    the tempo is the preset's, or that of the snapshot chosen."""
    (first, *tempos), (second, *others) = _kept(one), _kept(other)
    return first == second and any(tempo == its for tempo, its in zip(tempos, others))


def _kept(preset: Preset) -> tuple:
    """All of a preset by what it means, the same on every snapshot: the values and bypasses the snapshots hold are listed for each of
    them, for the chosen one as they are now. Left out: what a pedal moves, the selection, the automatic labels, the lamps that show a
    bypass or a value, and the firmware that wrote it. Then the tempos in two ways: one for the preset, and one for each snapshot."""
    data, chosen, snapshots, held = preset.value(()), preset.current_snapshot, preset.snapshots(), {}

    def take_out(path: tuple, copies: Optional[list] = None) -> None:
        if copies:
            held[path] = [*copies[:chosen], preset.value(path), *copies[chosen + 1:]]
        at = data
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = None
    for c in preset.controllers():
        if c.param is not None and c.source in PEDALS:
            take_out(_path(preset, c))
        elif c.param is not None and not c.left_out:
            take_out(_path(preset, c), [s.values.get(c.number) for s in snapshots])
    for block in preset.blocks():
        if not preset.left_out(block.grid):
            take_out((*preset.path_of(block.grid), 20, 10), [s.bypass[block.grid] for s in snapshots])
    switches = unlabelled((3, 8), data[3][8])
    for use in (use for uses in switches or () for use in uses or () if use[11][0] in (assign.BYPASS, assign.VALUE)):
        use[11].update({6: None, 7: None})
    data[3][8] = switches
    data[6] = data[7] = data[10][6] = None
    tempo, copies = data[5].pop(16, None), [s.pop(5, None) for s in data[10][10]]
    for snapshot in data[10][10]:
        snapshot[0] = snapshot[2] = snapshot[3] = None      # (used or not: what is in it tells)
    each = [*copies[:chosen], tempo, *copies[chosen + 1:]]
    return _near([data, held]), _near([tempo, copies]), _near(each)


def _level(value: float) -> float:
    return max(LOWEST, min(HIGHEST, round(value, 1)))
