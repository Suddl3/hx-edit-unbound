"""A question of the pages is answered after another preset was loaded by foot: nothing may be stored and nothing loaded. On the real Floor.
The preset loaded meanwhile is one written for this to the place SETLIST, NUMBER; what was there is put back.

    python question1.py --first N --out FOLDER [--hx-edit FOLDER]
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

SETLIST, NUMBER, NAME = 2, 127, "QUESTION TEST"


def run(transport: Any, shown: Any, areas: list, first: int, out: Path, wait: float = 40) -> bool:
    from hxhost import edits
    from hxhost.kept import Kept
    pages = Run(transport, shown, areas, wait)
    session = pages.session
    client = session.client

    def load(number: int) -> int:
        loads = session.view.undo.loads
        session.ask(lambda: session.load(SETLIST, number))
        pages.check(f"preset {number:03d} is loaded", lambda: session.view.undo.loads != loads and session.view.place.number == number and session.view.preset)
        time.sleep(1.5)
        return session.view.undo.loads

    def switch() -> None:
        grid = session.view.preset.blocks()[0].grid
        session.ask(lambda: session.edit(edits.set_bypass(session.view.preset, grid, not session.view.preset.block(grid).enabled)))
        pages.check("  a block switched, and marked", lambda: session.view.unsaved)
        time.sleep(1)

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
        try:
            client.write_stored_preset(SETLIST, NUMBER, NAME, client.read_stored_preset(SETLIST, first))
            written = client.read_stored_preset(SETLIST, NUMBER)
            asked_on = load(first)
            switch()
            load(NUMBER)                                        # (the foot, while the question is open)
            switch()
            told = len(pages.notices)
            pages.ask("save", {"loads": asked_on})
            pages.ask("preset", {"to": "next", "loads": asked_on})
            time.sleep(3)
            pages.check("the old question's answer: still on the preset, still marked", lambda: session.view.place.number == NUMBER and session.view.unsaved, 0.01)
            pages.check(f"  said: {pages.notices[told:]}", lambda: len(pages.notices) > told, 0.01)
            time.sleep(5)
            pages.check("  nothing was stored", lambda: client.read_stored_preset(SETLIST, NUMBER) == written, 0.01)
            time.sleep(1)
            pages.ask("save", {"loads": session.view.undo.loads})
            pages.check("a Save on this preset is one", lambda: not session.view.unsaved)
            time.sleep(6)
            pages.check("  and is stored", lambda: client.read_stored_preset(SETLIST, NUMBER) != written, 0.01)
        finally:
            time.sleep(5)
            client.write_stored_preset(SETLIST, NUMBER, names[NUMBER], old)
            pages.check("the old preset and name are back", lambda: client.read_stored_preset(SETLIST, NUMBER) == old
                        and [entry.name for entry in client.preset_names(SETLIST)] == names, 0.01)
            session.ask(lambda: session.load(start.setlist, start.number))
            pages.check("back on the preset of the beginning, not changed", lambda: session.view.place == start and not client.current().edited)
        return pages.good
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", type=int, required=True, help="a preset of the setlist: changed, never stored")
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
        good = run(transport, files, areas, asked.first, asked.out)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
