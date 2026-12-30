"""IRs moved to another slot on the real Floor, and whether a stored preset still finds its own. WRITES STORAGE: two made-up IRs in
free slots, and the place 32B of one setlist; all of it is put back.

    python ir1.py HX_EDIT_FOLDER OUT_FOLDER --go SETLIST

32A and 32B of that setlist must be blank "New Preset"s, nothing unsaved and neither of them loaded. OUT_FOLDER gets the copies.
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.area_places import _blank, _same                # noqa: E402
from hxhost.irs import IrLibrary                            # noqa: E402
from hxhost.irslots import hash_of                          # noqa: E402
from hxhost.kept import Kept                                # noqa: E402
from hxhost.view import Place                               # noqa: E402

MODEL = "HD2_ImpulseResponse1024"


def sound(second: float) -> bytes:
    return struct.pack("<2048f", 1.0, second, *[0.0] * 2046)


def run(transport, shown, out: Path, setlist: int) -> None:
    desk = Desk(transport, shown, [EditArea()])
    session, client = desk.session, desk.client
    irs = IrLibrary(client)
    here = {n: Place(setlist, n, "") for n in (124, 125)}

    def listed():
        return {n: (e.name, hash_of(e)) for n, e in irs.entries().items()}

    def plays(slot, words):
        desk.load(here[125])
        blocks = [b for b in desk.posts("state")[-1]["state"]["blocks"] if b["model"].startswith("HD2_ImpulseResponse")]
        ok(f"{words}: the preset plays slot {[b.get('slot') for b in blocks]}, wanted {slot + 1}", [b.get("slot") for b in blocks] == [slot + 1])
        desk.load(start)

    def move(a, b):
        irs.move(a, b, out / f"irs {a} {b} {len(list(out.glob('irs*')))}")
        print(f"     moved {a + 1} to {b + 1}: {listed().get(a, ('empty',))[0]}, {listed().get(b, ('empty',))[0]}")
    try:
        desk.start()
        start = session.view.place
        ok("neither place is loaded", (start.setlist, start.number) not in ((setlist, 124), (setlist, 125)), stop=True)
        names = [e.name for e in client.preset_names(setlist)]
        old = {n: client.read_stored_preset(setlist, n) for n in here}
        ok("both places are blank", all(old[n] and _blank(names[n], old[n]) for n in here), stop=True)
        Kept(out).keep(setlist, 125, names[125], old[125])
        before = listed()
        a, b = [n for n in range(126, -1, -1) if n not in before][:2]
        print(f"     free slots taken: {a + 1} and {b + 1}")
        try:
            irs.write(a, "HXU TEST A", sound(0.25))
            session.ask(session.refresh)
            desk.load(here[124])
            session.irs_are(tuple(client.irs()))
            desk.rest()
            desk.ask("add", {"dsp": 0, "lane": 0, "place": 2, "symbol": MODEL, "slot": a + 1})
            made = session.view.preset.encode()
            desk.load(start)
            client.write_stored_preset(setlist, 125, "IR test", made)
            plays(a, "as stored")
            move(a, b)
            plays(b, "after the move")
            irs.write(a, "HXU TEST B", sound(0.5))
            move(b, a)
            ok("the two changed places", (listed()[a][0], listed()[b][0]) == ("HXU TEST A", "HXU TEST B"))
            plays(a, "after they changed places")
        finally:
            now = client.current()
            if (now.setlist, now.preset) != (start.setlist, start.number):
                desk.load(start)
            client.write_stored_preset(setlist, 125, names[125], old[125])
            for n in (a, b):
                if listed().get(n, ("",))[0].startswith("HXU TEST"):
                    irs.clear(n)
            ok("the IRs are as before", listed() == before)
            ok("the presets are as before", _same(client.read_stored_preset(setlist, 125), old[125]) and client.read_stored_preset(setlist, 124) == old[124]
               and [e.name for e in client.preset_names(setlist)] == names)
            ok("the loaded preset is not changed", not client.current().edited)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[3] != "--go" or sys.argv[4] not in "01234567":
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), Path(sys.argv[2]), int(sys.argv[4]))
        except Failed as error:
            sys.exit(f"stopped: {error}")
