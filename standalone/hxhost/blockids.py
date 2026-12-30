"""The names the pages know a preset's blocks by: "block0".."block15" on each path, kept while a block stays the same one.

HX Edit numbers the blocks of a loaded preset from 0 on each path, lane A before lane B, by their place (so in all 508
presets of a Floor and HX Edit's own export of them), and a block keeps its number when it is moved on its path. A block
that comes later takes the lowest free number (an assumption: only the pages see it).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .preset import PLACES, Preset, lane_place, raw_of

COUNT = 16                                                  # the numbers there are on a path, as many as places


def _elements(preset: Preset) -> dict:
    """{grid: the block there, as bytes}"""
    return {block.grid: raw_of(preset.node(Preset.path_of(block.grid))) for block in preset.blocks()}


@dataclass(frozen=True)
class BlockIds:
    """numbers: (grid, number) of every block. Make one with of() at a load, follow() with every other change."""
    numbers: tuple = ()

    @classmethod
    def of(cls, preset: Preset) -> 'BlockIds':
        out, count = [], [0, 0]
        for block in preset.blocks():                       # (by grid: lane A, then lane B)
            out.append((block.grid, count[block.dsp]))
            count[block.dsp] += 1
        return cls(tuple(out))

    def follow(self, before: Preset, after: Preset) -> 'BlockIds':
        """The names after a change of the same preset: a block that stands where it stood, or stands unchanged at
        another place of its path, keeps its number; so does a place whose block was changed."""
        old, new, known = _elements(before), _elements(after), dict(self.numbers)
        old = {grid: raw for grid, raw in old.items() if grid in known}
        found = {grid: known.pop(grid) for grid, raw in new.items() if old.get(grid) == raw}
        for grid, raw in new.items():                       # moved
            if grid not in found:
                source = next((g for g in known if g // PLACES == grid // PLACES and old.get(g) == raw), None)
                if source is not None:
                    found[grid] = known.pop(source)
        for grid in new:                                    # changed where it stands
            if grid not in found and grid in known:
                found[grid] = known.pop(grid)
        for grid in new:                                    # new
            if grid not in found:
                used = {n for g, n in found.items() if g // PLACES == grid // PLACES}
                found[grid] = next(n for n in range(COUNT) if n not in used)
        return BlockIds(tuple(sorted(found.items())))

    def name_at(self, grid: int) -> Optional[str]:
        number = dict(self.numbers).get(grid)
        return None if number is None else f'block{number}'

    def grid_of(self, dsp: int, name: str) -> Optional[int]:
        return next((grid for grid, number in self.numbers if lane_place(grid)[0] == dsp and name == f'block{number}'), None)
