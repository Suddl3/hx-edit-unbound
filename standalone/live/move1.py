"""Presets moved within a setlist on the real Floor. WRITES STORAGE at the last four places (32A to 32D) of one setlist only.

    python move1.py HX_EDIT_FOLDER OUT_FOLDER --go [SETLIST, 0 to 7: 7 if not given]

The four places are first kept in OUT_FOLDER and written back at the end with their names; for the test they get the presets
stored at 01A to 01D, which all differ. Refuses to start unless each of the four holds a preset (an empty place could not be made
empty again), nothing is unsaved and the loaded preset is none of the four.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_places import PlacesArea, _same            # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.kept import Kept                                # noqa: E402

SETLIST, PLACES = int(sys.argv[4]) if len(sys.argv) == 5 and sys.argv[4] in "01234567" else 7, (124, 125, 126, 127)


def run(transport, shown, out: Path) -> None:
    kept = Kept(out / "copies")
    desk = Desk(transport, shown, [PlacesArea(kept, FloorJobs(transport))])
    session, client = desk.session, desk.client

    def stored(number):
        return client.read_stored_preset(SETLIST, number)

    def names():
        return [entry.name for entry in client.preset_names(SETLIST)]

    def moved(numbers, number, after, wanted):
        before = {name: blob for name, blob in zip(names()[124:], map(stored, PLACES))}
        desk.ask("places", {"what": "move", "from": [{"setlist": SETLIST, "number": n} for n in numbers],
                            "at": {"setlist": SETLIST, "number": number}, "after": after})
        asked = desk.posts("places")[-1]
        ok(f"asks first: {asked.get('title') or asked}", asked["what"] == "ask", stop=True)
        print("     " + "\n     ".join(asked["lines"]))
        ok("  nothing is written yet", [stored(n) for n in PLACES] == list(before.values()), stop=True)
        desk.ask("places", {"what": "go", "ticket": asked["ticket"]})
        done = [m for m in desk.posts("places") if m["what"] == "done"][-1]
        ok(f"  written and read back {done['text']}", done["ok"], stop=True)
        ok("  the order is right", names()[124:] == [seeds[n] for n in wanted])
        ok("  each preset is the same as before", all(_same(stored(n), before[seeds[k]]) for n, k in zip(PLACES, wanted)))
    write = client.write_stored_preset
    seeds = ["Seed A", "Seed B", "Seed C", "Seed D"]
    try:
        desk.start()
        start = session.view.place
        ok("the loaded preset is none of the four", start.setlist != SETLIST or start.number not in PLACES, stop=True)
        old, old_names = [stored(n) for n in PLACES], names()
        sources = [client.read_stored_preset(0, n) for n in range(4)]
        ok("each of the four holds a preset", None not in old, stop=True)
        ok("01A to 01D are stored and differ", None not in sources and len(set(sources)) == 4, stop=True)
        for number, blob in zip(PLACES, old):
            print("     kept as", kept.keep(SETLIST, number, old_names[number], blob).name)
        others = [name for n, name in enumerate(old_names) if n not in PLACES]
        try:
            for number, name, blob in zip(PLACES, seeds, sources):
                write(SETLIST, number, name, blob)
            moved([124], 127, True, [1, 2, 3, 0])
            moved([127], 124, False, [0, 1, 2, 3])
            moved([124, 126], 127, True, [1, 3, 0, 2])
        finally:
            for number, blob in reversed(list(zip(PLACES, old))):
                write(SETLIST, number, old_names[number], blob)
            ok("the four presets and names are back", names()[124:] == old_names[124:]
               and all(_same(stored(n), old[n - 124]) for n in PLACES))
            ok("the other names are as before", [name for n, name in enumerate(names()) if n not in PLACES] == others)
            ok("the loaded preset is not changed", not client.current().edited)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5) or sys.argv[3] != "--go":
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), Path(sys.argv[2]))
        except Failed as error:
            sys.exit(f"stopped: {error}")
