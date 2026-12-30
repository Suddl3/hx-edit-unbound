"""Levels' Apply of a stored preset and its Undo on the real Floor, with presets of the player's own. WRITES STORAGE at 2_127 (32D of the
third setlist) only: a copy of each preset asked for goes there in turn, and at the end what was there, with its name.

    python levels2.py --presets N [N ...] --out FOLDER [--hx-edit FOLDER]        (N: numbers in the third setlist, from 0)

Begin on a preset without unsaved changes, and not on 2_127; it is loaded again at the end. Nothing is measured and nothing sounds: the measurement an Apply
asks for is made up. It must not stop: nobody touches the Floor meanwhile.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from library import HX_EDIT, Run                         # noqa: E402

SETLIST, NUMBER, NAME, UP = 2, 127, "Levels Test", 0.5


def run(transport: Any, shown: Any, areas: list, presets: list, out: Path, wait: float = 40) -> bool:
    from hxhost.kept import Kept
    from hxhost.preset import Preset
    from hxhost.session import _sound
    pages = Run(transport, shown, areas, wait)
    level, session = next(area for area in areas if "levels" in area.own), pages.session
    client = session.client

    def stored() -> Any:
        return Preset.decode(client.read_stored_preset(SETLIST, NUMBER))

    def outputs(preset: Any) -> list:
        return [[round(v, 2) if isinstance(v, float) else v for v in o.values] for r in preset.routing() for o in r.outputs]

    def flow() -> dict:
        return level._flow.view()

    def job(do: str, arg: Any = None) -> str:
        """Asks, waits for its end, and gives its last word."""
        pages.ask("levels", {"do": do, **({"arg": json.dumps(arg)} if arg else {})})
        time.sleep(1)
        pages.check(f"  {do} ends", lambda: not flow()["running"], 90)
        return str(flow()["error"] or flow()["message"])

    try:
        if not pages.check("connected", lambda: session.view.connected and session.view.preset is not None):
            return False
        start = session.view.place
        if not pages.check("no unsaved changes", lambda: not client.current().edited, 0.01):
            return False
        session.ask(lambda: session.load(SETLIST, presets[0]))
        if not pages.check("the first of them is loaded", lambda: (p := session.view.place) and (p.setlist, p.number) == (SETLIST, presets[0])
                           and session.view.preset):
            return False
        old, names = client.read_stored_preset(SETLIST, NUMBER), [entry.name for entry in client.preset_names(SETLIST)]
        if not pages.check("the place holds a preset", lambda: old is not None, 0.01):
            return False
        print("     kept as", Kept(out / "copies").keep(SETLIST, NUMBER, names[NUMBER], old).name)
        pages.ask("levels", {"do": "open", "page": "level"})
        if not pages.check("the Levels page is open", lambda: level._flow is not None):
            return False
        try:
            for number in presets:
                source = client.read_stored_preset(SETLIST, number)
                client.write_stored_preset(SETLIST, NUMBER, NAME, source)
                before = stored()
                snapshot = before.current_snapshot + 1
                finals = outputs(before)
                level._flow._update(rows=[{"setlist": SETLIST, "preset": NUMBER, "name": NAME, "snapshot": snapshot, "snapshots": [snapshot],
                                           "lufs": -20.0, "peak": -12.0}])
                said = job("levelApply", {"changes": {NUMBER: {snapshot: UP}}, "target": {"value": -19.5, "metric": "lufs"}})
                print(f"     {number:03d}: {said}")
                pages.check("  applied and saved", lambda: said.startswith("Applied and saved") and outputs(stored()) != finals, 0.01)
                chosen = client.current().snapshot
                session.ask(lambda: client.select_snapshot((chosen + 1) % 4))
                pages.check("  another snapshot is chosen, as by foot", lambda: client.current().snapshot != chosen)
                print(f"     the Floor calls the preset changed by it: {client.current().edited}")
                said = job("levelUndo")
                print(f"     {number:03d}: {said}")
                pages.check("  undone and saved: the preset sounds as before", lambda: outputs(stored()) == finals and _sound(stored()) == _sound(before), 0.01)
                pages.check("  back on the one that was loaded", lambda: session.view.place.number == presets[0])
        finally:
            client.write_stored_preset(SETLIST, NUMBER, names[NUMBER], old)
            pages.check("the old preset and name are back", lambda: _sound(stored()) == _sound(Preset.decode(old))
                        and [entry.name for entry in client.preset_names(SETLIST)] == names, 0.01)
            print(f"     byte for byte: {client.read_stored_preset(SETLIST, NUMBER) == old}")
            session.ask(lambda: session.load(start.setlist, start.number))
            pages.check("back on the preset of the beginning, not changed", lambda: session.view.place == start and not client.current().edited)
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
