"""A Save that waits for the Floor, and another preset loaded meanwhile, on the real Floor. WRITES STORAGE at 2_127 (32D of the third
setlist) only.

    python wait1.py HX_EDIT_FOLDER OUT_FOLDER --go

What 2_127 holds is first kept in OUT_FOLDER, and written back at the end with its name; the places beside it are compared.
The other preset is asked for by another thread, past the session: it hears of it from the Floor, as of a foot switch.
Refuses to start with unsaved changes, on 2_127 itself, or when 2_127 is empty (it could not be made so again).
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.kept import Kept                                # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import _sound                           # noqa: E402
from hxhost.view import Place                               # noqa: E402

SETLIST, NUMBER, OTHER = 2, 127, 126


def run(transport, shown, out: Path) -> None:
    desk = Desk(transport, shown, [])
    session, client = desk.session, desk.client
    settle = transport.settle

    def stored(number=NUMBER):
        return client.read_stored_preset(SETLIST, number)

    def until(true):
        end = time.monotonic() + 10
        while not true(session.view):
            if time.monotonic() > end:
                raise Failed("waited in vain")
            time.sleep(0.01)

    def output(preset):
        return preset.routing()[0].outputs[0].values[0]

    def changed_and_saved(new):
        """Loads the place, changes its first output, writes the whole edit buffer as many edits do, and asks for the Save at once:
        the Save waits."""
        loads = session.view.undo.loads
        session.ask(lambda: session.load(SETLIST, NUMBER))
        until(lambda v: v.place.number == NUMBER and v.undo.loads > loads)
        session.ask(lambda: session.set_value(9, 0, new))
        until(lambda v: v.changed)
        session.ask(lambda: client.write_edit_buffer(client.read_edit_buffer()))
        desk.rest()
        view = session.view
        seen = view.place.setlist, view.place.number, view.undo.loads
        desk.lines.clear()
        begun = time.monotonic()
        session.ask(lambda: session.save(seen))
        return begun

    try:
        desk.start()
        start = session.view.place
        ok("not on the place that is written", (start.setlist, start.number) != (SETLIST, NUMBER), stop=True)
        old = stored()
        old_name = [entry.name for entry in client.preset_names(SETLIST)][NUMBER]
        ok("the place holds a preset", old is not None, stop=True)
        print("     kept as", Kept(out / "copies").keep(SETLIST, NUMBER, old_name, old).name)
        beside = {n: stored(n) for n in (NUMBER - 2, OTHER)}
        value = output(Preset.decode(old))
        new = 0.25 if value != 0.25 else 0.375
        try:
            changed_and_saved(new)
            time.sleep(settle / 10)
            left = client._unsettled()
            ok(f"the Save waits: {left:.1f} s to go of {settle:.1f}", left > settle / 10 and session.view.undo.saves == 0, stop=True)
            client.load_preset(SETLIST, OTHER)
            time.sleep(2 * settle + 2)
            desk.rest()
            ok("another preset loaded while the Save waited: it is said", "Not saved: " in str(desk.lines))
            ok("  nothing was stored", stored() == old and stored(OTHER) == beside[OTHER], stop=True)
            ok("  the editor is on the other preset, not changed", session.view.place.number == OTHER and not session.view.changed)

            begun = changed_and_saved(new)
            desk.rest()
            print(f"     the Save took {time.monotonic() - begun:.1f} s")
            ok("the preset stayed: the Save is made", output(Preset.decode(stored())) == new and not session.view.changed)
        finally:
            desk.load(start)
            client.write_stored_preset(SETLIST, NUMBER, old_name, old)
            back = stored()
            ok("the old preset and name are back", _sound(Preset.decode(back)) == _sound(Preset.decode(old))
               and [entry.name for entry in client.preset_names(SETLIST)][NUMBER] == old_name)
            print(f"     byte for byte: {back == old}")
            ok("the places beside it are as before", {n: stored(n) for n in beside} == beside)
            ok("back on the first preset, not changed", (session.view.place.setlist, session.view.place.number) == (start.setlist, start.number)
               and not client.current().edited)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] != "--go":
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    from hxhost.main import Files
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), Path(sys.argv[2]))
        except Failed as error:
            sys.exit(f"stopped: {error}")
