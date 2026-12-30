"""Undo and redo across a snapshot chosen at the unit, on the real Floor: a snapshot, a bypass and a value are asked for past the session,
which hears of them as of the player's own. Undone to the bottom the Floor's buffer must be the preset as loaded, without a mark; redone
to the top what it was at the end. Only the edit buffer changes; the preset of the beginning is loaded again. Nothing is stored.

    python undo1.py --preset SETLIST NUMBER [--only N,N]
"""
import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from hxhost.client import FloorClient                   # noqa: E402
from hxhost.floorusb import usb_transport               # noqa: E402
from hxhost.preset import Preset, leaf                      # noqa: E402
from hxhost.session import Session, _content            # noqa: E402

# what is done, with the seconds before each: s a snapshot, b a bypass, v a value; and how many steps that is
WAYS = [("s", [("s", 0)], 1),
        ("a bypass, later a snapshot", [("b", 0), ("s", 1)], 2),
        ("a bypass and at once a snapshot", [("b", 0), ("s", 0)], 2),
        ("a snapshot and at once a value", [("s", 0), ("v", 0)], 2),
        ("a snapshot, a value 0.1 s later", [("s", 0), ("v", 0.1)], 2),
        ("a snapshot, a value 0.2 s later", [("s", 0), ("v", 0.2)], 2),
        ("a value, a snapshot, a bypass 0.15 s later", [("v", 0), ("s", 0.05), ("b", 0.15)], 3)]


def content(preset: Preset, never: list) -> Preset:
    """What counts. A snapshot never used recalls nothing; the Floor writes the present state into it when it is chosen, and calls it used
    when something is changed in it, also after an undo."""
    preset = _content(preset)
    for number in never:
        for key in (0, 2, 3):
            if preset.value((10, 10, number, key)) is not None:
                preset = preset.replace((10, 10, number, key), leaf(None))
    return preset


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preset", type=int, nargs=2, required=True)
    parser.add_argument("--only", default="")
    asked = parser.parse_args()
    only = [int(n) for n in asked.only.split(",") if n] or range(len(WAYS))
    client = FloorClient(usb_transport())
    session, good = Session(client, lambda *a: None, lambda *a: None), True

    def until(true, wait=10) -> bool:
        end = time.monotonic() + wait
        while not true() and time.monotonic() < end:
            time.sleep(0.02)
        return bool(true())

    def check(name: str, right: bool) -> None:
        nonlocal good
        good &= bool(right)
        print(("ok    " if right else "FAIL  ") + name, flush=True)

    def load(setlist: int, number: int) -> None:
        loads = session.view.undo.loads
        session.ask(lambda: session.load(setlist, number))
        until(lambda: session.view.undo.loads != loads)
        time.sleep(2.2)

    def real() -> Preset:
        return Preset.decode(client.read_edit_buffer())

    session.start()
    try:
        if not until(lambda: session.view.connected and session.view.preset is not None, 20):
            print("not connected")
            return 1
        time.sleep(1)
        begin = client.current()
        if begin.edited:
            print("the loaded preset has unsaved changes: nothing done")
            return 1
        try:
            for n in only:
                name, doings, steps = WAYS[n]
                load(*asked.preset)
                start, before = real(), session.view.undo.at
                never = [number for number, snapshot in enumerate(start.snapshots()) if not snapshot.valid]
                moved = {(c.grid, c.param) for c in start.controllers()}
                block, param = next((b, n) for b in start.blocks() if not start.left_out(b.grid) for n, v in enumerate(b.values)
                                    if isinstance(v, float) and 0 <= v <= 1 and (b.grid, n) not in moved)
                to = 1 if start.current_snapshot != 1 else 2
                now = {"s": lambda: client.select_snapshot(to), "b": lambda: client.set_bypass(block.grid, not block.enabled),
                       "v": lambda: client.set_value(block.grid, param, 0.25 if block.values[param] > 0.5 else 0.75)}
                for what, wait in doings:
                    time.sleep(wait)
                    now[what]()
                time.sleep(1.5)
                end, at = real(), session.view.undo.at - before
                check(f"{n} {name}: {at} steps", at == steps and content(session.view.preset, never) == content(end, never))
                for ask, wanted, marked in ((session.undo, start, False), (session.redo, end, True)):
                    for _ in range(at):
                        session.ask(ask)
                        time.sleep(0.8)
                    check(f"    {ask.__name__}: the Floor has it", content(real(), never) == content(wanted, never))
                    check(f"    {ask.__name__}: the window has it, unsaved {session.view.unsaved}",
                          content(session.view.preset, never) == content(wanted, never) and (session.view.unsaved == marked or steps == 1))
        finally:
            load(begin.setlist, begin.preset)
            now = client.current()
            check("back on the preset of the beginning", (now.setlist, now.preset, now.edited) == (begin.setlist, begin.preset, False))
    finally:
        session.close()
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
