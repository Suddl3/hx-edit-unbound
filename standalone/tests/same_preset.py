"""Two presets with the same content: what a tone cannot hold is left out of both (hxhost/tone.py says what that is)."""

from hxhost import preset as P

OLD_ONLY = (264, 265, 276, 277)             # settings only presets of older firmware have
NO_VALUE, NO_POSITION, OWN = 64, 24, 58720288


def content(preset):
    """A preset as plain values, without its form, its leftovers and the numbers it gives its controllers."""
    tree, places = preset.value(()), {block.grid for block in preset.blocks()}
    out = {'text': tree[7][37], 'settings': {k: v for k, v in tree[5].items() if k not in OLD_ONLY}, 'irs': tree.get(12), 'pedals': tree[3][7],
           'metronome': tree.get(13), 'commands': tree[2]}
    chain = {}
    for route in preset.routing():
        for n in (0, 1):
            element = tree[n][22]
            out['shape', n] = tree[n][21]
        for name, node in (('split', route.split), ('join', route.join)):
            values = [v for v in node.values]
            if name == 'split':
                values[-1] = None if not node.used else values[-1]
                places |= {node.grid} if node.used else set()
            chain[node.grid, name] = (node.model, node.enabled, node.used, node.place if node.used else None, values)
        for ends in (route.inputs, route.outputs):
            for end in ends:
                way = getattr(end, 'source', None) or getattr(end, 'target', 0)
                chain[end.grid, type(end).__name__] = (way, end.values if way else [])
    for block in preset.blocks():
        chain[block.grid, 'block'] = (block.type, block.model, max(-1, block.cab if block.cab != 0xFFFF else -1), block.enabled, block.values,
                                      block.cab_values, block.ir_hash, block.short)
    out['chain'] = chain
    out['selected'] = preset.selection
    uses = {}
    for n, m, use in preset._uses((3, 8)):
        what = {k: v for k, v in use[11].items() if k != 2}
        uses.setdefault(n, []).append((m > 0, repr((what, use[12], use[13], use[14] if use[13] else '', use[15], use[16] if use[15] else 0))))
    out['switches'] = {n: sorted(found) for n, found in uses.items()}
    names, records = {}, []
    for _, _, use in preset._uses((4,)):
        what = dict(use[1])
        if what[0] != P.MIDI:
            what.pop(1)
        if what.get(6):
            names[use[0]] = (what[5], what[6][28], what[6][29])
        records.append((what[0], what[5], repr(what.get(6)), what))
    out['controllers'] = sorted(records, key=lambda record: record[:3])
    for n, shot in enumerate(tree[10][10]):
        out['snapshot', n] = ({k: v for k, v in shot.items() if k not in (1, 2, 3)}, [row for row in shot[1] if row[0] != NO_POSITION],
                              sorted((names[number], lit, value) for lit, number, value in shot[2] if number in names),
                              {grid: shot[3][grid][1] for grid in places})
    out['now'], out['apart'] = tree[10][6], tree[10][13]
    return out


def close(a, b):
    """Equal, but for the digits HX Edit's files leave out of a float: it writes six."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return abs(a - b) <= 1e-5 * max(1e-3, abs(a), abs(b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(close(a[key], b[key]) for key in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(map(close, a, b))
    return a == b


def differences(one, other, equal=lambda a, b: a == b):
    """The parts in which the contents differ."""
    a, b = content(one), content(other)
    return [key for key in a.keys() | b.keys() if not equal(a.get(key), b.get(key))]


def forms(node, other, path=()):
    """Paths where the same value is written in another way."""
    if type(node) is not type(other):
        return
    if isinstance(node, P.Leaf):
        if node.value == other.value and type(node.value) is type(other.value) and node.raw != other.raw:
            yield path
        return
    if isinstance(node, P.Pairs):
        if [k.raw for k, _ in node.items] == [k.raw for k, _ in other.items]:
            if node.wide != other.wide:
                yield path
            for (key, a), (_, b) in zip(node.items, other.items):
                yield from forms(a, b, path + (key.value,))
        elif {k.value for k, _ in node.items} == {k.value for k, _ in other.items}:
            yield path + ('order',)
        return
    if len(node.items) == len(other.items):
        if node.wide != other.wide:
            yield path
        for n, (a, b) in enumerate(zip(node.items, other.items)):
            yield from forms(a, b, path + (n,))
