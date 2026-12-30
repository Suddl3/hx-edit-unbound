"""Does the real Floor tell its notices in the order in which things happened? A snapshot and a bypass (or a value) are asked for one
right after the other, both ways round, and what the Floor tells is compared. Only the edit buffer changes; the preset is loaded again
at the end. Nothing is stored.

    python order1.py [--rounds N]
"""
import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from hxhost.client import FloorClient                   # noqa: E402
from hxhost.notices import BypassChanged, SnapshotBegins, SnapshotDone, ValueChanged    # noqa: E402
from hxhost.preset import Preset                        # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=10)
    rounds = parser.parse_args().rounds
    from hxhost.floorusb import usb_transport
    floor, told, wrong, tried = FloorClient(usb_transport()), [], 0, 0
    floor.on_notice = lambda n: told.append((time.monotonic(), n))
    floor.connect()
    try:
        time.sleep(1.0)
        at = floor.current()
        if at.edited:
            print("the loaded preset has unsaved changes: nothing done")
            return 1
        preset = Preset.decode(floor.read_edit_buffer())
        block = next(b for b in range(1, 9) if not preset.left_out(b) and preset.snapshots()[0].bypass[b] is not None)
        time.sleep(1.0)
        for n in range(rounds):
            for snapshot_first in (True, False):
                snapshot, on = 1 + (tried % 2), bool(n % 2)
                asks = [lambda: floor.select_snapshot(snapshot), lambda: floor.set_bypass(block, on)]
                floor.set_bypass(block, not on)         # (a bypass that is so already is not told)
                time.sleep(0.5)
                told.clear()
                for ask in asks if snapshot_first else asks[::-1]:
                    ask()
                time.sleep(0.6)
                names = [type(x).__name__ for _, x in told if isinstance(x, (SnapshotBegins, SnapshotDone, BypassChanged, ValueChanged))]
                tried += 1
                if "BypassChanged" in names and "SnapshotBegins" in names:
                    right = (names.index("SnapshotBegins") < names.index("BypassChanged")) == snapshot_first
                    wrong += not right
                else:
                    right = None
                print("snapshot, bypass" if snapshot_first else "bypass, snapshot", "->", names, {True: "ok", False: "OTHER ORDER", None: "one was not told"}[right])
    finally:
        floor.load_preset(at.setlist, at.preset)
        time.sleep(2.0)
        now = floor.current()
        print("back on the preset of the beginning:", (now.setlist, now.preset, now.edited) == (at.setlist, at.preset, False))
        floor.close()
    print(f"{tried} tried, {wrong} in another order")
    return wrong > 0


if __name__ == "__main__":
    sys.exit(main())
