"""Several blocks the page shows chosen, cleared in one step of undo."""
from __future__ import annotations

from typing import Any, Optional

from .area import Area
from .area_edit import EditArea
from .dspload import FULL
from .view import SessionView

ENGINE = "HD2_AmpNAMEngine"                             # beside a NAM A2 Full, on path 2
CHANGED = "The chain changed meanwhile. Nothing was cleared."
STAYS = "The NAM Full engine goes with its NAM A2 Full. Nothing was cleared."


class SeveralArea(Area):
    """edit: the area that changes the chain."""

    def __init__(self, edit: EditArea):
        super().__init__()
        self._edit = edit
        self.asks = {"remove:several": self._remove}

    def state(self, view: SessionView) -> dict:
        return {"canPickSeveral": True}                 # (the Workbench lets several blocks be chosen)

    def _remove(self, value: dict) -> None:
        """All of them, or none when one is not what the page showed."""
        grids = self._places(value.get("blocks")) if value.get("loads") == self.rules.state.get("loads") else None
        if grids is None:
            self.say(CHANGED)
            return
        bases = {block.grid: self._base(block.model) for block in self.session.view.preset.blocks()}
        engines = {grid for grid, base in bases.items() if base == ENGINE}
        if any(bases[grid] == FULL for grid in grids):
            grids |= engines                            # (a buffer written with the engine alone would leave it there)
        elif grids & engines:
            self.say(STAYS)
            return
        self._edit.clear_whole(sorted(grids))

    def _places(self, blocks: Any) -> Optional[set]:
        """The places of two or more blocks, each still the model the page showed; None: not so."""
        found = [self._place(block) for block in blocks] if isinstance(blocks, list) else []
        return set(found) if len(found) > 1 and None not in found and len(set(found)) == len(found) else None

    def _place(self, value: Any) -> Optional[int]:
        block = self.rules._block(value) if isinstance(value, dict) else None
        if not block or not str(block["id"]).startswith("block") or block.get("model") != value.get("model"):
            return None
        return self.session.view.ids.grid_of(block["dsp"], block["id"])

    def _base(self, model: int) -> str:
        known = self.shown.models.get(model)
        return known.base if known else ""
