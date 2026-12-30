"""The NAM A2 Full's rules on the real Floor: which changes are refused, and what the Floor makes of the ones that are not.

    python full1.py HX_EDIT_FOLDER SETLIST NUMBER CAPTURE

Edit buffer only, nothing is stored. The preset at SETLIST NUMBER (both from 0) must be a blank one, nothing unsaved on the Floor;
CAPTURE is a store number that holds a Full. Ends on the preset it began with, as stored.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.capturestore import CaptureStore                # noqa: E402
from hxhost.floorfacts import FloorFacts                      # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.shelf import open_library                       # noqa: E402
from hxhost.view import Place                               # noqa: E402

FULL, ENGINE = "HD2_AmpNAMA2Full", "HD2_AmpNAMEngine"
DELAY, REVERB = "HD2_DelaySimpleDelay", "HD2_ReverbPlate"


def run(transport, shown, place: Place, capture: int, data: Path) -> None:
    edit = EditArea()
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)            # (the NAM blocks the checks know are the firmware's)
    desk = Desk(transport, shown, [edit, ClipArea(edit)], facts.learn)
    session, client = desk.session, desk.client
    store = CaptureStore(jobs, open_library(data / "library", None), {})

    def chain():
        """What the Floor itself holds, read anew: {(path, model)}, each once."""
        session.ask(session.refresh)
        desk.rest()
        return sorted((b["dsp"], b["model"]) for b in desk.posts("state")[-1]["state"]["blocks"] if b["id"].startswith("block"))

    def block(model):
        return next(b for b in desk.posts("state")[-1]["state"]["blocks"] if b["model"] == model)

    def said():
        return [post["text"] for post in desk.posts("notice")]

    def add(model, dsp, at, **more):
        desk.ask("add", {"dsp": dsp, "lane": 0, "place": at, "symbol": model, **more})

    def refused(words, name, value=None):
        before, told = chain(), len(said())
        desk.ask(name, value)
        why = said()[told:]
        ok(f"refused, and said: {words} | {why[:1]}", bool(why) and chain() == before)

    try:
        desk.start()
        start = session.view.place
        try:
            desk.load(place)
            store.arrive()
            store.read(lambda: None)
            store.view()                                    # (the checks learn from it what the store holds)
            ok("a blank preset is loaded", session.view.place.number == place.number and chain() == [], stop=True)
            add(DELAY, 1, 2)
            ok("a block on path 2", chain() == [(1, DELAY)], stop=True)
            refused("a Full beside a block on path 2", "add", {"dsp": 0, "lane": 0, "place": 3, "symbol": FULL, "slot": capture})
            desk.ask("undo")
            ok("path 2 is empty again", chain() == [], stop=True)
            add(FULL, 0, 3, slot=capture)
            ok("a Full on path 1 brings its engine on path 2", chain() == [(0, FULL), (1, ENGINE)], stop=True)
            refused("a block on path 2 beside the engine", "add", {"dsp": 1, "lane": 0, "place": 5, "symbol": DELAY})
            refused("a second Full", "add", {"dsp": 0, "lane": 0, "place": 5, "symbol": FULL, "slot": capture})
            engine = {"dsp": 1, "id": block(ENGINE)["id"]}
            refused("another model for the engine", "model", {**engine, "symbol": DELAY})
            refused("the engine removed", "remove", engine)
            add(REVERB, 0, 5)
            ok("a block beside the Full on path 1 is taken", chain() == [(0, FULL), (0, REVERB), (1, ENGINE)])
            refused("that block made a second Full", "model", {"dsp": 0, "id": block(REVERB)["id"], "symbol": FULL, "slot": capture})
            desk.ask("undo")
            ok("one Undo takes the block away again", chain() == [(0, FULL), (1, ENGINE)])
            desk.ask("model", {"dsp": 0, "id": block(FULL)["id"], "symbol": DELAY})
            ok("another model for the Full takes the engine away", chain() == [(0, DELAY)])
            desk.ask("undo")
            ok("one Undo brings both back", chain() == [(0, FULL), (1, ENGINE)])
            desk.ask("remove", {"dsp": 0, "id": block(FULL)["id"]})
            ok("the Full removed takes the engine away", chain() == [])
        finally:
            desk.load(start)
            now = client.current()
            ok("back on the first preset, as stored", (now.setlist, now.preset, now.edited) == (start.setlist, start.number, False))
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), Place(int(sys.argv[2]), int(sys.argv[3]), ""),
                int(sys.argv[4]), Path(data))
        except Failed as error:
            sys.exit(f"stopped: {error}")
