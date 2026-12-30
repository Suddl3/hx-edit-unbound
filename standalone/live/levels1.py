"""The Level page's changes on the real Floor. Puts the loaded preset on USB for measuring and back, its output Level on Snapshots
and back, and a Level change and its undo: all in the edit buffer, nothing is stored. Under a minute. It is silent meanwhile.

    python levels1.py [--scan] [--save SETLIST PRESET] [--slots] [--hx-edit FOLDER] [--library FOLDER]

Close HX Edit first; begin on a preset without unsaved changes. The preset is loaded anew at the end.
--scan: also a whole scan of the loaded preset's first four snapshots, with sound over USB (a recorded guitar or NAM's input file and
a Python with numpy, sounddevice and soundfile are needed). --save: WRITES that preset, numbers from 0: its Level half a dB up, saved,
and back, saved. --slots: also reads the captures in the IR slots and says what a move into the store would do; nothing is moved.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from library import HX_EDIT, Run                         # noqa: E402

ALL = range(1, 9)


def on_floor(pages: Any) -> Any:
    from hxhost.preset import Preset
    return Preset.decode(pages.session.client.read_edit_buffer())


def levels(desk: Any, preset: Any) -> list:
    """Inputs, outputs with their Level and Pan, and what each snapshot holds of these."""
    held = [c.number for dsp in (0, 1) for key in ("gain", "pan") if (c := desk._controller(preset, dsp, key))]
    current = preset.current_snapshot
    return [[(r.topology, [i.source for i in r.inputs], [(o.target, o.values) for o in r.outputs]) for r in preset.routing()],
            [[s.values.get(n) for n in held] for s in preset.snapshots() if s.index != current]]


def run(transport: Any, shown: Any, areas: list, asked: Any, wait: float = 20) -> bool:
    pages = Run(transport, shown, areas, wait)
    level = next(area for area in areas if "levels" in area.own)
    desk, session = level._desk, pages.session
    if not pages.check("connected", lambda: session.view.connected and session.view.preset is not None):
        session.close()
        return False
    start = session.view.place
    try:
        before = levels(desk, on_floor(pages))
        here = {"setlist": start.setlist, "preset": start.number}
        measured = desk("levelBegin", preset=here)["saved"]
        ties = desk("levelTies")["ties"]
        desk("levelPrepare", preset=here)
        routes = on_floor(pages).routing()
        pages.check("the inputs are on USB 7/8", lambda: all(
            routes[dsp].inputs[name == "inputB"].source == 16 for dsp, name, _ in measured["inputs"]), 0.01)
        pages.check("the outputs are on USB 1/2", lambda: all(routes[dsp].outputs[0].target == 10 for dsp, _ in measured["outputs"]), 0.01)
        lost = [t["dsp"] for t, now in zip(ties, desk("levelTies")["ties"]) if t["controllers"] != now["controllers"]]
        print(f"     {len(ties)} outputs, {sum(bool(t['controllers']) for t in ties)} with a Level or Pan on a controller, {len(lost)} lost it")
        desk("levelRestore", preset=here)
        if not lost:
            pages.check("the routing and the levels are as they were", lambda: levels(desk, on_floor(pages)) == before)
        else:
            routes = on_floor(pages).routing()
            pages.check("the routing is as it was", lambda: [[i.source for i in r.inputs] for r in routes] == [r[1] for r in before[0]], 0.01)
            session.ask(lambda: session.load(start.setlist, start.number))
            pages.check("the preset is loaded anew", lambda: levels(desk, on_floor(pages)) == before)
        _apply(pages, desk, here, before)
        if asked.scan:
            _scan(pages, level, desk, before)
        if asked.save:
            _save(pages, desk, *asked.save)
        if asked.slots:
            _slots(pages)
    finally:
        desk._measured = None
        session.ask(lambda: session.load(start.setlist, start.number))
        pages.check("the preset is loaded anew, as it was", lambda: session.view.place == start and levels(desk, on_floor(pages)) == before)
        for area in areas:
            area.close()
        session.close()
        print("     notices:", *pages.notices)
    return pages.good


def _apply(pages: Any, desk: Any, here: dict, before: list) -> None:
    dsp = desk("levelTies")["ties"][0]["dsp"]
    desk("levelApplyPlan", preset=here, trims={1: -0.5, 2: -1.0})
    preset = on_floor(pages)
    held = desk._controller(preset, dsp, "gain")
    pages.check("the Level is on Snapshots", lambda: held is not None and held.source == 19, 0.01)
    record = desk("levelApplyEnd")["record"]
    was = next(e for e in record["outputs"] if e["dsp"] == dsp)["before"]
    now = [preset.routing()[dsp].outputs[0].values[1] if n - 1 == preset.current_snapshot else preset.snapshots()[n - 1].values[held.number] for n in (1, 2)]
    pages.check("two snapshots are quieter by as much", lambda: abs(now[0] - was["1"] + 0.5) < 0.06 and abs(now[1] - was["2"] + 1.0) < 0.06, 0.01)
    desk("levelUndoLoad", record=record)
    desk("levelUndoPlan")
    pages.check("undone", lambda: levels(desk, on_floor(pages)) == before)


def _scan(pages: Any, level: Any, desk: Any, before: list) -> None:
    def view() -> dict:
        return level._flow.view() if level._flow else {}
    pages.ask("levels", {"do": "open", "page": "level"})
    pages.check("the Level page is open", lambda: view().get("message"))
    signal = None if view().get("guitars") else "nam"
    pages.ask("levels", {"do": "levelScan", "arg": json.dumps({"presets": [], "snapshots": 4, "signal": signal})})
    pages.check("the scan began", lambda: view().get("running") or view().get("error"))
    pages.check("the scan ended", lambda: not view().get("running"), 180)
    pages.check("four snapshots have a loudness", lambda: sum(len(r["snapshots"]) for r in view()["rows"] if r["lufs"] is not None) == 4, 0.01)
    print("     ", view().get("message"), [(r["snapshots"], r["lufs"], r["peak"]) for r in view()["rows"]])
    pages.check("the preset is as it was", lambda: levels(desk, on_floor(pages)) == before)
    pages.ask("levels", {"do": "close"})


def _save(pages: Any, desk: Any, setlist: int, number: int) -> None:
    """STORAGE: one preset, twice; the second time as it was."""
    from hxhost.preset import Preset
    session, there = pages.session, {"setlist": setlist, "preset": number}

    def stored() -> list:
        return levels(desk, Preset.decode(session.client.read_stored_preset(setlist, number)))
    session.ask(lambda: session.load(setlist, number))
    if not pages.check("the preset to be saved is loaded", lambda: (p := session.view.place) and (p.setlist, p.number) == (setlist, number) and session.view.preset):
        return
    was = stored()
    desk("levelApplyPlan", preset=there, trims={n: 0.5 for n in ALL})
    try:
        desk("levelSave", preset=there)
        pages.check("saved with another Level", lambda: stored() != was, 0.01)
    finally:
        desk("levelUndoPlan")
        desk("levelSave", preset=there)
        pages.check("saved as it was", lambda: stored() == was, 0.01)


def _slots(pages: Any) -> None:
    def moving() -> dict:
        return (pages.last.get("library", {}).get("library") or {}).get("liteMigration") or {}
    if not pages.check("the store and the IR slots are read", lambda: pages.store_read() and not pages.area._slots.unread(pages.session.view.irs), pages.long):
        return
    store = pages.store()
    if not pages.check("this Floor's store takes Lite captures", moving):
        return
    pages.ask("library", {"do": "liteMigration", "value": "check"})
    pages.check("the slots were read and a plan made", lambda: moving().get("state") == "review", pages.long)
    print("     ", moving().get("summary"), "|", moving().get("error"))
    pages.check("no error", lambda: not moving().get("error"), 0.01)
    pages.ask("library", {"do": "liteMigration", "value": "close"})
    pages.check("the store is as it was", lambda: pages.store() == store, 0.01)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan", action="store_true")
    parser.add_argument("--save", type=int, nargs=2, metavar=("SETLIST", "PRESET"))
    parser.add_argument("--slots", action="store_true")
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    parser.add_argument("--library", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "HX Edit NAM" / "NAM Library")
    asked = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.main import Files, make_areas
        from hxhost.floorusb import usb_transport
        files, transport = Files(asked.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        areas = make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), files, data, asked.library)
        good = run(transport, files, areas, asked)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
