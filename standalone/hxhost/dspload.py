"""How full the two DSPs are, and whether a change still fits.

A DSP's load is 15 percent of its own plus the loads of its blocks and their cabs, as the catalog has them; the Floor
allows 90. This equals the Floor's own figure (0x53 of command 0x17) to the hundredth for the preset of a recording, right
after its load. For a DSP with no blocks the Floor says 0 or 15. Whether its figure follows each edit is not known, so between
loads it is the Floor's figure at the load and the catalog's difference since.

Beside its load a DSP has two places for IRs and mic'd cabs: an IR 1024 or a cab (an amp's too) takes one, an IR 2048 and a
dual IR take both. The Floor refuses what goes over it (error -306, the same as for too much load), however low the load is.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from .preset import Preset
from .view import SessionView

BASE, BUDGET = 15.0, 75.0
FULL = "HD2_AmpNAMA2Full"
IR_PLACES = 2


def load_of(block: Any, models: Any) -> Optional[float]:
    """A block's, its cab's with it; None for a model the catalog does not know."""
    known = [models.get(number) for number in ((block.model, block.cab) if block.cab >= 0 else (block.model,))]
    return None if None in known else sum(model.load for model in known)


def counted(preset: Preset, models: Any, dsp: int) -> Optional[float]:
    """By the catalog; None with a block it does not know."""
    loads = [load_of(block, models) for block in preset.blocks() if block.dsp == dsp]
    return None if None in loads else BASE + sum(loads)


def ir_places(symbol: str) -> int:
    """How many of a DSP's places for IRs and mic'd cabs a model takes."""
    if re.match(r"HD2_ImpulseResponse(2048|1024Dual)", symbol):
        return 2
    return int(symbol.startswith(("HD2_ImpulseResponse", "HD2_CabMicIr")))


def _irs(preset: Preset, models: Any, dsp: int) -> int:
    known = (models.get(number) for b in preset.blocks() if b.dsp == dsp for number in (b.model, b.cab) if number >= 0)
    return sum(ir_places(model.symbol) for model in known if model is not None)


def too_full(preset: Preset, models: Any) -> str:
    """Why a preset as a whole does not fit the Floor, in words for the player; '' when it does."""
    for dsp in (0, 1):
        if _irs(preset, models, dsp) > IR_PLACES:
            return f"Path {dsp + 1} has more IRs and cabs than a Helix Floor takes: a path holds two, and an IR 2048 or a dual one counts as two"
        load = counted(preset, models, dsp)
        if load is not None and round(load, 1) > BASE + BUDGET:
            return f"Path {dsp + 1} needs {round(100 * (load - BASE) / BUDGET)}% of a DSP of the Helix Floor"
    return ""


class DspLoad:
    def __init__(self) -> None:
        self._loads: Optional[int] = None               # the load the corrections belong to
        self._off = (0.0, 0.0)                          # the Floor's figure less the catalog's, by DSP

    def follow(self, view: SessionView, models: Any) -> None:
        """To be called with each view: takes the Floor's figures of a preset just loaded."""
        if view.undo.loads == self._loads or view.preset is None:
            return
        self._loads, off = view.undo.loads, []
        for dsp in (0, 1):
            count = counted(view.preset, models, dsp)
            said = view.loads[dsp] if dsp < len(view.loads) else 0
            off.append(said - count if said and count is not None else 0.0)
        self._off = tuple(off)

    def load(self, preset: Preset, models: Any, dsp: int) -> Optional[float]:
        count = counted(preset, models, dsp)
        return None if count is None else count + self._off[dsp]

    def refusal(self, before: Preset, after: Preset, models: Any) -> str:
        """Why a change does not fit, in words for the player; '' when it does. A DSP that is too full already may only
        become emptier."""
        for dsp in (0, 1):
            had, has = (_irs(preset, models, dsp) for preset in (before, after))
            if has > max(IR_PLACES, had):
                return (f"No place for another IR or cab on Path {dsp + 1}: a path holds two, and an IR 2048 or a dual one counts "
                        f"as two. Remove one there first, or use the other path.")
            was, new = (self.load(preset, models, dsp) for preset in (before, after))
            if was is None or new is None or round(new, 1) <= BASE + BUDGET or round(new - was, 1) <= 0:
                continue
            need, free = (max(0, round(100 * part / BUDGET)) for part in (new - was, BASE + BUDGET - was))
            return (f"Not enough room on DSP {dsp + 1}: this needs {need}% more of it, and {free}% is free. "
                    f"Remove or change a block on Path {dsp + 1} first.")
        return ""

    def shown(self, preset: Preset, models: Any) -> list:
        """The pages' dsp message. Beside a NAM A2 Full on path 1 its engine has all of path 2."""
        out = [_view(self.load(preset, models, dsp)) for dsp in (0, 1)]
        full = any(b.dsp == 0 and (m := models.get(b.model)) is not None and m.base == FULL for b in preset.blocks())
        if full and out[1] is not None:
            out[1] = {**out[1], "load": BASE + BUDGET, "used": BUDGET, "level": "red", "engine": True}
        return out


def _view(load: Optional[float]) -> Optional[dict]:
    if load is None:
        return None
    used = max(0.0, round(load - BASE, 1))
    share = used / BUDGET
    return {"load": round(load, 1), "used": used, "budget": int(BUDGET),
            "level": "red" if share > 0.9 else "yellow" if share >= 0.6 else "green"}
