"""Drags, copies of an input, commands cut and a player's own values of a model, on the real Floor as a page asks for them. Edit buffer
only: nothing is saved, the loaded preset is loaded again at the end, and the defaults kept are in a folder that is thrown away.

    python hands1.py HX_EDIT_FOLDER SETLIST NUMBER        an empty preset ("New Preset"), which is loaded for it
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.choices import Choices                          # noqa: E402
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_command import CommandArea                 # noqa: E402
from hxhost.area_defaults import DefaultsArea, UserDefaults  # noqa: E402
from hxhost.area_drag import DragArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.client import EMPTY_NAME                        # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import _content                         # noqa: E402

DRIVE, DELAY, IR = "HD2_DistMinotaur", "HD2_DelaySimpleDelay", "HD2_ImpulseResponse1024"


def run(transport, files, place, data):
    edit = EditArea()
    clip = ClipArea(edit)
    desk = Desk(transport, files, [edit, clip, DragArea(edit, clip), DefaultsArea(edit, UserDefaults(Choices(data))), CommandArea()])
    session, bad = desk.session, 0
    preset = lambda: session.view.preset
    chain = lambda p: {b.grid: files.models[b.model].base for b in p.blocks()}

    def tried(name, right, *asked, undo=True):
        """Each (request, value); right(before, after) of the Floor's own buffer; then Undo to where it was."""
        nonlocal bad
        before, at, said = preset(), session.view.undo.at, len(desk.posts("notice"))
        for what, value in asked:
            desk.ask(what, value() if callable(value) else value)
        time.sleep(0.4)
        floor = Preset.decode(desk.client.read_edit_buffer())
        same, good = _content(floor) == _content(preset()), right(before, floor)
        words = [m["text"] for m in desk.posts("notice")[said:]]
        back = True
        if undo:
            while session.view.undo.at > at:
                desk.ask("undo")
            time.sleep(0.4)
            back = _content(Preset.decode(desk.client.read_edit_buffer())) == _content(before)
        bad += not ok(f"{name}: {chain(floor)}" + ("" if same else ", NOT what the editor shows") + ("" if back else ", NOT undone")
                      + (f" said {words}" if words else ""), good and same and back)

    def drag(grid, to_dsp, at, what=""):
        value = {"dsp": grid // 20, "id": session.view.ids.name_at(grid), "lane": 0, "place": at}
        return "move", {**value, **({"to": to_dsp} if to_dsp != grid // 20 else {}), **({"what": what, "insert": True} if what else {})}

    def pick(dsp, end):
        return "select", {"dsp": dsp, "id": end}
    try:
        desk.start()
        first = session.view.place
        ok("the preset is an empty one", desk.client.preset_names(place[0])[place[1]].name == EMPTY_NAME, stop=True)
        session.ask(lambda: session.load(*place))
        time.sleep(6)
        desk.rest()
        ok("loaded", (session.view.place.setlist, session.view.place.number) == place, stop=True)
        add = lambda n, symbol: ("add", {"dsp": 0, "lane": 0, "place": n, "symbol": symbol})
        tried("three blocks added", lambda _, p: [b for b in chain(p).values()] == [DRIVE, DELAY, IR],
              add(0, DRIVE), add(1, DELAY), add(2, IR), undo=False)
        if bad:
            raise Failed("the blocks are not there")
        one, two, three = sorted(chain(preset()))
        tried("the third dragged before the first", lambda _, p: list(chain(p).values()) == [IR, DRIVE, DELAY], drag(three, 0, one - 1, "insert"))
        tried("the first dragged between the others", lambda _, p: list(chain(p).values()) == [DELAY, DRIVE, IR], drag(one, 0, three - 1, "insert"))
        tried("dragged to path 2", lambda _, p: [(g // 20, m) for g, m in chain(p).items()] == [(0, DELAY), (0, IR), (1, DRIVE)], drag(one, 1, 3))
        tried("copied by a drag to path 2", lambda _, p: [(g // 20, m) for g, m in chain(p).items()] == [(0, DRIVE), (0, DELAY), (0, IR), (1, DRIVE)],
              drag(one, 1, 3, "copy"))
        tried("copied by a drag between two", lambda _, p: sorted(chain(p).values()) == sorted([DRIVE, DRIVE, DELAY, IR]), drag(one, 0, three - 1, "copy"))
        tried("input A of path 1 copied to path 2", lambda _, p: p.routing()[0].inputs[0].source == p.routing()[1].inputs[0].source,
              pick(0, "inputA"), ("edit", {"what": "copy"}), pick(1, "inputA"), ("edit", {"what": "paste"}))
        # the player's own values: gain at 0.77 kept, then a new one of the model has them, and the factory's come back
        gain = lambda p: [round(b.values[0], 3) for b in p.blocks() if files.models[b.model].base == DRIVE]
        factory = gain(preset())[0]
        name = lambda: {"dsp": 0, "id": session.view.ids.name_at(one)}
        session.ask(lambda: session.set_value(one, 0, 0.77))
        desk.rest()
        desk.ask("userDefault", name())
        tried("a new one has the player's own values", lambda _, p: gain(p) == [0.77, 0.77], add(5, DRIVE))
        tried("factory default", lambda _, p: gain(p) == [factory], ("factoryDefault", name))
        tried("a new one has the factory's again", lambda _, p: gain(p) == [0.77, factory], add(5, DRIVE))
        # a command: typed on a switch, cut, pasted on another
        kind = lambda p, source: next(e for e in session_commands(desk) if e["source"] == source)["type"]
        tried("a command cut and pasted on another switch", lambda _, p: (kind(p, 6), kind(p, 7)) == (0, 1),
              ("command", {"what": "type", "source": 6, "type": 1}), ("command", {"what": "cut", "source": 6}),
              ("command", {"what": "paste", "source": 7}))
        ok("each command is gone after Undo", (kind(None, 6), kind(None, 7)) == (0, 0))
    finally:
        try:
            session.ask(lambda: session.load(first.setlist, first.number))
            time.sleep(6)
            desk.rest()
            bad += not ok("the first preset is loaded again, not edited", session.view.place == first and not desk.client.current().edited)
            print(f"{bad} FAILED" if bad else "all ok")
        finally:
            session.close()
    return bad


def session_commands(desk):
    from hxhost import commands
    return commands.listed(desk.session.view.preset, getattr(desk.shown.models, "every_control", None))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-hands-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), (int(sys.argv[2]), int(sys.argv[3])), Path(data)) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
