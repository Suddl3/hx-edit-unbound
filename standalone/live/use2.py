"""A capture of the library put on the selected NAM block of the real Floor, and undone. Edit buffer only: nothing is saved.

    python use2.py HX_EDIT_FOLDER LIBRARY SETLIST NUMBER --go|--fake=BACKUP_FOLDER

On the blank preset SETLIST NUMBER (not the loaded one). LIBRARY: the folder of HX Edit Unbound's captures, only read; one of them must be on the Floor.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)

LITE = "HD2_AmpNAMLite"


def run(transport, files, areas, place, learn):
    from hxhost.area_library import LibraryArea
    from hxhost.players import nam_at
    from hxhost.preset import Preset
    desk = Desk(transport, files, areas, ask_firmware=learn)
    shelf = next(area for area in areas if isinstance(area, LibraryArea))
    session, client, bad = desk.session, desk.client, 0

    def load(setlist, number):
        session.ask(lambda: session.load(setlist, number))
        time.sleep(7)
        desk.rest()
    first = None
    try:
        desk.start()
        time.sleep(5)
        first = session.view.place
        ok("the test place is not loaded", (first.setlist, first.number) != place, stop=True)
        load(*place)
        ok("the test preset is blank", not session.view.preset.blocks(), stop=True)
        desk.ask("levels", {"do": "open"})
        end = time.monotonic() + 60
        held = {}
        while len(held) < 2 and time.monotonic() < end:      # (what the store holds is read)
            held = {i: n for i in shelf._shelf.entries() if (n := shelf.capture_number(i, "original")) is not None}
            time.sleep(0.5)
        ok(f"{len(held)} captures of the library are on the Floor", len(held) > 1, stop=True)
        desk.ask("add", {"dsp": 0, "lane": 0, "place": 0, "slot": next(iter(held.values()))})
        time.sleep(1.5)
        desk.rest()
        block = next(iter(session.view.preset.blocks()), None)
        ok("a NAM block with one of them is there", block, stop=True)
        desk.ask("select", {"dsp": 0, "id": session.view.ids.name_at(block.grid)})
        now = lambda: nam_at(Preset.decode(client.read_edit_buffer()), block.grid)
        was = now()
        identity, number = next((i, n) for i, n in held.items() if n != was[1])
        desk.ask("levels", {"do": "useVersion", "arg": identity, "key": "original"})
        time.sleep(2)
        desk.rest()
        got = now()
        bad += not ok(f"the block plays the capture: number {number}, the Floor has {got}, before {was}", got == (LITE, number))
        desk.ask("undo")
        time.sleep(1.5)
        bad += not ok(f"undone: {now()}", now() == was)
        said = [m["text"][:120] for m in desk.posts("notice")]
        print("     said:", said[-3:])
    finally:
        if first is not None:
            load(first.setlist, first.number)
            bad += not ok("the first preset is loaded, not edited", session.view.place == first and not client.current().edited)
        desk.session.close()
    print(f"{bad} FAILED" if bad else "all ok")
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 6 or not (sys.argv[5] == "--go" or sys.argv[5].startswith("--fake=")):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory(prefix="hxu-use2-", ignore_cleanup_errors=True) as temporary:
        data = Path(temporary)
        os.environ["LOCALAPPDATA"] = str(data / "editor")   # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.main import Files, _transport, make_areas
        shown, link = Files(Path(sys.argv[1]), data), _transport(Path(sys.argv[5][7:]) if sys.argv[5] != "--go" else None)
        jobs = FloorJobs(link)
        facts = FloorFacts(link, jobs.tools, jobs.lock)
        areas = make_areas(jobs, facts, shown, data, library=Path(sys.argv[2]), reads=True)
        try:
            sys.exit(1 if run(link, shown, areas, (int(sys.argv[3]), int(sys.argv[4])), facts.learn) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
