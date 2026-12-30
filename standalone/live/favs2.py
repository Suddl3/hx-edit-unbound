"""A favourite added, exported to HX Edit's .fav file, imported again and put on empty places, on the real Floor as a page asks for it.

    python favs2.py HX_EDIT_FOLDER OUT_FOLDER SETLIST NUMBER --go

WRITES STORAGE: "ZZ Test" favourites at the END of the list only, which are deleted again. All favourites are read first, kept in
OUT_FOLDER and compared byte for byte afterwards. SETLIST NUMBER: an empty preset ("New Preset"), changed in the edit buffer only.
Refuses unsaved changes and a list that has a "ZZ Test" entry already.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from assign1 import differences                             # noqa: E402
from favs1 import every, names, remove_ours                 # noqa: E402
from hxhost import wire                                     # noqa: E402
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.area_favourites import FavouritesArea           # noqa: E402
from hxhost.choices import Choices                          # noqa: E402
from hxhost.client import EMPTY_NAME                        # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.main import Files, _Models                      # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import _content                         # noqa: E402

NAME, DRIVE = "ZZ Test", "HD2_DistMinotaur"


def shown(found):
    """How many differ, the first of them printed."""
    found = list(found)
    for path, one, two in found[:10]:
        print(f"       {path}: {str(one)[:90]} | {str(two)[:90]}")
    return len(found)


def run(transport, files, out, place, data):
    edit = EditArea()
    clip, jobs = ClipArea(edit), FloorJobs(transport)
    desk = Desk(transport, files, [edit, clip, FavouritesArea(jobs, _Models(files), clip, Choices(data))])
    session, bad = desk.session, 0

    def check(what, true):
        nonlocal bad
        bad += not ok(what, true)
        return true

    def fav(what, **more):
        before = len(desk.posts("notice"))
        desk.ask("fav", {"what": what, **more})
        said = [m["text"] for m in desk.posts("notice")[before:]]
        if said:
            print("     said:", said)

    def chosen(kind, file, **more):
        before = len(desk.posts("notice"))
        desk.ask("chosen", {"kind": kind, "id": f"{kind}:1", "paths": [str(file)], **more})
        time.sleep(1)
        desk.rest()
        print("     said:", [m["text"] for m in desk.posts("notice")[before:]])

    def floor():
        time.sleep(0.4)
        return Preset.decode(desk.client.read_edit_buffer())

    drives = lambda p: {b.grid: [round(v, 4) if type(v) is float else v for v in b.values] + [b.enabled] for b in p.blocks()
                        if files.models[b.model].base == DRIVE}
    at = lambda n, **more: {"dsp": 0, "lane": 0, "place": n, **more}
    first = own = None
    try:
        desk.start()
        start = session.view.place
        ok("the preset is an empty one", desk.client.preset_names(place[0])[place[1]].name == EMPTY_NAME, stop=True)
        first, own = every(desk.client), names(desk.client)
        ok(f"{len(own)} favourites, none of them ours", not any(n.startswith(NAME) for n in own), stop=True)
        (out / f"favourites-{time.strftime('%Y%m%d-%H%M%S')}.msgpack").write_bytes(wire.pack(list(first)))
        session.ask(lambda: session.load(*place))
        time.sleep(7)
        desk.rest()
        ok("loaded", (session.view.place.setlist, session.view.place.number) == place, stop=True)
        desk.ask("add", {**at(0), "symbol": DRIVE})
        session.ask(lambda: session.set_value(1, 0, 0.77))
        session.ask(lambda: session.select(1))
        desk.rest()
        held = drives(floor()).get(1)
        ok("a drive with a gain of its own", held and held[0] == 0.77, stop=True)
        fav("read")
        fav("save", new=NAME + " A")
        check("saved at the end of the list", names(desk.client) == own + [NAME + " A"])
        number = len(own)
        file = out / "one.fav"
        file.unlink(missing_ok=True)
        chosen("exportFavourite", file, picked=[[number, NAME + " A"]])
        check(f"exported to a .fav file ({file.stat().st_size if file.exists() else 0} bytes)", file.exists())
        fav("rename", number=number, name=NAME + " A", new=NAME + " B")
        check("renamed", names(desk.client) == own + [NAME + " B"])
        chosen("importFavourites", file)
        check("the file is a favourite more, at the end", names(desk.client) == own + [NAME + " B", NAME + " A"])
        one, two = (desk.client.read_favourite(n) for n in (number, number + 1))
        check("both are the same but for name and number", {path for path, *_ in differences(one, two)} <= {(118,), (109,), (64, 28)})
        before = floor()
        fav("add", number=number + 1, name=NAME + " A", at=at(3))
        now = floor()
        check("put on an empty place, with its values", drives(now) == {1: held, 4: held} and _content(now) == _content(session.view.preset))
        desk.ask("undo")
        after = floor()
        check("undone in one step", _content(after) == _content(before) or shown(differences(_content(before).value(()), _content(after).value(()))) == 0)
        fav("add", number=number + 1, name=NAME + " A", at=at(0, insert=True))
        now = floor()
        check("put before a block, which makes room", drives(now) == {1: held, 2: held} and _content(now) == _content(session.view.preset))
        desk.ask("undo")
        while session.view.undo.at and drives(session.view.preset) != {1: held}:
            desk.ask("undo")
        fav("delete", several=[[number, NAME + " B"], [number + 1, NAME + " A"]])
        check("both deleted at once", names(desk.client) == own)
        session.ask(lambda: session.load(start.setlist, start.number))
        time.sleep(7)
        desk.rest()
        check("the first preset is loaded again, not edited", session.view.place == start and not desk.client.current().edited)
    finally:
        try:
            if own is not None:
                remove_ours(desk.client, len(own))
                bad += not ok("all favourites are byte for byte as before", every(desk.client) == first)
            print(f"{bad} FAILED" if bad else "all ok")
        finally:
            session.close()
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 6 or sys.argv[5] != "--go":
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hxu-favs-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), folder, (int(sys.argv[3]), int(sys.argv[4])), Path(data)) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
