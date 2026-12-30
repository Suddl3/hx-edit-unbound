"""What holds in every one of the real presets, as hxhost/preset.py says: for a preset read, and after any edit."""

from hxhost import preset as P

LEFT_ROW = 24                               # a controller that went leaves it in each snapshot: so in two of the presets
JUNCTIONS = {0: (False, False), 1: (True, True), 2: (True, False), 3: (False, True), 4: (False, False)}


def check_what_is_proven(preset, stored=True):
    """stored False: a buffer being edited, in which the Floor leaves gaps between the controllers' numbers."""
    now, blocks = preset.snapshots()[preset.current_snapshot], preset.blocks()
    for block in blocks:
        assert now.bypass[block.grid] == block.enabled
        assert block.short == int(block.kind in P.SHORT_COUNT_KINDS)
        cab = preset.value(preset.path_of(block.grid) + (20, 12))
        assert not cab or cab[2] - cab[3] == int(block.kind in P.SHORT_CAB_KINDS)
    uses = preset.switches()
    for use in uses:
        block = preset.block(use.grid) if use.kind == 'bypass' else None
        assert block is None or use.lit == block.enabled
    for switch in {use.switch for use in uses}:
        orders = [use.order for use in uses if use.switch == switch]
        assert orders == sorted(set(orders))
    numbers = sorted(c.number for c in preset.controllers())
    assert numbers == list(range(len(numbers))) if stored else len(set(numbers)) == len(numbers)
    of_values = sorted(c.number for c in preset.controllers() if c.param is not None)
    assert preset.value((10, 8)) == len(of_values)
    assert all(set(s.values) - set(of_values) <= {LEFT_ROW} and set(of_values) <= set(s.values) for s in preset.snapshots())
    for route in preset.routing():
        assert bool(route.topology) == any(b.dsp == route.dsp and b.lane == 1 for b in blocks)
        assert (route.split.used, route.join.used) == JUNCTIONS[route.topology]
        if not route.topology:
            assert (route.inputs[1].source, route.inputs[1].values, route.outputs[1].values) == (0, [], [])
