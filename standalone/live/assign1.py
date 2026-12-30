"""Assignments, snapshots and routing on a real Floor, in the edit buffer only: nothing is stored, and the preset is loaded
again after each group and at the end. Needs 01A of setlist 1, not edited. Args: the standalone folder.

Each step sends one command and compares the Floor's buffer with our own edit of the buffer before: "ok", or "FAIL" and the
paths that differ (path, ours, the Floor's). "new" marks a command with arguments no recording showed: where it says ok, the
edit may use it in place of the whole buffer. A step that cannot be tried on this preset is said."""
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0, sys.argv[1])

from hxhost import edits as E
from hxhost import edits_assign as A
from hxhost import edits_route as R
from hxhost.client import FloorClient
from hxhost.errors import Refused
from hxhost.preset import Preset
from hxhost.protocol import K

SETTLE, SHOWN = 0.15, 12
WAITS = (1, 2, 4, 6)                                                  # the buffer is read again until it is as expected
LEFT_ROW = 24


def differences(one, other, path=()):
    if isinstance(one, dict) and isinstance(other, dict):
        for key in {**one, **other}:
            yield from differences(one.get(key, '-'), other.get(key, '-'), path + (key,))
    elif isinstance(one, list) and isinstance(other, list) and len(one) == len(other):
        for n, pair in enumerate(zip(one, other)):
            yield from differences(*pair, path + (n,))
    elif one != other:
        yield path, one, other


def use_of(use):
    """What a switch's use does: (kind, grid, half, parameter)."""
    what, value = use[11], use[11].get(9) or {}
    return what[0], what.get(8, -1), value.get(28, 0), value.get(29, -1)


class Run:
    def __init__(self, client, out=print, settle=SETTLE):
        self.c, self.out, self.settle, self.failed = client, out, settle, 0
        self.now = self.read()

    def read(self):
        return Preset.decode(self.c.read_edit_buffer())

    def fresh(self):
        self.c.load_preset(0, 1)
        time.sleep(2 * self.settle)
        self.c.load_preset(0, 0)
        time.sleep(2 * self.settle)
        self.now = self.read()

    def say(self, name, good, differing=()):
        self.failed += not good
        self.out(('ok   ' if good else 'FAIL ') + name)
        for path, ours, floors in list(differing)[:SHOWN]:
            self.out(f'       {path}: ours {str(ours)[:70]} | Floor {str(floors)[:70]}')

    def step(self, name, command, edit, new=False, labels=True):
        """command(): asks the Floor; edit(preset, its answer): ours. labels False: the switches' own names are the Floor's."""
        name, before = name + (' (new)' if new else ''), self.now
        try:
            answer = command()
        except Refused as error:
            self.say(f'{name}: refused, {error}', False)
            self.now = self.read()
            return
        asked = time.monotonic()
        try:
            ours = edit(before, answer).do(before)
        except (E.EditError, KeyError) as error:
            self.say(f'{name}: no edit of ours, {error!r}', False)
            self.now = self.read()
            return
        for n, wait in enumerate(WAITS):                              # (some of it the Floor does later)
            time.sleep(wait * self.settle)
            after, self.now = time.monotonic() - asked, self.read()
            left, known = self.compare(ours, labels)
            if not left:
                break
        known += [f'after {after:.1f} s'] if n and not left else []
        self.say(name + (f' [{", ".join(known)}]' if known else ''), not left, left)

    def compare(self, ours, labels):
        """(the paths that differ, what differs and is known to mean nothing)"""
        left, order, rows, sorts, turned = [], 0, 0, 0, 0
        ours, floors = (p.value(()) for p in (ours, self.now))
        for one, other in zip(ours[3][8], floors[3][8]):              # a switch's uses in another order
            if one and other and len(one) == len(other) and (kinds := [use_of(u) for u in one]) != [use_of(u) for u in other]:
                if sorted(kinds) == sorted(use_of(u) for u in other):
                    sorts += 1
                    one.sort(key=use_of)
                    other.sort(key=use_of)
        for one, other in zip(ours[4], floors[4]):                    # a source's controllers in another order
            if one and other and one != other and sorted(c[0] for c in one) == sorted(c[0] for c in other):
                turned += [c[0] for c in one] != [c[0] for c in other]
                one.sort(key=lambda c: c[0])
                other.sort(key=lambda c: c[0])
        for path, one, other in differences(ours, floors):
            if path[0] == 6 or not labels and path[:2] == (3, 8) and path[4:] == (11, 5):
                continue
            if path[:2] == (3, 8) and path[4:] == (10,):
                order += 1
            elif path[:2] == (10, 10) and path[3:4] == (2,) and self.now.value(path[:5] + (1,)) == LEFT_ROW:
                rows += 1
            else:
                left.append((path, one, other))
        return left, [text for n, text in ((order, "the Floor's own count"), (sorts, 'uses in another order'),
                                           (turned, 'controllers in another order'), (rows, 'left rows')) if n]

    def whole(self, name, make):
        """An edit without a command: the whole buffer."""
        edit = make(self.now)
        self.step(name + ' (whole buffer)', lambda: self.c.write_edit_buffer(edit.do(self.now).encode()), lambda p, _: edit, labels=False)


def switches(run, grid):
    c, free = run.c, [n for n in (1, 2, 3, 6, 7, 8) if not run.now.value((3, 8, n))]
    if len(free) < 2:
        return run.out('     no two free footswitches: not tried')
    one, two = free[:2]

    def made(preset, _):
        use = c.switch(one).raw[K.USES][0]
        return A.assign_switch(preset, grid, one, use[0x45][K.NAME].decode().rstrip('\0'), use[K.COLOUR])
    run.step('switch: made', lambda: c.assign_switch(grid, one), made)
    run.step('switch: own label', lambda: c.set_switch_label(one, 'ZZ'), lambda p, _: A.label_switch(p, one, 'ZZ'))
    run.step('switch: colour', lambda: c.set_switch_colour(one, 4), lambda p, _: A.colour_switch(p, one, 4))
    run.step('switch: momentary', lambda: c.set_switch_momentary(one, True), lambda p, _: A.set_momentary(p, one, True))
    run.step('switch: latching', lambda: c.set_switch_momentary(one, False), lambda p, _: A.set_momentary(p, one, False), new=True)
    run.step('switch: another one', lambda: c.assign_switch(grid, two), lambda p, _: A.assign_switch(p, grid, two), new=True)
    run.step('switch: own colour on that one', lambda: c.set_switch_colour(two, 3), lambda p, _: A.colour_switch(p, two, 3))
    run.whole('switch: automatic colour', lambda p: A.colour_switch(p, two, 0))
    run.whole('switch: taken away', lambda p: A.remove_switch(p, grid))


def controllers(run, grid):
    c = run.c

    def source(number, cc=4):
        return lambda p, record: A.set_controller(p, grid, 0, number, record[2], record[3], cc)
    for name, number, new in (('EXP 1', 1, False), ('EXP 2', 2, True)):
        run.step(f'controller: {name}', lambda n=number: c.set_controller(grid, 0, n), source(number), new=new)
    run.step('controller: snapshots', lambda: c.set_controller(grid, 1, 19), lambda p, r: A.set_controller(p, grid, 1, 19, r[2], r[3]))
    run.step('controller: minimum', lambda: c.set_controller_low(grid, 0, 0.25), lambda p, _: A.set_low(p, grid, 0, 0.25))
    run.step('controller: maximum', lambda: c.set_controller_high(grid, 0, 0.75), lambda p, _: A.set_high(p, grid, 0, 0.75))
    run.step('controller: the first of two taken away', lambda: c.remove_controller(grid, 0), lambda p, _: A.remove_controller(p, grid, 0))
    run.step('controller: MIDI, after a gap', lambda: c.set_controller(grid, 0, 18, 20), source(18, 20))
    run.step('controller: its CC', lambda: c.set_controller_cc(grid, 0, 21), lambda p, _: A.set_cc(p, grid, 0, 21))
    run.step('controller: minimum again', lambda: c.set_controller_low(grid, 0, 0.25), lambda p, _: A.set_low(p, grid, 0, 0.25))
    run.step('controller: another source keeps the range', lambda: c.set_controller(grid, 0, 1), source(1), new=True)
    run.step('controller: whole range again', lambda: c.set_controller_low(grid, 0, 0.0), lambda p, _: A.set_low(p, grid, 0, 0.0))
    run.step('controller: a footswitch', lambda: c.set_controller(grid, 0, 14), source(14), new=True, labels=False)
    run.step('controller: the footswitch taken away', lambda: c.remove_controller(grid, 0), lambda p, _: A.remove_controller(p, grid, 0), new=True)
    run.step('bypass CC: made', lambda: c.set_bypass_cc(grid, 30), lambda p, _: A.set_bypass_cc(p, grid, 30))
    run.step('bypass CC: another', lambda: c.set_bypass_cc(grid, 31), lambda p, _: A.set_bypass_cc(p, grid, 31), new=True)
    run.whole('bypass CC: taken away', lambda p: A.set_bypass_cc(p, grid, None))
    run.step('a block with a controller cleared', lambda: c.clear_block(grid), lambda p, _: E.clear(p, grid))


def snapshots(run, grid):
    c = run.c
    run.step('snapshot: name', lambda: c.name_snapshot(1, 'ZZ'), lambda p, _: A.name_snapshot(p, 1, 'ZZ'))
    run.step('snapshot: colour', lambda: c.set_snapshot_colour(1, 4), lambda p, _: A.colour_snapshot(p, 1, 4))
    run.step('snapshot: its value', lambda: c.set_controller(grid, 0, 19), lambda p, r: A.set_controller(p, grid, 0, 19, r[2], r[3]))
    run.whole('snapshot: a value in another one', lambda p: A.value_in_snapshot(p, 1, grid, 0, 0.3))
    c.select_snapshot(1)
    time.sleep(3 * run.settle)
    got = run.read().block(grid).values[0]
    run.say('snapshot: that value is there when it is chosen', abs(got - 0.3) < 1e-6, [('value', 0.3, got)] if abs(got - 0.3) >= 1e-6 else ())
    c.select_snapshot(0)
    time.sleep(3 * run.settle)
    run.now = run.read()
    run.whole('snapshot: a bypass in another one', lambda p: A.bypass_in_snapshot(p, 1, grid, False))
    run.whole('all assignments cleared', A.clear_assignments)


def routing(run, dsp):
    c, at, new = run.c, dsp * 20, dsp == 1
    if dsp == 1 and not [b for b in run.now.blocks() if b.dsp == 1]:
        # (the Floor gives a wah and its like a pedal by itself: a model without one here)
        assigned = {c.grid for c in run.now.controllers()}
        like = next((b for b in run.now.blocks() if b.type == 'block' and b.cab == -1 and b.ir_hash is None and b.grid not in assigned), None)
        if like is None:
            return run.out('     path 2: no model to put there: not tried')
        run.step('path 2: a block', lambda: c.add_block(23, like.model, like.kind), lambda p, e: E.change_model(p, 23, e))
    block = next((b for b in run.now.blocks() if b.dsp == dsp and b.lane == 0 and 1 <= b.place <= 6
                  and run.now.element(b.grid + 10).type == 'empty'), None)
    if block is None or run.now.routing()[dsp].topology:
        return run.out(f'     path {dsp + 1} has no block to move, or a lane B: not tried')
    below, place = block.grid + 10, block.place + 1

    def step(name, command, edit, **more):
        run.step(f'path {dsp + 1}: {name}', command, edit, **{'new': new, **more})
    step('a block to lane B', lambda: c.move_block(block.grid, below), lambda p, _: E.move(p, block.grid, below))
    step('split type A/B', lambda: c.set_model(at + 10, 256), lambda p, e: R.set_split_type(p, dsp, 256, e[20][15][7][4]))
    step("a split's value", lambda: c.set_value(at + 10, 0, 0.25), lambda p, _: E.set_value(p, at + 10, 0, 0.25), new=True)
    step('the split moved', lambda: c.place_split(at + place - 1), lambda p, _: R.place_split(p, dsp, place - 1))
    step('the join moved', lambda: c.place_join(at + 8), lambda p, _: R.place_join(p, dsp, 8))
    step('own output', lambda: c.place_join(at + 19), lambda p, _: R.own_output(p, dsp))
    step("the own output's target", lambda: c.set_output(at + 19, 5), lambda p, _: R.set_output(p, at + 19, 5), new=True)
    step('back to the join', lambda: c.place_join(at + 9), lambda p, _: R.back_to_join(p, dsp))
    step("lane A's input, for the next", lambda: c.set_input(at, 3), lambda p, _: R.set_input(p, at, 3))
    step('own input', lambda: c.place_split(at + 10), lambda p, _: R.own_input(p, dsp))
    step("the own input's source", lambda: c.set_input(at + 10, 4), lambda p, _: R.set_input(p, at + 10, 4), new=True)
    step('back to the split', lambda: c.place_split(at + 1), lambda p, _: R.back_to_split(p, dsp), new=True)
    step('input', lambda: c.set_input(at, 1), lambda p, _: R.set_input(p, at, 1))
    step('output', lambda: c.set_output(at + 9, 5), lambda p, _: R.set_output(p, at + 9, 5))
    run.whole(f'path {dsp + 1}: the split moved', lambda p: R.place_split(p, dsp, 2))
    step('lane B emptied', lambda: c.move_block(below, block.grid), lambda p, _: E.move(p, below, block.grid), new=True)


def free_block(preset):
    """A block without a switch or a controller whose first two values are parts of 1."""
    taken = {s.grid for s in preset.switches()} | {k.grid for k in preset.controllers()}
    return next((b.grid for b in preset.blocks() if b.grid not in taken and b.type == 'block' and len(b.values) > 1
                 and all(isinstance(v, float) and 0 <= v <= 1 for v in b.values[:2])), None)


GROUPS = ((switches, True), (controllers, True), (snapshots, True), (lambda r: routing(r, 0), False), (lambda r: routing(r, 1), False))


def main(client, out=print, settle=SETTLE, groups=GROUPS):
    """How many steps failed. groups: (what to do, whether it needs a block without assignments)."""
    now, blob, stored = client.current(), client.read_edit_buffer(), client.read_stored_preset(0, 0)
    if (now.setlist, now.preset, now.edited, now.snapshot) != (0, 0, False, 0):
        out('FAIL load 01A of the first setlist, not edited, snapshot 1, and start again: nothing was done')
        return 1
    run = Run(client, out, settle)
    try:
        grid = free_block(run.now)
        for group, with_grid in groups:
            if with_grid and grid is None:
                out('     no block without assignments: a group is not tried')
                continue
            group(run, grid) if with_grid else group(run)
            run.fresh()
    finally:
        client.load_preset(0, 1)
        time.sleep(2 * settle)
        client.load_preset(0, 0)
        for wait in WAITS:
            time.sleep(wait * settle)
            now, back = client.current(), client.read_edit_buffer()
            if back == blob and not now.edited and (now.setlist, now.preset) == (0, 0):
                break
        left = list(differences(Preset.decode(blob).value(()), Preset.decode(back).value(())))
        at = next((n for n, (a, b) in enumerate(zip(blob, back)) if a != b), min(len(blob), len(back)))
        note = '' if back == blob else (f' [other bytes from {at} on, of {len(blob)} and {len(back)}: '
                                        f'{blob[at:at + 8].hex()} | {back[at:at + 8].hex()}]')
        run.say(f'01A is back, every value{note}', (now.setlist, now.preset) == (0, 0) and not left, left)
        run.say('the Floor says it is not edited', not now.edited)
        run.say('01A in storage is as it was', client.read_stored_preset(0, 0) == stored)
        out(f'{run.failed} failed')
    return run.failed


if __name__ == '__main__':
    from hxhost.floorusb import usb_transport
    floor = FloorClient(usb_transport())
    floor.connect()
    try:
        code = main(floor)
    finally:
        floor.close()
    sys.exit(1 if code else 0)
