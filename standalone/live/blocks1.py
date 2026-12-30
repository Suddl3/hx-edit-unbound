"""Blocks no preset at hand shows, as an import makes them, against the real Floor's own; then a made-up HX Stomp preset. Edit buffer only:
nothing is saved, and the loaded preset is loaded again at the end.

    python blocks1.py HX_EDIT_FOLDER SETLIST NUMBER       an empty preset ("New Preset"), which is loaded for it

Each block is added by the Floor's own command and its bytes are read: they must be those tone.py makes of the same block in a file. Then
tone.py's go to the Floor in a whole buffer, as an import's do, and must come back as they went. The dual IR, which tone.py refuses, is only shown.
"""
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost import edits                                    # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.client import EMPTY_NAME                        # noqa: E402
from hxhost.hxfiles import FilePreset                       # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import Place                            # noqa: E402
from hxhost.tone import ToneError, block_entry, element_of, short, tone_of      # noqa: E402

GRID = 2                                                    # the place the blocks go to: path 1, lane A, the second
SETTLE, LOADED = 0.4, 6                                     # seconds after a change, after a load
LOOPERS = ("HD2_LooperOneSwitch", "VIC_LooperShuffling", "ShufflingLooper")
TRIED = [(symbol, form) for symbol in LOOPERS for form in ("", "stereo")] + [(symbol, "") for symbol in (
    *(f"HD2_SendMono{n}" for n in (3, 4)), "HD2_SendStereo1_2", "HD2_SendStereo3_4", *(f"HD2_ReturnMono{n}" for n in (1, 2, 3, 4)),
    "HD2_ReturnStereo1_2", "HD2_ReturnStereo3_4", "HD2_FXLoopStereo1_2", "HD2_FXLoopStereo3_4", "HD2_ImpulseResponse1024Dual")]
STOMP = 2162694


def stomp_tone(models):
    """A drive on footswitch 1 with a value in the snapshots, a 1 Switch Looper on footswitch 2, a second drive in lane B, which goes to the send."""
    drive = models.find("HD2_DistMinotaur")
    value = drive.params[0].id
    block = lambda symbol, place, lane=0: {"@model": symbol, "@enabled": True, "@stereo": False, "@path": lane, "@position": place}
    switch = lambda n, label: {"@fs_index": n, "@fs_enabled": True, "@fs_label": label, "@fs_ledcolor": 0, "@fs_momentary": False, "@fs_primary": True}
    shot = lambda n: {"@name": f"Part {n + 1}", "@valid": True, "@tempo": 120.0,
                      "controllers": {"dsp0": {"block0": {value: {"@fs_enabled": False, "@value": 0.2 * (n + 1)}}}}}
    return {"global": {"@topology0": "SAB", "@topology1": 0, "@tempo": 120.0, "@current_snapshot": 0}, "dsp1": {},
            "dsp0": {"inputA": {"@input": 1}, "outputA": {"@output": 1}, "outputB": {"@output": 6, "Type": True}, "split": {"@position": 2},
                     "block0": block(drive.base, 0), "block1": block("HD2_LooperOneSwitch", 1), "block2": block(drive.base, 3, 1)},
            "footswitch": {"dsp0": {"block0": switch(1, drive.name), "block1": switch(2, "Looper")}},
            "controller": {"dsp0": {"block0": {value: {"@controller": 9, "@min": 0.0, "@max": 1.0}}}}, **{f"snapshot{n}": shot(n) for n in range(3)}}


def near(node):
    """Floats as far as 32 bits hold them."""
    if isinstance(node, (dict, list)):
        return {key: near(inner) for key, inner in node.items()} if isinstance(node, dict) else [near(inner) for inner in node]
    return short(node) if type(node) is float else node


def leaves(node, path=()):
    """{path: value}, without the switches' labels, which the Floor writes itself."""
    if isinstance(node, dict):
        return {at: value for key, inner in node.items() if key != "@fs_label" for at, value in leaves(inner, (*path, key)).items()}
    return {path: node}


def tried(desk, models):
    """How many blocks failed. Each is taken away again."""
    bad = 0

    def element():
        time.sleep(SETTLE)
        return near(Preset.decode(desk.client.read_edit_buffer()).value(Preset.path_of(GRID)))

    def back(name):
        desk.ask("undo")
        if element() != empty:
            raise Failed(f"{name} was not undone")

    empty = element()
    ok("its second place is free", empty[19] == 8, stop=True)
    for symbol, form in TRIED:
        name, before = f"{symbol}{', stereo' if form else ''}", len(desk.posts("notice"))
        plain = models.body(models.find(symbol, bool(form)).id)
        write(desk, lambda p: edits.change_model(p, GRID, plain, name))     # (by the small command: the Floor makes it)
        own = element()
        if own == empty:
            bad += not ok(f"{name}: not added, said {[m['text'] for m in desk.posts('notice')[before:]]}", False)
            continue
        back(name)
        try:
            made = near(element_of(*block_entry(own, models), models)[0])
        except ToneError as error:
            print(f"     {name}: {error}. The Floor's: {own}", flush=True)
            continue
        bad += not ok(f"{name}: the Floor's own is what an import makes", own == made)
        if own != made:
            print(f"       import {made}\n       Floor  {own}", flush=True)
        write(desk, lambda p: replace(edits.change_model(p, GRID, made, name), do_command=None))
        there = element()
        bad += not ok(f"{name}: written in a whole buffer, it is there" + ("" if there == made else f" as {there}"), there == made)
        back(name)
    return bad


def write(desk, make):
    desk.session.ask(lambda: desk.session.edit(make(desk.session.view.preset)))
    desk.rest()


def stomp(desk, models):
    """1 if an HX Stomp's preset is not on the Floor as it was sent."""
    preset, notes = FilePreset("Made up", stomp_tone(models), device=STOMP).preset(models)
    print("     " + " ".join(notes), flush=True)
    write(desk, lambda p: edits.Edit("import", (((), p.node(()), preset.node(())),)))
    time.sleep(SETTLE)
    sent, there = (leaves(tone_of(p, models)) for p in (preset, Preset.decode(desk.client.read_edit_buffer())))
    automatic = lambda path: path[-1] == "@fs_ledcolor" and sent.get(path) == 0        # (the Floor puts its own colour there at once)
    other = sorted(path for path in sent.keys() | there.keys() if sent.get(path) != there.get(path) and "@cursor" not in path[-1] and not automatic(path))
    for path in other[:20]:
        print(f"       {'.'.join(path)}: sent {sent.get(path)}, Floor {there.get(path)}")
    return not ok("an HX Stomp's preset is on the Floor as it was sent", not other)


def run(transport, files, place):
    desk = Desk(transport, files, [EditArea()])
    try:
        desk.start()
        first = desk.session.view.place
        ok("the preset is an empty one", desk.client.preset_names(place[0])[place[1]].name == EMPTY_NAME, stop=True)
        desk.load(Place(*place, EMPTY_NAME))
        time.sleep(LOADED)
        now = desk.session.view.place
        ok("loaded", (now.setlist, now.number) == place, stop=True)
        try:
            bad = tried(desk, files.models) + stomp(desk, files.models)
        finally:
            desk.load(first)
            time.sleep(LOADED)
            back = ok("the first preset is loaded again, not edited", desk.session.view.place == first and not desk.client.current().edited)
        bad += not back
        print(f"{bad} FAILED" if bad else "all ok")
        return bad
    finally:
        desk.session.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-blocks-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), (int(sys.argv[2]), int(sys.argv[3]))) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
