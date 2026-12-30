"""Blocks no preset at hand shows, made on the real Floor as a page asks for them: sends, returns, loops, dual IRs, loopers, older cabs,
mono and stereo. Edit buffer only: nothing is saved, and the loaded preset is loaded again at the end.

    python forms1.py HX_EDIT_FOLDER SETLIST NUMBER        an empty preset ("New Preset"), which is loaded for it

Each is added, the Floor's own buffer is read and compared with the editor's, and Undo takes it away again. "said": the editor's words.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost import edits_assign as assign                   # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.preset import PLACES, Preset                    # noqa: E402
from hxhost.client import EMPTY_NAME                         # noqa: E402

SINGLE = [("Send 3", "HD2_SendMono3"), ("Send 1/2", "HD2_SendStereo1_2"), ("Return 1", "HD2_ReturnMono1"), ("Return 1/2", "HD2_ReturnStereo1_2"),
          ("FX Loop 1/2", "HD2_FXLoopStereo1_2"), ("Dual IR", "HD2_ImpulseResponse1024Dual")]
BOTH = [("6 Switch Looper", "HD2_Looper"), ("1 Switch Looper", "HD2_LooperOneSwitch"), ("Shuffling Looper", "VIC_LooperShuffling"),
        ("Minotaur", "HD2_DistMinotaur")]
TRIED = [(name, symbol, "") for name, symbol in SINGLE] \
    + [(f"{name}, {form}", symbol, form) for name, symbol in BOTH for form in ("mono", "stereo")]


def shown(preset):
    """{place: what the block is and has}"""
    out = {}
    for grid in range(2 * PLACES):
        b = preset.block(grid)                              # (None: empty, an input, an output, a split or a join)
        if b is None:
            continue
        out[grid] = (b.model, b.kind, b.cab, b.enabled, tuple(near(v) for v in b.values), tuple(near(v) for v in b.cab_values or ()))
    return out


def near(value):
    return round(value, 5) if type(value) is float else value


def run(transport, files, place):
    desk = Desk(transport, files, [EditArea()])
    try:
        desk.start()
        first = desk.session.view.place
        names = desk.client.preset_names(place[0])
        ok("the preset is an empty one", names[place[1]].name == EMPTY_NAME, stop=True)
        desk.session.ask(lambda: desk.session.load(*place))
        time.sleep(6)
        desk.rest()
        now = desk.session.view.place
        ok("loaded", (now.setlist, now.number) == place, stop=True)
        floor = lambda: shown(Preset.decode(desk.client.read_edit_buffer()))
        start, bad = floor(), 0

        def tried(name, *asked):
            nonlocal bad
            before = len(desk.posts("notice"))
            for what, value in asked:
                desk.ask(what, value)
            time.sleep(0.4)
            has, thinks = floor(), shown(desk.session.view.preset)
            said = [m["text"] for m in desk.posts("notice")[before:]]
            made = {g: v[:4] for g, v in has.items() if start.get(g) != v}
            good = has == thinks and bool(made)
            bad += not ok(f"{name}: {made}" + (f" said {said}" if said else ""), good)
            if has != thinks:
                for g in sorted({**has, **thinks}):
                    if has.get(g) != thinks.get(g):
                        print(f"       place {g}: editor {str(thinks.get(g))[:150]}\n                Floor  {str(has.get(g))[:150]}")
            return good

        def back(name):
            nonlocal bad
            for _ in range(8):
                if not desk.session.view.undo.at:
                    break
                desk.ask("undo")
            time.sleep(0.4)
            if floor() != start or shown(desk.session.view.preset) != start:
                bad += 1
                ok(f"{name}: undone", False)

        for name, symbol, form in TRIED:
            tried(name, ("add", {"dsp": 0, "lane": 0, "place": 1, "symbol": symbol, **({"form": form} if form else {})}))
            back(name)
        older = next(m for m in files.models.by_symbol.values() if m.legacy_cab is not None and m.cab is not None)
        tried(f"{older.name} with its older cab", ("add", {"dsp": 0, "lane": 0, "place": 1, "symbol": older.base, "cab": True, "form": "legacy"}))
        back("the older cab")
        single = next(m for m in files.models.by_symbol.values() if m.kind == 15)
        tried(f"two of {single.name}", ("add", {"dsp": 0, "lane": 0, "place": 1, "symbol": single.base, "form": "dual"}))
        back("two older cabs")
        tried("a drive, a return behind it, a looper behind that", *(
            ("add", {"dsp": 0, "lane": 0, "place": n, "symbol": s}) for n, s in ((1, "HD2_DistMinotaur"), (2, "HD2_ReturnMono1"), (3, "HD2_LooperOneSwitch"))))
        back("three blocks")
        for switch, name in ((assign.TOE, "the toe switch"), (7, "a footswitch")):
            desk.ask("add", {"dsp": 0, "lane": 0, "place": 1, "symbol": "HD2_DistMinotaur"})
            grid = next(g for g in shown(desk.session.view.preset) if g not in start)
            desk.session.ask(lambda: desk.session.edit(assign.assign_switch(desk.session.view.preset, grid, switch, "Minotaur")))
            desk.rest()
            time.sleep(1)
            path = (3, 8, switch)
            colours = [[use[11][6] for use in p.value(path) or [] if use[11].get(8) == grid] for p in (desk.session.view.preset,
                       Preset.decode(desk.client.read_edit_buffer()))]
            bad += not ok(f"the colour of {name}: editor {colours[0]}, Floor {colours[1]}", colours[0] == colours[1])
            back(name)
        desk.session.ask(lambda: desk.session.load(first.setlist, first.number))
        time.sleep(6)
        desk.rest()
        ok("the first preset is loaded again, not edited", desk.session.view.place == first and not desk.client.current().edited)
        print(f"{bad} FAILED" if bad else "all ok")
        return bad
    finally:
        desk.session.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-forms-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), (int(sys.argv[2]), int(sys.argv[3]))) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
