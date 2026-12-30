"""The host for rows1.js on a made-up Floor with HX Unbound's settings; the request "foot" does what a foot does at the unit.

    python rows_host.py --fake PRESETS_FOLDER --data DATA_FOLDER [--library FOLDER] [--real]        (HX_EDIT_DIR: HX Edit's folder)

"foot" has {"do": "preset"|"snapshot"|"bypass"|"value"|"setting"|"select", "args": [...]}: FakeFloor's foot_* of that name,
"select" for the block picked at the unit (its grid place), "install" for a firmware install, "lites" for captures of the library
that are in IR slots, "damage" for a version damaged in the store, "pull" for the cable pulled for some seconds,
"slow" for a conversion that takes some seconds, and "die" for a crash of the host.
TONE3000 is made up (rows4_tone.js): neither the site nor a key of anyone's is used.
The Floor has the capture store of the tests, and captures are "converted" without the converter. --real: by the real one,
and every other program the editor starts (training, level measurer, A/B renderer) runs as it is, but for sound: the measurer
gets live/made_up_sound for its sound devices, and what would be played on this PC is only noted. The programs started are
written to DATA_FOLDER/started.json at the end. It needs HX_EDIT_NAM_TRAIN_PYTHON: nothing is ever downloaded.
"""
import argparse
import dataclasses
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "tests")]
if "--data" in sys.argv:                                  # (some of the editor's modules fix their folder when they are loaded)
    os.environ["HXU_TEST_LOCALAPPDATA"] = str((Path(sys.argv[sys.argv.index("--data") + 1]) / "editor").resolve())
import editor_doubles as doubles                          # noqa: E402  (first: it puts the editor's modules on the path)
import floor_amps                                         # noqa: E402
import floor_capture_store                                # noqa: E402
from fakefloor.folder import read_folder                   # noqa: E402
from fakefloor.presets import PresetBlobs, plain_element    # noqa: E402
from hxhost import irfile                                   # noqa: E402
from hxhost import main as host                            # noqa: E402
from hxhost import toolpipe                                # noqa: E402
from hxhost.floorfacts import FloorFacts                   # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.protocol import Service                         # noqa: E402
from hxhost.toollink import IDENTIFY                        # noqa: E402
from hxhost.floorjobs import FloorJobs                     # noqa: E402
from hxhost.transport import Timing                        # noqa: E402
from settings_rig import unbound                           # noqa: E402
from test_floor_amps import convert as amp_files, lite_file  # noqa: E402
from test_floor_store_queue import converter                # noqa: E402

held_table = {}                                             # what the Floor says of its store
converting = {"takes": 0}                                    # s for an amp's version
build = {"ver": "test"}                                     # and of its firmware


def elements(shown):
    """A new block as the Floor makes it: the model's own values, each of its kind (a NAM block's Index is whole)."""
    def element(model, cab, kind, on):
        found = plain_element(model, cab, kind, on)
        try:
            values = list(shown.models[model].defaults)
        except KeyError:
            return found
        found[20][11] = {2: len(values), 3: len(values), 4: values}
        return found
    return PresetBlobs(element)


def made_for(spec):
    """The store's facts with the layout the converter of Fulls says, asked with a made-up Full."""
    from hxhost.editor import module
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "Made.nam"
        subprocess.run(["node", "-e", "require('fs').writeFileSync(process.argv[2], require(process.argv[1]).nam(1, 'amp', true))",
                        str(HERE / "live" / "rows4_seed.js"), str(file)], check=True, stdin=subprocess.DEVNULL)
        said = module("floor_raw_converter").to_raw_v1(file)[1]
    return dataclasses.replace(spec, layout=said["layout"], vmap=said["vmap"])


def store(floor, real=False):
    """The capture store of HX Unbound on the made-up Floor, with its Lite and Pedal versions. real: the converters are left alone."""
    if real:                                                # (it takes what the real converter of Fulls makes)
        doubles.store_tests.STORE = made_for(doubles.store_tests.STORE)
    held = doubles.with_store(floor, doubles.store_tests.FakeFloor(versions=True))
    spec = doubles.store_tests.STORE
    table = {"fmt": spec.fmt, "n": spec.n, "lo": spec.lo, "hi": spec.hi, "layout": spec.layout, "vmap": spec.vmap,
             "put_max": spec.put_max, "kinds": [1, 2, 3], "versions": 1}
    held_table.update(table)
    before = floor._editor.get(IDENTIFY)                    # (its settings, if it has them, are kept)
    floor.serve(Service.EDITOR, IDENTIFY, lambda params: {
        **(before(params) if before else {}), "fmt": 1, **build, "feat": [], "store": held_table,
        "blocks": [[380, 2800], [383, 100], [517, 7500], [768, 2800], [516, 2100], [572, 1900]]})
    if real:
        return held
    convert = converter()
    floor_capture_store._default_convert = lambda path, timeout: convert(path)
    floor_capture_store._default_convert_lite = lambda library, item, timeout=None: lite_file(item["identity"], item["variant"])
    made = amp_files()
    floor_amps.default_convert = lambda library, identity, variant, timeout=None: (time.sleep(converting["takes"]), made(identity, variant))[1]
    return held


def real_programs(data):
    """The programs the editor starts are the real ones; none of them, and nothing here, gets at a sound device of this PC."""
    from hxhost.editor import module
    python, sound = os.environ.get("HX_EDIT_NAM_TRAIN_PYTHON", ""), HERE / "live" / "made_up_sound"
    os.environ["PYTHONPATH"], os.environ["HXU_MADE_UP_SOUND"] = str(sound), str(data / "made-up-sound.txt")
    found = subprocess.run([python, "-c", "import sounddevice; print(sounddevice.__file__)"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL).stdout.strip() if Path(python).is_file() else ""
    if not found or Path(found).resolve().parent != sound.resolve():
        sys.exit("--real needs HX_EDIT_NAM_TRAIN_PYTHON, a Python that takes the made-up sound devices")
    module("nam_ab").Player.play = lambda self, path: print("PLAYED", Path(path).name, Path(path).is_file())
    module("nam_ab").Player.stop = lambda self: None
    module("nam_tools").ToolsJob = None                     # (no download, whatever is pressed)
    module("nam_optimize").LIGHT_STEPS = 40                 # (3000 take ten minutes)
    # The Floor tools on a pipe of this run's own: another editor's on this PC would lead them to its Floor.
    # (away from Windows each host has a socket of its own by itself)
    if sys.platform == "win32":
        os.environ["HXU_LINK_PIPE"] = r"\\.\pipe\hxu-rows-" + uuid.uuid4().hex
        toolpipe.ToolPipe.__init__.__defaults__ = (os.environ["HXU_LINK_PIPE"],)
    started, begin = [], subprocess.Popen.__init__

    def noted(self, args, *rest, **more):
        begin(self, args, *rest, **more)
        started.append((time.strftime("%H:%M:%S"), args, self))
    subprocess.Popen.__init__ = noted
    file = data / "started.json"                            # (a restart of the editor adds to it)
    earlier = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else []
    return lambda: file.write_text(json.dumps(
        earlier + [{"at": at, "exit": process.poll(), "program": [Path(str(word)).name for word in args if not str(word).startswith("{")]}
         for at, args, process in started], indent=1), encoding="utf-8")


def site():
    """TONE3000's answers to the host, made up: one tone with two profiles, a Lite each. Its pages are rows4_tone.js's."""
    from hxhost.editor import module
    tone = {"id": 7, "title": "Made Site", "gear": "amp", "format": "nam", "url": "https://www.tone3000.com/tones/made-site"}
    models = [{"id": n, "name": name, "architecture_version": "2", "model_url": f"https://www.tone3000.com/api/v1/files/{n}"}
              for n, name in ((31, "Clean"), (32, "Loud"))]

    def read_url(url, *, token=None, form=None, limit=0):
        at = url.split("?")[0].rsplit("/api/v1/", 1)[1]
        if at.startswith("files/"):
            return subprocess.run(["node", "-p", f"require(process.argv[1]).nam({int(at[6:])})", str(HERE / "live" / "rows4_seed.js")],
                                  check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout
        found = {"oauth/token": {"access_token": "made-up"}, "tones/7": tone, "models": {"data": models, "total_pages": 1}}
        return json.dumps(found[at]).encode()
    module("tonesite").read_url = read_url
    os.environ["T3K_PUBLISHABLE_KEY"] = "t3k_pub_made_up"


def lites(floor, library, slots):
    """Captures of the library in IR slots, as a player has them from before the Floor had a store: [[slot, name]]."""
    from hxhost.editor import module
    convert, entries = module("floor_lite_store"), json.loads((library / "catalog.json").read_text(encoding="utf-8"))
    for slot, name in slots:
        identity = next(key for key, entry in entries.items() if entry["name"] == name)
        samples = convert.payload_from_file(library / f"{identity}.nam", "original")
        with floor._lock:
            floor.irs[slot - 1], floor.ir_samples[slot - 1] = (name, irfile.digest(samples)), samples


def output_levels(floor):
    """[[preset or "now", path 1's output Level]] as the Floor holds them, of the loaded preset and the first few stored ones."""
    stored = [["now", floor.buffer]] + [[number, floor.presets[floor.setlist, number].blob] for number in range(4)]
    return [[name, Preset.decode(blob).routing()[0].outputs[0].values[1]] for name, blob in stored]


def foot(floor, do, args):
    if do == "damage":
        held.damage(*args)
        floor.lose_link()                                   # (the editor reads the store again)
    elif do == "lites":
        lites(floor, asked.library, args)
        floor.lose_link()
    elif do == "litesUnsaid":                               # (nothing tells the editor)
        lites(floor, asked.library, args)
    elif do == "kinds":                                     # (a firmware whose store takes these kinds only)
        held_table["kinds"] = args
        floor.lose_link()
    elif do == "die":                                       # (the host crashes; the Floor stays on)
        keep(floor, Path(os.environ["HXU_ROWS_STATE"]), False)
        os._exit(1)
    elif do == "slow":                                      # (an amp's version takes so many seconds to convert)
        converting["takes"] = args[0]
    elif do == "pull":                                      # (the cable, for so many seconds)
        floor.lose_link(away=args[0])
    elif do == "levels":
        (asked.data / args[0]).write_text(json.dumps(output_levels(floor)), encoding="utf-8")
    elif do == "select":
        with floor._lock:
            floor.selected = args[0]
            floor._tell_selected()
    else:
        getattr(floor, "foot_" + do)(*args)


def keep(floor, file, load):
    """The edit buffer across a restart of the editor (HXU_ROWS_STATE), as a Floor that stays on keeps it."""
    if load:
        if file.exists():
            was = json.loads(file.read_text(encoding="utf-8"))
            floor.setlist, floor.preset, floor.name = was["setlist"], was["preset"], was["name"]
            floor.buffer, floor.edited = bytes.fromhex(was["buffer"]), was["edited"]
    else:
        file.write_text(json.dumps({"setlist": floor.setlist, "preset": floor.preset, "name": floor.name,
                                    "buffer": floor.buffer.hex(), "edited": floor.edited}), encoding="utf-8")


def install(floor, settings, changed):
    """What a firmware install does: the settings changed, [[id, default]], are as the firmware has them, it is another build, and it restarts."""
    build["ver"] = "next"
    for setting, default in changed:
        settings.values[setting] = type(settings.values[setting])(default)
    floor.lose_link()


def lines(source, floor, settings):
    for text in source:
        line = json.loads(text)
        if line.get("name") == "foot":
            do, args = line["value"]["do"], line["value"]["args"]
            install(floor, settings, args) if do == "install" else foot(floor, do, args)
        else:
            yield text


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--real", action="store_true")
    parser.add_argument("--hx-edit", type=Path, default=Path(os.environ.get("HX_EDIT_DIR") or host.HX_EDIT))
    asked = parser.parse_args()
    source, out = host._pipes()
    note = real_programs(asked.data) if asked.real else lambda: None
    site()
    shown = host.Files(asked.hx_edit, asked.data)
    floor = read_folder(asked.fake, elements(shown))
    settings = unbound(floor)
    held, floor.tool_port = store(floor, asked.real), asked.real
    for slot, name in ((4, "Made Hall"), (9, "Made Box")):
        samples = bytes([slot]) + bytes(irfile.BYTES - 1)
        floor.irs[slot], floor.ir_samples[slot] = (name, irfile.digest(samples)), samples
    kept = Path(os.environ["HXU_ROWS_STATE"]) if os.environ.get("HXU_ROWS_STATE") else None
    if kept:
        keep(floor, kept, True)
    transport = floor.transport(Timing(purge=0.0, between=0.0, settle=0.0))
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    host.serve(transport, shown, lines(source, floor, settings), out, areas=host.make_areas(jobs, facts, shown, asked.data, asked.library),
               ask_firmware=facts.learn, work=jobs.work)
    note()
    if kept:
        keep(floor, kept, False)
    sys.stderr.flush()
    os._exit(0)
