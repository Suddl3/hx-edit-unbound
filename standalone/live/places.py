"""Save As, paste and rename of stored presets on the real Floor. WRITES STORAGE at 7_124 (32A of the last setlist) only.

    python places.py HX_EDIT_FOLDER OUT_FOLDER --go

What 7_124 holds is first kept in OUT_FOLDER, and written back at the end with its name; the places beside it are compared.
Refuses to start with unsaved changes, on 7_124 itself, or when 7_124 is empty (it could not be made so again).
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_places import PlacesArea, _same            # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.kept import Kept                                # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import _sound                           # noqa: E402
from hxhost.view import Place                               # noqa: E402

SETLIST, NUMBER = 7, 124


def run(transport, shown, out: Path) -> None:
    kept = Kept(out / "copies")
    desk = Desk(transport, shown, [PlacesArea(kept, FloorJobs(transport))])
    session, client = desk.session, desk.client

    def stored(number=NUMBER):
        return client.read_stored_preset(SETLIST, number)

    def names():
        return [entry.name for entry in client.preset_names(SETLIST)]

    def confirmed(what, **value):
        """The question, then its own go."""
        desk.ask("places", {"what": what, **value})
        asked = desk.posts("places")[-1]
        ok(f"{what} asks first: {asked.get('title') or asked}", asked["what"] == "ask", stop=True)
        print("     " + "\n     ".join(asked["lines"]))
        ok("  nothing is written yet", stored() == client_has[0], stop=True)
        copies = len(list(kept.folder.glob("*.bin")))
        desk.ask("places", {"what": "go", "ticket": asked["ticket"]})
        done = [m for m in desk.posts("places") if m["what"] == "done"][-1]
        ok(f"  written and read back {done['text']}", done["ok"], stop=True)
        ok("  what was there is kept", len(list(kept.folder.glob("*.bin"))) == copies + 1)
        client_has[0] = stored()
    client_has = [None]
    try:
        desk.start()
        start = session.view.place
        ok("not on the place that is written", (start.setlist, start.number) != (SETLIST, NUMBER), stop=True)
        old, old_name, source = stored(), names()[NUMBER], client.read_stored_preset(start.setlist, start.number)
        ok("the place holds a preset", old is not None, stop=True)
        ok("the loaded preset is stored", source is not None, stop=True)
        print("     kept as", kept.keep(SETLIST, NUMBER, old_name, old).name)
        client_has[0] = old
        beside = {n: stored(n) for n in (NUMBER - 1, NUMBER + 1)}
        others = [name for n, name in enumerate(names()) if n != NUMBER]
        there = {"setlist": SETLIST, "number": NUMBER}
        try:
            value = session.view.preset.routing()[0].outputs[0].values[0]
            new = 0.25 if value != 0.25 else 0.375
            session.ask(lambda: session.set_value(9, 0, new))       # (the output's first value: a change that is not saved)
            desk.rest()
            confirmed("saveAs", **there, name="Live Test A")
            view = session.view
            ok("the Floor and the editor are on the new place, saved", (view.place.setlist, view.place.number, view.place.name)
               == (SETLIST, NUMBER, "Live Test A") and not view.changed and client.current().preset == NUMBER)
            ok("it has the change", Preset.decode(stored()).routing()[0].outputs[0].values[0] == new)
            ok("the preset it came from is not changed", client.read_stored_preset(start.setlist, start.number) == source)
            desk.ask("undo")
            ok("undo still works", session.view.preset.routing()[0].outputs[0].values[0] == value)
            desk.load(start)
            desk.ask("places", {"what": "copy", "from": [{"setlist": start.setlist, "number": start.number}]})
            confirmed("paste", **{"from": [{"setlist": start.setlist, "number": start.number}], "to": there})
            ok("the pasted preset is the source's", names()[NUMBER] == start.name and _same(stored(), source))
            print(f"     byte for byte: {stored() == source}")
            desk.load(Place(SETLIST, NUMBER, ""))
            view = session.view                                     # (the Floor plays it, not only gives it back)
            ok("the pasted preset loads as the source", (view.place.number, view.place.name) == (NUMBER, start.name)
               and _sound(view.preset) == _sound(Preset.decode(source)))
            desk.load(start)
            confirmed("rename", **there, name="Live Test B")
            ok("the new name, the same preset", names()[NUMBER] == "Live Test B" and _same(stored(), source))
        finally:
            desk.load(start)
            client.write_stored_preset(SETLIST, NUMBER, old_name, old)
            back = stored()
            ok("the old preset and name are back", names()[NUMBER] == old_name and _sound(Preset.decode(back)) == _sound(Preset.decode(old)))
            print(f"     byte for byte: {back == old}")
            ok("the places beside it and the other names are as before", {n: stored(n) for n in beside} == beside
               and [name for n, name in enumerate(names()) if n != NUMBER] == others)
            ok("back on the first preset, not changed", (session.view.place.setlist, session.view.place.number) == (start.setlist, start.number)
               and not client.current().edited)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] != "--go":
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), Path(sys.argv[2]))
        except Failed as error:
            sys.exit(f"stopped: {error}")
