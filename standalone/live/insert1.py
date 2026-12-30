"""Paste Before and Paste After of the preset list on the real Floor. WRITES STORAGE at the last four places (32A to 32D) of one setlist only.

    python insert1.py HX_EDIT_FOLDER OUT_FOLDER --go [SETLIST, 0 to 7: 7 if not given]

The four places are first kept in OUT_FOLDER and written back at the end with their names; 7_124 to 7_126 first get three
named copies of the loaded preset, so that there is something to move. Refuses to start unless each holds a
preset (an empty place could not be made empty again), the last is a blank "New Preset" (nothing else may be pushed off the end),
nothing is unsaved and the loaded preset is none of the four.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_places import PlacesArea, _blank, _same    # noqa: E402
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

    def pasted(number, after, source):
        desk.ask("places", {"what": "copy", "from": [source]})
        desk.ask("places", {"what": "insert", "from": [source], "at": {"setlist": SETLIST, "number": number}, "after": after})
        asked = desk.posts("places")[-1]
        word = "after" if after else "before"
        ok(f"Paste {word} asks first: {asked.get('title') or asked}", asked["what"] == "ask", stop=True)
        print("     " + "\n     ".join(asked["lines"]))
        ok("  nothing is written yet", [stored(n) for n in PLACES] == now[0], stop=True)
        desk.ask("places", {"what": "go", "ticket": asked["ticket"]})
        done = [m for m in desk.posts("places") if m["what"] == "done"][-1]
        ok(f"  written and read back {done['text']}", done["ok"], stop=True)
        now[0] = [stored(n) for n in PLACES]
    now, writes = [None], []
    write = client.write_stored_preset
    client.write_stored_preset = lambda *args: (writes.append(args), write(*args))[1]
    try:
        desk.start()
        start = session.view.place
        ok("the loaded preset is none of the four", start.setlist != SETLIST or start.number not in PLACES, stop=True)
        old, old_names = [stored(n) for n in PLACES], names()
        source = client.read_stored_preset(start.setlist, start.number)
        ok("each of the four holds a preset", None not in old, stop=True)
        ok("the last one is a blank New Preset", _blank(old_names[127], old[-1]), stop=True)
        ok("the loaded preset is stored", source is not None, stop=True)
        for number, blob in zip(PLACES, old):
            print("     kept as", kept.keep(SETLIST, number, old_names[number], blob).name)
        mine = {"setlist": start.setlist, "number": start.number}
        others = [name for n, name in enumerate(old_names) if n not in PLACES]
        seeds = ["Seed A", "Seed B", "Seed C"]

        def seed():
            for number, name in zip(PLACES, seeds):
                write(SETLIST, number, name, source)
            write(SETLIST, 127, old_names[127], old[-1])
            now[0] = [stored(n) for n in PLACES]
        try:
            seed()
            writes.clear()
            pasted(124, False, mine)
            ok("  four places were written", len(writes) == 4, stop=True)
            ok("the loaded preset's copy is at 124", names()[124] == start.name and _same(stored(124), source))
            ok("the three behind moved one place on", names()[125:] == seeds)
            seed()
            before = [stored(124), stored(125)]
            writes.clear()
            pasted(125, True, mine)
            ok("  two places were written", len(writes) == 2, stop=True)
            ok("after 125: the copy is at 126, the one that was there at 127",
               names()[126:] == [start.name, seeds[2]] and _same(stored(126), source) and _same(stored(127), source))
            ok("the places before are not changed", names()[124:126] == seeds[:2] and [stored(124), stored(125)] == before)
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
