"""A block dragged between two others, which make room, or copied to where it is dropped. One step of undo each.

Within its lane the blocks between its old place and the new one close up, so there is always room. Where that takes blocks
that change places the whole buffer is written: the Floor's command moves a block to an empty place only.
"""
from __future__ import annotations

from typing import Any, Optional

from . import edits
from .area import Area
from .area_clip import ClipArea
from .area_edit import NO_PLACE, EditArea, _moved, making_room
from .preset import PLACES, Preset, grid_of
from .view import SessionView

NOT_THERE = "A block cannot go there."
LANE = 8


class DragArea(Area):
    """edit: the area that changes the chain; clip: the one that copies and pastes, with the rules for a copy."""

    def __init__(self, edit: EditArea, clip: ClipArea):
        super().__init__()
        self._edit, self._clip = edit, clip
        self.asks = {"move:insert": self._insert, "move:copy": self._copy}

    def state(self, view: SessionView) -> dict:
        return {"canDragBetween": True}                 # (the Workbench lets a block be dropped between two, and copied with Ctrl)

    def _insert(self, value: dict) -> None:
        """The block goes before the one at `place`, 0 to 8 (8: behind the last)."""
        block, source, first, target = self._asked(value)
        if block is None:
            return
        preset, own_lane = self.session.view.preset, first <= source < first + LANE
        if own_lane and target in (source, source + 1) or self.rules._full_refused(first // PLACES, block=block):
            return                                      # (where it is; or refused, and that said)
        if own_lane:
            grid, makes = closing_up(preset, source, target)
        else:
            found = making_room(preset, target, first)
            if found is None:
                self.say(NO_PLACE)
                return
            grid, room = found
            makes = [*room, _moved(source, grid)]
        self._edit.change(*makes)
        self._select(grid, preset)

    def _copy(self, value: dict) -> None:
        block, source, first, target = self._asked(value)
        if block is None:
            return
        copied = self._clip.clip_of(source)
        if copied is not None:
            preset = self.session.view.preset
            found = making_room(preset, target, first)
            self._clip.put(copied, found)
            self._select(found and found[0], preset)

    def _select(self, grid: Optional[int], before: Preset) -> None:
        """The block dragged, once it is there: another may stand now where the selected one was."""
        if self.session.view.preset is not before:
            self.session.select(grid)

    def _asked(self, value: dict) -> tuple:
        """(the page's block, its place, the first place of the lane it goes to, the place there); the block is None, and
        that said, when it is no block of the chain or no place."""
        block = self.rules._block(value)
        dsp, lane, place = value.get("to", value.get("dsp")), value.get("lane"), value.get("place")
        if not block or not str(block["id"]).startswith("block") or any(type(n) is not int for n in (dsp, lane, place)) \
                or dsp not in (0, 1) or lane not in (0, 1) or not 0 <= place <= LANE:
            self.say(NOT_THERE)
            return None, 0, 0, 0
        first = grid_of(dsp, lane, 0)
        return block, self.shown.target(self.session.view, block["dsp"], block["id"])[0], first, first + place


def closing_up(preset: Preset, source: int, target: int) -> tuple[int, list]:
    """(the block's new place, the edits) for a block that goes before the one at target, in its own lane: the blocks up to the
    nearest free place on its way go one towards it, or up to its own place where there is none."""
    step = 1 if target > source else -1                 # (the way it goes; the others go the other way)
    grid = target - 1 if step > 0 else target
    way: list[int] = list(range(grid, source, -step))   # (from the new place back to the old one)
    free: Optional[int] = next((g for g in way if preset.element(g).type == "empty"), None)
    if free is None:
        return grid, [_swapped(g, g + step) for g in range(source, grid, step)]
    return grid, [_moved(g, g - step) for g in range(free + step, grid + step, step)] + [_moved(source, grid)]


def _swapped(one: int, other: int) -> Any:
    return lambda p: edits.swap(p, one, other)
