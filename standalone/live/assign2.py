"""What no preset and no recording shows of assignments, tried on a real Floor in the edit buffer only, with the frame and the
conditions of assign1.py (01A of setlist 1, not edited, snapshot 1; it is loaded again at the end). Args: the standalone folder.

"ok" / "FAIL": the Floor keeps what the editor writes, and recalls snapshots as Snapshot bypass and Snapshot control say.
"Floor:" what it does by itself: with a left out block in its own commands, and with a controller of lane B's own output."""
import sys
import time
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, sys.argv[1])
sys.path.insert(0, str(Path(__file__).parent))

import assign1
from hxhost import edits as E
from hxhost import edits_assign as A
from hxhost import edits_clip as C
from hxhost import edits_route as R
from hxhost.client import FloorClient
from hxhost.protocol import Source


AMPS = (17, 18)                         # the kinds of an amp, and of one with its cab


def recalled(run, snapshot):
    run.c.select_snapshot(snapshot)
    time.sleep(3 * run.settle)
    run.now = run.read()
    return run.now


def lamp_of(run, grid, switch):
    """The colour the Floor gives a switch for this block, within half a second (forms1.py: the editor's pages show it then);
    all is as before afterwards."""
    before = run.now
    run.c.write_edit_buffer(A.assign_switch(before, grid, switch, 'ZZ').do(before).encode())
    time.sleep(6 * run.settle)
    lamp = next(use[11][6] for use in run.read().value((3, 8, switch)) if use[11].get(8) == grid)
    run.c.write_edit_buffer(before.encode())
    time.sleep(2 * run.settle)
    run.now = run.read()
    return lamp


def room(run, grid):
    """An empty place in lane A of path 1, a block taken out for it if there is none."""
    def empty():
        return next((g for g in range(1, 9) if run.now.element(g).type == 'empty'), None)
    if empty() is None:
        run.whole('room: a block taken out', lambda p: E.clear(p, next(g for g in range(8, 0, -1) if g != grid and p.block(g))))
    return empty()


def pedals(run, grid):
    run.whole('pedal: EXP 2 for the bypass', lambda p: A.assign_pedal(p, grid, 2))
    run.whole('pedal: position and wait', lambda p: A.set_pedal(p, grid, 20, 500))
    run.whole('pedal: EXP 1 instead', lambda p: A.assign_pedal(p, grid, 1))
    lamp = lamp_of(run, grid, A.TOE)
    run.whole('pedal: the toe switch instead', lambda p: A.assign_switch(p, grid, A.TOE, 'ZZ', lamp))
    run.whole('pedal: taken away', lambda p: A.remove_switch(p, grid))


def pasted(run, grid):
    """No amp: with a second amp the path is over its DSP's load, and the Floor then keeps none of its blocks (seen 29 Dec; the
    editor's own paste refuses that before: dspload.py)."""
    taken = {s.grid for s in run.now.switches()} | {k.grid for k in run.now.controllers()}
    grid = next((b.grid for b in run.now.blocks() if b.grid < 9 and b.kind not in AMPS and b.grid not in taken), None)
    if grid is None:
        return run.out('     no block but amps without assignments in lane A of path 1: the paste is not tried')
    free = room(run, grid)
    run.whole('paste: the block to copy', lambda p: A.together('trial', p, [
        lambda q: A.set_controller(q, grid, 0, Source.SNAPSHOTS, 0.0, 1.0), lambda q: A.value_in_snapshot(q, 1, grid, 0, 0.3), lambda q: A.assign_pedal(q, grid, 2)]))
    run.whole('paste: with its assignments', lambda p: C.paste(p, C.copy(p, grid), free)[0])
    got = recalled(run, 1).block(free).values[0]
    run.say('paste: its value in snapshot 2', abs(got - 0.3) < 1e-6, [('value', 0.3, got)] if abs(got - 0.3) >= 1e-6 else ())


def snapshot_bypass(run, grid):
    on = run.now.block(grid).enabled

    def as_expected(name, block, wanted):
        got = recalled(run, 1).block(block).enabled
        run.say(f'snapshot bypass: {name}', got == wanted, [('on', wanted, got)] if got != wanted else ())
        recalled(run, 0)
    run.whole('snapshot bypass: Off, the other way in snapshot 2', lambda p: A.together('trial', p, [
        lambda q: A.bypass_in_snapshot(q, 1, grid, not on), lambda q: A.set_snapshot_bypass(q, grid, False)]))
    as_expected('Off: snapshot 2 leaves the block alone', grid, on)
    run.whole('snapshot bypass: On again', lambda p: A.set_snapshot_bypass(p, grid, True))
    as_expected('On: snapshot 2 sets the block', grid, not on)
    free = room(run, grid)
    run.whole('snapshot bypass: Off, and the block moved', lambda p: A.together('trial', p, [
        lambda q: A.set_snapshot_bypass(q, grid, False), lambda q: E.move(q, grid, free)]))
    as_expected('Off after a move: snapshot 2 leaves the block alone', free, on)
    run.whole('snapshot bypass: the block cleared', lambda p: E.clear(p, free))


def commands(run, grid):
    """What the Floor's own small commands do with a block that is left out of the snapshots."""
    block = run.now.block(grid)
    free = room(run, grid)

    def tell(name, place):
        time.sleep(2 * run.settle)
        run.now = run.read()
        run.out(f'Floor: {name}: Snapshot bypass is {"Off" if run.now.left_out(place) else "On"}')
    run.whole('commands: Snapshot bypass Off', lambda p: A.set_snapshot_bypass(p, grid, False))
    run.c.set_model(grid, block.model)
    tell('the model set', grid)
    run.whole('commands: Snapshot bypass Off again', lambda p: A.set_snapshot_bypass(p, grid, False))
    run.c.move_block(grid, free)
    tell('moved, at the new place', free)
    tell('moved, at the old place', grid)
    run.c.move_block(free, grid)
    time.sleep(2 * run.settle)
    run.now = run.read()
    run.c.clear_block(grid)
    tell('cleared', grid)


def snapshot_control(run, grid):
    run.whole('snapshot control: Off for a MIDI controller, another value in snapshot 2', lambda p: A.together('trial', p, [
        lambda q: A.set_controller(q, grid, 0, Source.MIDI, 0.0, 1.0, 20), lambda q: E.set_value(q, grid, 0, 0.8),
        lambda q: A.value_in_snapshot(q, 1, grid, 0, 0.3), lambda q: A.set_snapshot_control(q, grid, 0, False)]))
    for name, wanted in (('Off: snapshot 2 leaves the value alone', 0.8), ('On: snapshot 2 sets the value', 0.3)):
        got = recalled(run, 1).block(grid).values[0]
        run.say(f'snapshot control: {name}', abs(got - wanted) < 1e-4, [('value', wanted, got)] if abs(got - wanted) >= 1e-4 else ())
        recalled(run, 0)
        if wanted == 0.8:
            run.whole('snapshot control: On again', lambda p: A.set_snapshot_control(p, grid, 0, True))


def lane_b(run):
    route = run.now.routing()[0]
    block = next((b for b in run.now.blocks() if b.dsp == 0 and b.lane == 0 and run.now.element(b.grid + 10).type == 'empty'), None)
    if route.topology or block is None:
        return run.out('     path 1 has a lane B already, or no block to put there: not tried')
    run.whole('lane B: with an output of its own', lambda p: A.together('trial', p, [
        lambda q: E.move(q, block.grid, block.grid + 10), lambda q: R.own_output(q, 0)]))
    kept = run.now.routing()[0].outputs[1].values
    run.out(f'     its values: {kept}')
    n = next((n for n, value in enumerate(kept) if isinstance(value, float)), None)
    if n is None:
        return
    low, high = (0.0, 1.0) if 0 <= kept[n] <= 1 else (-60.0, 12.0)
    other = low + 0.4 * (high - low)
    run.whole('lane B: its output on the snapshots', lambda p: A.together('trial', p, [
        lambda q: A.set_controller(q, 19, n, Source.SNAPSHOTS, low, high, half=1), lambda q: A.value_in_snapshot(q, 1, 19, n, other, half=1)]))
    got = recalled(run, 1).routing()[0].outputs[1].values[n]
    run.out(f'Floor: key 28 = 1: lane B\'s value in snapshot 2 is {got} ({"moved: as guessed" if abs(got - other) < 1e-4 else "not moved: the guess is wrong"})')


GROUPS = ((pedals, True), (pasted, True), (snapshot_bypass, True), (snapshot_control, True), (commands, True), (lane_b, False))


def main(client, out=print, settle=assign1.SETTLE):
    return assign1.main(client, out, settle, GROUPS)


if __name__ == '__main__':
    from hxhost.floorusb import usb_transport
    floor = FloorClient(usb_transport())
    floor.connect()
    try:
        code = main(floor)
    finally:
        floor.close()
    sys.exit(1 if code else 0)
