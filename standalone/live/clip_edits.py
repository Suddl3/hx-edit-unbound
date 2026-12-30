"""Copy, cut, paste and clear of blocks, copy and paste of a snapshot, on the real Floor's edit buffer; nothing is stored.

    python clip_edits.py HX_EDIT_FOLDER S_PPP --go

S_PPP: a preset to try it on (setlist and number from 0), with two blocks and a free place in lane A of one path, and no NAM A2
Full. Refuses to start with unsaved changes. Each change is asked as the menu asks it, compared with the Floor's own buffer, and
undone. Ends by loading the preset it began with.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import _content, _sound                 # noqa: E402
from hxhost.view import Place                               # noqa: E402


def run(transport, shown, setlist, number) -> None:
    edit = EditArea()
    desk = Desk(transport, shown, [edit, ClipArea(edit)])
    session = desk.session

    def chain():
        return {b.grid: shown.models[b.model].base for b in session.view.preset.blocks()}

    def bypasses(preset):
        return [s.bypass for s in preset.snapshots()]

    def step(what, name, grid, right, undo=True):
        if grid is not None:
            session.ask(lambda: session.select(grid))
            desk.rest()
        before, at, said = session.view.preset, session.view.undo.at, len(desk.posts("notice"))
        desk.ask("edit", {"what": name})
        after = session.view.preset
        ok(what, right(before, after))
        floor = Preset.decode(desk.client.read_edit_buffer())
        ok("  one step, and what is shown is the Floor's", session.view.undo.at == at + 1 and _sound(floor) == _sound(after)
           and bypasses(floor) == bypasses(after))
        for message in desk.posts("notice")[said:]:
            print("     said:", message["text"])
        if undo and session.view.undo.at > at:
            desk.ask("undo")
            ok("  undone by one", _sound(session.view.preset) == _sound(before) and session.view.preset.controllers() == before.controllers()
               and bypasses(session.view.preset) == bypasses(before))
    try:
        desk.start()
        first = session.view.place
        desk.load(Place(setlist, number, ""))
        place, start = session.view.place, session.view.preset
        ok("loaded", (place.setlist, place.number) == (setlist, number), stop=True)
        lanes = [[b for b in start.blocks() if b.dsp == dsp and b.lane == 0 and b.type == "block"] for dsp in (0, 1)]
        lane = next((x for x in lanes if len(x) > 1 and sum(b.dsp == x[0].dsp and b.lane == 0 for b in start.blocks()) < 8), None)
        ok("a path with two blocks and a free place in lane A", lane is not None, stop=True)
        ok("no NAM A2 Full", "HD2_AmpNAMA2Full" not in chain().values(), stop=True)
        light = min(lane, key=lambda b: shown.models[b.model].load)     # (so that a second one fits)
        other = next(b for b in lane if b is not light)
        print("     blocks:", chain(), "copied:", light.grid)
        try:
            session.ask(lambda: session.select(light.grid))
            desk.ask("edit", {"what": "copy"})

            def pasted(before, after):
                """One block more, like the copied one and with its assignments."""
                moved = {c.param for c in before.controllers() if c.grid == light.grid}         # (a pedal may move them at any time)
                like = lambda b: (b.model, b.enabled, [v for n, v in enumerate(b.values) if n not in moved])
                mine = [b.grid for b in after.blocks() if like(b) == like(light)]
                owned = [sorted((int(c.source), c.param) for c in after.controllers() if c.grid == grid) for grid in mine]
                ok(f"  its assignments, {len(moved)}, are on each", len(owned) >= 2 and all(o == owned[0] and len(o) >= len(moved) for o in owned))
                return len(after.blocks()) == len(before.blocks()) + 1 and len(mine) >= 2 and \
                    len(after.controllers()) == len(before.controllers()) + len(owned[0])
            step("paste over another block", "paste", other.grid, lambda _, after: (after.block(other.grid).model, after.block(other.grid).values)
                 == (light.model, light.values))
            step("paste before", "pasteBefore", other.grid, pasted)
            step("paste after", "pasteAfter", other.grid, pasted)
            step("paste at the input", "paste", 20 * other.dsp, pasted)
            step("paste at the output", "paste", 20 * other.dsp + 9, pasted)
            step("cut", "cut", light.grid, lambda before, after: after.block(light.grid) is None
                 and len(after.blocks()) == len(before.blocks()) - 1)
            step("clear all blocks", "clearAll", None, lambda _, after: not after.blocks())
            # a snapshot: one bypass changed in the first of two, then that one over the other
            here = start.current_snapshot
            there = 1 if here != 1 else 0
            session.ask(lambda: session.set_bypass(light.grid, not light.enabled))
            desk.rest()
            held = session.view.preset.snapshots()[here]
            desk.ask("edit", {"what": "copySnapshot"})
            desk.ask("snapshot", there)
            ok("the other snapshot", session.view.preset.current_snapshot == there)
            blocks = [b.grid for b in start.blocks()]
            step("paste a snapshot", "pasteSnapshot", None, lambda _, after: after.current_snapshot == there
                 and [after.snapshots()[there].bypass[g] for g in blocks] == [held.bypass[g] for g in blocks])
        finally:
            desk.load(place)
            ok("loaded again, as it was", session.view.place == place and not session.view.changed
               and _content(session.view.preset) == _content(start))
            desk.load(first)
            ok("back on the first preset", session.view.place == first and not session.view.changed)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] != "--go":
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), *(int(n) for n in sys.argv[2].split("_")))
        except Failed as error:
            sys.exit(f"stopped: {error}")
