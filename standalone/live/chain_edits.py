"""Changes of the chain on the real Floor's edit buffer; nothing is stored. Needs a loaded preset without unsaved changes.

    python chain_edits.py HX_EDIT_FOLDER --go

Each change is made as the pages ask it, compared with what was asked, and undone. Prints the Floor's DSP figures (0x53) beside
the catalog's count before, after and after the undo. Ends by loading the preset again.
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.dspload import counted                          # noqa: E402
from hxhost.pages import Pages                              # noqa: E402
from hxhost.preset import Preset, lane_place                # noqa: E402
from hxhost.session import Session, _sound                  # noqa: E402

LIGHT, OTHER = "HD2_EQSimple3Band", "HD2_VolPanVol"


def ok(what, true):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    return true


def run(transport, shown) -> None:
    lines, client = [], FloorClient(transport)
    pages = Pages(shown, lines.append, [EditArea()])
    session = Session(client, pages.changed, pages.say)
    pages.attach(session)

    def rest():
        for _ in range(3):
            done = threading.Event()
            session.ask(done.set)
            done.wait(10)
            time.sleep(0.15)

    def ask(name, value=None):
        pages.handle({"type": "action", "page": "workbench", "name": name, "value": value})
        rest()

    def loads(word):
        said, preset = client.current().loads, session.view.preset
        print(f"     DSP {word}: the Floor {said}, the catalog {[counted(preset, shown.models, n) for n in (0, 1)]}", flush=True)

    def chain():
        return {b.grid: shown.models[b.model].base for b in session.view.preset.blocks()}

    def step(what, name, value, wanted):
        before, had, at = session.view.preset, chain(), session.view.undo.at
        said = len([l for l in lines if l["type"] == "post" and l["message"]["type"] == "notice"])
        ask(name, value)
        ok(what, chain() == wanted(dict(had)))
        ok("  one step, and what is shown is the Floor's", session.view.undo.at == at + 1
           and _sound(Preset.decode(client.read_edit_buffer())) == _sound(session.view.preset))
        loads("after")
        for line in [l for l in lines if l["type"] == "post" and l["message"]["type"] == "notice"][said:]:
            print("     said:", line["message"]["text"])
        if session.view.undo.at > at:
            ask("undo")
        ok("  undone", _sound(session.view.preset) == _sound(before) and session.view.preset.controllers() == before.controllers()
           and [s.bypass for s in session.view.preset.snapshots()] == [s.bypass for s in before.snapshots()])
        loads("undone")

    def put(grid, symbol):
        return lambda had: {**had, grid: symbol}

    def moved(source, target):
        return lambda had: {**{g: s for g, s in had.items() if g != source}, target: had[source]}
    session.start()
    try:
        end = time.monotonic() + 15
        while not session.view.connected and time.monotonic() < end:
            time.sleep(0.05)
        if not ok("connected, nothing unsaved", session.view.connected and not client.current().edited):
            return
        pages.handle({"type": "ready", "page": "workbench"})
        rest()
        place, start = session.view.place, session.view.preset
        loads("at the start")
        blocks = [b for b in start.blocks() if b.lane == 0 and b.type == "block" and "NAM" not in shown.models[b.model].base]
        used = {b.grid for b in start.blocks()}
        print("     blocks:", chain())
        try:
            for dsp in (0, 1):
                free = [g for g in range(20 * dsp + 1, 20 * dsp + 9) if g not in used]
                mine = [b for b in blocks if b.dsp == dsp]
                if free:
                    step(f"add on DSP {dsp + 1}", "add", _at(free[0], symbol=LIGHT), put(free[0], LIGHT))
                if mine:
                    who = {"dsp": dsp, "id": session.view.ids.name_at(mine[0].grid)}
                    new = OTHER if chain()[mine[0].grid] == LIGHT else LIGHT
                    step(f"another model on DSP {dsp + 1}", "model", {**who, "symbol": new}, put(mine[0].grid, new))
                    step(f"remove on DSP {dsp + 1}", "remove", who, lambda had, g=mine[0].grid: {k: v for k, v in had.items() if k != g})
                    if free:
                        step(f"move on DSP {dsp + 1}", "move", _at(free[0], id=who["id"]), moved(mine[0].grid, free[0]))
                    if not any(b.dsp == dsp and b.lane for b in start.blocks()):
                        low = mine[0].grid + 10
                        step(f"move to lane B on DSP {dsp + 1}", "move", _at(low, id=who["id"]), moved(mine[0].grid, low))
                        step(f"add in lane B on DSP {dsp + 1}", "add", _at(low, symbol=LIGHT), put(low, LIGHT))
                if free and mine and any(g > mine[0].grid for g in free):
                    after = sum(1 for g in used if 20 * dsp < g <= 20 * dsp + 8)
                    before = session.view.preset
                    ask("add", _at(mine[0].grid, symbol=LIGHT, insert=True))
                    here = [g for g in chain() if 20 * dsp < g <= 20 * dsp + 8]
                    ok("insert before the first block, one more block", len(here) == after + 1 and chain()[mine[0].grid] == LIGHT)
                    ask("undo")
                    ok("  undone by one", _sound(session.view.preset) == _sound(before))
        finally:
            session.ask(lambda: session.load(place.setlist, place.number))
            time.sleep(1.5)
            rest()
            ok("loaded again, as it was", session.view.place == place and not session.view.changed
               and _sound(session.view.preset) == _sound(start))
    finally:
        session.close()


def _at(grid, **more):
    dsp, lane, place = lane_place(grid)
    return {"dsp": dsp, "lane": lane, "place": place, **more}


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] != "--go":
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        run(usb_transport(), Files(Path(sys.argv[1]), Path(data)))
