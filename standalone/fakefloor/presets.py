"""BlobTools on presets in the Floor's own format, by the program's own preset code."""
from __future__ import annotations

from collections.abc import Callable

from hxhost import edits
from hxhost.preset import Preset, leaf, node_of
from hxhost.protocol import ENGINE_MODEL

VALUES = 4


def plain_element(model: int, cab: int, kind: int, on: bool) -> dict:
    """A new block of a model nothing is known of: four values, 0.5 each."""
    half = {2: VALUES, 3: VALUES, 4: [0.5] * VALUES}
    return {19: 6, 20: {24: {23: cab != -1, 25: model, 26: cab}, 9: kind, 10: on, 11: half,
                        12: half if cab != -1 else {2: 0, 3: 0, 4: []}}}


class PresetBlobs:
    """The current snapshot is called used at a bypass or a value the snapshots hold (edits.set_bypass, set_value) and stays it; a written
    buffer is taken as it stands, that included: as measured on a Floor.
    element(model, cab, kind, on): a new block as a preset holds it; the Floor knows its models, this does not."""

    def __init__(self, element: Callable[[int, int, int, bool], dict] = plain_element):
        self._element = element

    def blank(self, blob: bytes) -> bytes:
        """This preset without its blocks."""
        preset = Preset.decode(blob)
        for block in preset.blocks():
            preset = edits.clear(preset, block.grid).do(preset)
        return preset.encode()

    def check(self, blob):
        Preset.decode(blob)

    def _block(self, blob, grid):
        block = Preset.decode(blob).block(grid)
        if block is None:
            raise ValueError("no block there")
        return block

    def value(self, blob, block, sub, param):
        preset = Preset.decode(blob)
        return preset.node(edits.values_path(preset, block, sub) + (param,)).plain()

    def set_value(self, blob, block, sub, param, value):
        preset = Preset.decode(blob)
        return edits.set_value(preset, block, param, value, sub).do(preset).encode()

    def set_tempo(self, blob, bpm):
        return Preset.decode(blob).replace((5, 16), leaf(bpm)).encode()

    def is_on(self, blob, block):
        return self._block(blob, block).enabled

    def set_bypass(self, blob, block, on):
        preset = Preset.decode(blob)
        return edits.set_bypass(preset, block, on).do(preset).encode()

    def entry(self, blob, block):
        self._block(blob, block)
        return Preset.decode(blob).value(Preset.path_of(block))

    def set_model(self, blob, block, model, cab):
        old = self._block(blob, block)
        return self._put(blob, block, self._element(model, cab, old.kind, old.enabled))

    def add_block(self, blob, block, model, cab, kind, on):
        if Preset.decode(blob).element(block).type != 'empty':
            raise ValueError("position in use")
        return self._put(blob, block, self._element(model, cab, kind, on))

    @staticmethod
    def _put(blob, block, element):
        preset = Preset.decode(blob)
        return edits.change_model(preset, block, element).do(preset).encode()

    def clear(self, blob, block):
        preset = Preset.decode(blob)
        return edits.clear(preset, block).do(preset).encode()

    def move(self, blob, source, target):
        preset = Preset.decode(blob)
        return edits.move(preset, source, target).do(preset).encode()

    def select(self, blob, block, sub):
        preset = Preset.decode(blob)
        preset.element(block)
        return preset.replace((6, 98), node_of(block)).replace((6, 26), node_of(sub)).encode()

    def relabel(self, blob):
        preset = Preset.decode(blob)
        for n, uses in enumerate(preset.value((3, 8)) or []):
            for m, use in enumerate(uses or []):
                block = preset.block(use[11][8]) if use[11][0] == 1 and 8 in use[11] else None
                if block:
                    preset = preset.replace((3, 8, n, m, 11, 5), leaf(f"Gear {block.model}\0"))
        return preset.encode()

    def snapshot(self, blob):
        return Preset.decode(blob).current_snapshot

    def select_snapshot(self, blob, snapshot):
        return edits.recalled(Preset.decode(blob), snapshot).encode()

    def paste_snapshot(self, blob, source, snapshot):
        preset = Preset.decode(blob)
        now = preset.current_snapshot
        preset = preset.replace((10, 10, now), Preset.decode(source).node((10, 10, snapshot)))
        return self.select_snapshot(preset.encode(), now)

    def engines(self, blob):
        """{grid place: the number it plays} of the engine blocks of a NAM Full."""
        return {b.grid: b.values[0] for b in Preset.decode(blob).blocks() if b.model == ENGINE_MODEL}

    def snapshot_blocks(self, blob):
        preset = Preset.decode(blob)
        held = [s.bypass for s in preset.snapshots() if s.valid]
        return [b.grid for b in preset.blocks() if not preset.left_out(b.grid) and len({bypass[b.grid] for bypass in held}) > 1]

    def assignments(self, blob):
        preset = Preset.decode(blob)
        return [(use.grid, use.switch) for use in preset.switches() if use.grid is not None]

    def controllers(self, blob):
        return [{0x4A: c.source, 0x47: 4, 0x41: 0, 0x62: c.grid, 0x1A: c.half, 0x1C: c.param, 0x1D: True, 0x81: False,
                 0x48: c.low, 0x49: c.high, 0x3B: False} for c in Preset.decode(blob).controllers() if c.param is not None]
