"""Is the mark for unsaved changes there exactly when the player's changes are not stored, on the real Floor? WRITES STORAGE at 2_127 (32D of
the third setlist) only: a copy of the first preset asked for goes there, and at the end what was there, with its name.

    python unsaved1.py --presets N [N ...] --out FOLDER [--hx-edit FOLDER]       (N: numbers in the third setlist, from 0)

Begin on a preset without unsaved changes, and not on 2_127; it is loaded again at the end. The presets are only loaded, and have a block
switched and switched back by undo. Nobody touches the Floor meanwhile. A cable that is pulled is not tried here.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from library import HX_EDIT, Run                         # noqa: E402

SETLIST, NUMBER, NAME, REST = 2, 127, "Mark Test", 3.0


def run(transport: Any, shown: Any, areas: list, presets: list, out: Path, wait: float = 40) -> bool:
    from hxhost import edits
    from hxhost.kept import Kept
    pages = Run(transport, shown, areas, wait)
    session = pages.session
    client = session.client

    def load(number: int) -> None:
        loads = session.view.undo.loads
        session.ask(lambda: session.load(SETLIST, number))
        pages.check(f"preset {number:03d} is loaded", lambda: session.view.undo.loads != loads and seen()[:2] == (SETLIST, number)
                    and session.view.preset)

    def marked(words: str, wanted: bool) -> None:
        time.sleep(REST)
        pages.check(f"  {words}: {'marked' if wanted else 'no mark'}", lambda: session.view.unsaved == wanted, 0.01)
        print(f"       (the Floor calls it changed: {client.current().edited})")

    def switch(which: int) -> None:
        preset = session.view.preset
        grid = [block.grid for block in preset.blocks()][which]
        session.ask(lambda: session.edit(edits.set_bypass(session.view.preset, grid, not session.view.preset.block(grid).enabled)))

    def seen() -> tuple:
        place = session.view.place
        return place.setlist, place.number, session.view.undo.loads

    try:
        if not pages.check("connected", lambda: session.view.connected and session.view.preset is not None):
            return False
        start = session.view.place
        if not pages.check("no unsaved changes", lambda: not client.current().edited and (start.setlist, start.number) != (SETLIST, NUMBER), 0.01):
            return False
        time.sleep(5)
        old, names = client.read_stored_preset(SETLIST, NUMBER), [entry.name for entry in client.preset_names(SETLIST)]
        if not pages.check("the place holds a preset", lambda: old is not None, 0.01):
            return False
        print("     kept as", Kept(out / "copies").keep(SETLIST, NUMBER, names[NUMBER], old).name)
        for number in presets:
            load(number)
            marked("just loaded", False)
            chosen = client.current().snapshot
            session.ask(lambda: client.select_snapshot((chosen + 1) % 4))
            marked("another snapshot, as by foot", False)
            switch(0)
            marked("a block switched", True)
            session.ask(session.undo)
            marked("undone", False)
        load(presets[0])
        switch(0)                                           # (at once: no time to settle)
        marked("a block switched right after a load", True)
        try:
            client.write_stored_preset(SETLIST, NUMBER, NAME, client.read_stored_preset(SETLIST, presets[0]))
            load(NUMBER)
            time.sleep(5)
            switch(0)
            switch(1)
            marked("two blocks switched", True)
            session.ask(lambda: session.save(seen()))
            marked("saved", False)
            session.ask(session.undo)
            marked("one undone", True)
            session.ask(session.redo)
            marked("done again", False)
            session.ask(session.undo)
            time.sleep(1)
            switch(2)
            marked("undone, and another block switched", True)
            session.ask(session.undo)
            marked("that undone too", True)
        finally:
            time.sleep(5)
            client.write_stored_preset(SETLIST, NUMBER, names[NUMBER], old)
            pages.check("the old preset and name are back", lambda: client.read_stored_preset(SETLIST, NUMBER) == old
                        and [entry.name for entry in client.preset_names(SETLIST)] == names, 0.01)
            session.ask(lambda: session.load(start.setlist, start.number))
            pages.check("back on the preset of the beginning, not changed", lambda: session.view.place == start and not client.current().edited)
            marked("the preset of the beginning", False)
        return pages.good
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--presets", type=int, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True, help="where a copy of what is at the place is kept")
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    asked = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.floorusb import usb_transport
        from hxhost.main import Files, make_areas
        files, transport = Files(asked.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        areas = make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), files, data, data / "library")
        good = run(transport, files, areas, asked.presets, asked.out)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
