"""A block's values back to the ones its model comes with, and the player's own defaults of models.

The first changes the edit buffer only, in one step of undo. The block's bypass and assignments stay, and so does the number that
says which capture or IR it plays. The player's own defaults are kept on this PC (userdefaults.py); area_edit.py begins new blocks
with them. Those that the Floor keeps itself are neither read nor changed: the command for them is not known.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

from . import edits
from .area import Area
from .area_clip import ENGINE, NO_BLOCK
from .area_edit import EditArea, Make
from .players import NUMBER, SECOND
from .preset import Preset
from .userdefaults import UserDefaults, name_of, record_of
from .view import SessionView

log = logging.getLogger(__name__)

NOTHING = "This block has its factory values already."
NOT_KNOWN = "The factory values of this block are not known. Nothing was changed."
NO_DEFAULT = "The settings of this block cannot be a default. Nothing was changed."
KEPT = "User Default set on this PC: a new {} starts with these settings."
GONE = "User Default removed from this PC for {}."
NOT_ON_DISK = "The User Default could not be saved on this PC: it is lost when the editor closes."


class DefaultsArea(Area):
    """edit: the area that changes the chain. defaults: the player's own, for the blocks it makes."""

    def __init__(self, edit: EditArea, defaults: UserDefaults):
        super().__init__()
        self._edit, self._defaults = edit, defaults
        edit.defaults = defaults
        self.asks = {"resetBlock": self._reset, "userDefault": self._set, "factoryDefault": self._remove}

    def state(self, view: SessionView) -> dict:
        return {"canReset": True}                       # (the pages offer "Reset block values")

    def _grid(self, value: Any) -> Optional[int]:
        """The place of the block asked for; None, and said, without one."""
        view, asked = self.session.view, self.rules._block(value)
        grid = self.shown.target(view, asked["dsp"], asked["id"])[0] if asked else None
        if grid is None or view.preset.block(grid) is None:
            self.say(NO_BLOCK)
            return None
        return grid

    def _reset(self, value: Any) -> None:
        grid = self._grid(value)
        if grid is not None:
            self._to_factory(grid)

    def _to_factory(self, grid: int) -> None:
        makes = reset(self.session.view.preset, grid, self.shown.models)
        if makes:
            self._edit.change(*makes)
        else:
            self.say(NOT_KNOWN if makes is None else NOTHING)

    def _set(self, value: Any) -> None:
        grid = self._grid(value)
        if grid is None:
            return
        block = self.session.view.preset.block(grid)
        model, record = self.shown.models.get(block.model), record_of(block, self.shown.models)
        if record is None or model.base == ENGINE:
            self.say(NO_DEFAULT)
        elif why := self.session.no_save():             # (what a block plays for a moment only)
            self.say(why)
        elif self._keep(name_of(model, block.kind), record) is not None:
            self.say(KEPT.format(model.name))

    def _remove(self, value: Any) -> None:
        """The model's own default goes, and the block gets the factory's values."""
        grid = self._grid(value)
        if grid is None:
            return
        block = self.session.view.preset.block(grid)
        model = self.shown.models.get(block.model)
        if model is not None and self._keep(name_of(model, block.kind), None):
            self.say(GONE.format(model.name))
            if not reset(self.session.view.preset, grid, self.shown.models):
                return
        self._to_factory(grid)

    def _keep(self, name: str, record: Optional[dict]) -> Optional[bool]:
        """Whether there was one before; None, and said, when it is not on the disk."""
        try:
            return self._defaults.put(name, record)
        except OSError as error:
            log.warning("the user defaults: %s", error)
            self.say(NOT_ON_DISK)
            return None


def reset(preset: Preset, grid: int, models: Any) -> Optional[list[Make]]:
    """The changes that give a block, and its cab, the values of a new one; only for those that differ. None: not known."""
    block = preset.block(grid)
    model, cab = models.get(block.model), models.get(block.cab) if block.cab >= 0 else None
    if model is None or model.base == ENGINE or block.cab_values and cab is None:
        return None
    return _half(preset, grid, model, block.values, 0) + (_half(preset, grid, cab, block.cab_values, 1) if cab else [])


def _half(preset: Preset, grid: int, model: Any, values: Sequence, half: int) -> list[Make]:
    """(a block may hold fewer values than its model has: a looper's does)"""
    def make(param: int, value: Any) -> Make:
        return lambda p: edits.set_value(p, grid, param, value, half)
    makes = [make(n, default) for n, (name, default, _) in enumerate(zip(model.value_ids, model.defaults, values))
             if name not in (NUMBER, SECOND) and default is not None]
    return [each for each in makes if not each(preset).empty]
