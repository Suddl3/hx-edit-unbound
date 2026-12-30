"""The Edit and Snapshots menus: a block copied, cut and pasted, every block cleared, a snapshot copied and pasted.

An input's, an output's, a split's and a mixer's settings are copied too, and pasted onto another of its kind.

All of it is in the edit buffer, and each change is one step of undo. The copied block is kept here, with its values, its
bypass and its assignments (edits_clip.py), until another is copied; it can go into another preset. The copied snapshot is kept by the
Floor; it is pasted only into the load of a preset it was copied from.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

from . import edits, edits_clip
from .area import Area
from .area_edit import NO_PLACE, EditArea, making_room
from .dspload import FULL
from .edits import Edit
from .edits_clip import Copied
from .edits_route import EndClip, copy_end, paste_end
from .pagestate import end_selected, grid_of, half_of
from .preset import PLACES, Preset, PresetError, lane_place
from .preset import grid_of as place_of
from .view import SessionView

ENGINE = "HD2_AmpNAMEngine"
TO_PATH_2 = (2, 3, 4)                                   # of an output's targets
INPUT, OUTPUT = 0, 9                                    # of a path; lane A's places lie between them
NO_BLOCK = "Select a block first."
NO_CLIP = "Copy or cut a block first."
NOT_CUT = "An input, an output, the split and the mixer can be copied, not cut."
WHOSE = {"input": "an input", "output": "an output", "split": "a split", "join": "a mixer"}
NOT_ITS_KIND = "The settings of {0} are copied: select {0} to paste them."
NOT_FROM_HERE = "The output copied goes to path 2, which path 2's own output cannot. Nothing was pasted."
ALIKE = "It has these settings already."
NOT_THERE = "A block cannot be pasted here. Select a block, or a path's input or output."
NOT_FULL = "The NAM A2 Full and its engine cannot be copied or cut. Drag the block to move it."
NO_BLOCKS = "This preset has no blocks."
NO_ROOM_FOR = "The block was pasted, but {} of its assignments found no room: a preset holds 64, a footswitch 8."
NO_SNAPSHOT = "Copy a snapshot of this preset first."


class ClipArea(Area):
    """edit: the area that changes the chain, with the DSP's room looked after."""

    def __init__(self, edit: EditArea):
        super().__init__()
        self._edit = edit
        self._clip: Optional[tuple[int, Copied]] = None   # (model, block)
        self._end: Optional[EndClip] = None             # or the settings of an input, output, split or mixer
        self._snapshot_of: Optional[int] = None         # the load of a preset it was copied in
        self.asks = {"edit:copy": self._copy, "edit:cut": self._cut, "edit:paste": lambda v: self._paste(self._over, v),
                     "edit:pasteBefore": lambda v: self._paste(self._before, v), "edit:pasteAfter": lambda v: self._paste(self._after, v),
                     "edit:clearAll": self._clear_all, "edit:copySnapshot": self._copy_snapshot,
                     "edit:pasteSnapshot": self._paste_snapshot}

    def state(self, view: SessionView) -> dict:
        return {"canMenu": True}                        # (the pages' right-click menus, whose entries the window's menu bar shares)

    # -- blocks
    def _copy(self, _: Any = None) -> Optional[int]:
        """The place of the block copied, or None."""
        if at := self._end_here():
            if why := self.session.no_save():           # (it may lead elsewhere for a moment only)
                self.say(why)
            else:
                self._end, self._clip = copy_end(self.session.view.preset, *at), None
            return None
        grid = self.session.view.selected
        clip = self.clip_of(grid)
        if clip is None:
            return None
        self._clip, self._end = clip, None
        return grid

    def clip_of(self, grid: Optional[int]) -> Optional[tuple[int, Copied]]:
        """(model, block) of a place, not kept here; None: said why it cannot be copied."""
        preset = self.session.view.preset
        block = None if grid is None else preset.block(grid)
        if block is None:
            self.say(NO_BLOCK)
        elif self._base(block.model) in (FULL, ENGINE):
            self.say(NOT_FULL)
        elif why := self.session.no_save():             # (what a block plays for a moment only)
            self.say(why)
        else:
            return block.model, edits_clip.copy(preset, grid)
        return None

    def _end_here(self) -> Optional[tuple[int, int]]:
        """(grid, half) of the input, output, split or mixer that is selected."""
        view = self.session.view
        at = end_selected(view)
        return (grid_of(view, *at), half_of(view, *at)) if at else None

    def _paste_end(self, value: Any) -> None:
        clip, at, preset = self._end, self._end_here(), self.session.view.preset
        if at is None or isinstance(value, dict) and value.get("at") is not None or copy_end(preset, *at).kind != clip.kind:
            self.say(NOT_ITS_KIND.format(WHOSE[clip.kind]))
        elif clip.kind == "output" and at[0] >= PLACES and clip.leads in TO_PATH_2:
            self.say(NOT_FROM_HERE)
        else:
            changes = [edit for edit in paste_end(preset, clip, *at) if not edit.empty]
            self.session.chain(changes) if changes else self.say(ALIKE)

    def _cut(self, _: Any) -> None:
        if self._end_here():
            self.say(NOT_CUT)
            return
        grid = self._copy()
        if grid is not None:
            self._edit.change(lambda p: edits.clear(p, grid))

    def _paste(self, where: Callable[[int], Optional[tuple]], value: Any = None) -> None:
        """value's "at": the empty place, or the one between two blocks ("insert"), that the page shows picked."""
        view = self.session.view
        if self._end is not None:
            self._paste_end(value)
            return
        if self._clip is None:
            self.say(NO_CLIP)
            return
        picked = value.get("at") if isinstance(value, dict) else None
        if picked is not None:
            found = self.picked(picked)
            if found == ():
                self.say(NOT_THERE)
                return
        elif view.selected is None or view.selected % PLACES not in (INPUT, OUTPUT) and lane_place(view.selected)[1] is None:
            self.say(NOT_THERE)
            return
        else:
            found = where(view.selected)
        self.put(self._clip, found)

    def put(self, copied: tuple[int, Copied], found: Optional[tuple]) -> None:
        """A copied block into a place, by the rules for it. found: (the place, the moves that free it); None: the lane is full."""
        if found is None:
            self.say(NO_PLACE)
            return
        (grid, room), (model, clip), before = found, copied, self.session.view.preset
        there = None if room else before.block(grid)
        if not self._allowed(grid, model, there):
            return
        name = self.shown.models[model].name
        left = [0]                                      # (assignments without room, of the last try)

        def paste(preset: Preset) -> Edit:
            edit, left[0] = edits_clip.paste(preset, clip, grid, name)
            return edit
        self._edit.change(*room, paste)
        if left[0] and self.session.view.preset is not before:
            self.say(NO_ROOM_FOR.format(left[0]))

    def picked(self, at: Any) -> Optional[tuple]:
        """(the place, the moves that free it); None: the lane is full; (): no place at all."""
        words = [at.get(k) for k in ("dsp", "lane", "place")] if isinstance(at, dict) else [None]
        if any(type(word) is not int for word in words):
            return ()
        try:
            grid = place_of(*words)
        except PresetError:
            return ()
        return making_room(self.session.view.preset, grid, _first(grid)) if at.get("insert") is True else (grid, [])

    def _allowed(self, grid: int, model: int, there: Any) -> bool:
        """The rules for a block of this model in place of the one there. What is wrong is said."""
        base = self._base(model)
        dsp = grid // PLACES
        old = there and self.rules._block({"dsp": dsp, "id": self.session.view.ids.name_at(grid)})
        return not self.rules._full_refused(dsp, block=old, becomes=base)

    def _over(self, grid: int) -> Optional[tuple]:
        """(the place, the moves that free it)"""
        place = grid % PLACES
        return self._after(grid) if place == INPUT else self._before(grid) if place == OUTPUT else (grid, [])

    def _before(self, grid: int) -> Optional[tuple]:
        return self._after(grid) if grid % PLACES == INPUT else making_room(self.session.view.preset, grid, _first(grid))

    def _after(self, grid: int) -> Optional[tuple]:
        return self._before(grid) if grid % PLACES == OUTPUT else making_room(self.session.view.preset, grid + 1, _first(grid))

    def _clear_all(self, _: Any) -> None:
        grids = [block.grid for block in self.session.view.preset.blocks()]
        if grids:
            self._edit.clear_whole(grids)
        else:
            self.say(NO_BLOCKS)

    def _base(self, model: int) -> str:
        known = self.shown.models.get(model)
        return known.base if known else ""

    # -- snapshots
    def _copy_snapshot(self, _: Any) -> None:
        self.session.copy_snapshot()
        self._snapshot_of = self.session.view.undo.loads

    def _paste_snapshot(self, _: Any) -> None:
        if self._snapshot_of == self.session.view.undo.loads:
            self.session.paste_snapshot()
        else:
            self.say(NO_SNAPSHOT)


def _first(grid: int) -> int:
    """The first place of the lane that a block, or lane A's input or output, is in."""
    return grid - grid % PLACES + (11 if grid % PLACES > OUTPUT else 1)
