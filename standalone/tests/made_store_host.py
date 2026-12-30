"""The host on a made-up Floor with a capture store, none of the tools of other projects on the PC, and a made-up GitHub that has the real ones:
the commits the program names, out of checkouts on this PC. So what comes is checked against what the program knows, and it converts.

    python made_store_host.py --fake PRESETS_FOLDER --data DATA_FOLDER --library FOLDER --checkouts FOLDER

At the end DATA_FOLDER/seen.json says what the Floor's store holds, which programs ran and what GitHub was asked for."""
import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "tests"), str(HERE / "live")]
import rows_host as rows                                 # noqa: E402  (first: it puts the editor's modules on the path)
from hxhost import main as host                          # noqa: E402
from hxhost import toolfetch, toolpipe                   # noqa: E402
from hxhost.editor import module                         # noqa: E402
from hxhost.floorfacts import FloorFacts                 # noqa: E402
from hxhost.floorjobs import FloorJobs                   # noqa: E402
from hxhost.folders import ToolsFolder                   # noqa: E402
from hxhost.transport import Timing                      # noqa: E402
from made_tools import GitHub                            # noqa: E402

CONVERTERS = {"nam2ir.py", "floor_raw_converter.py"}     # the only programs that run here: neither knows of a Floor


def archive(checkouts, tool, form):
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(checkouts / tool.name), "archive", "--format=" + form, "--prefix=made-up/", tool.commit],
                          check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout


def store(floor, checkouts, folder):
    """The Floor's capture store with the layout that this commit's converter of Fulls makes: a firmware that fits it."""
    tarfile.open(fileobj=io.BytesIO(archive(checkouts, toolfetch.TOOLS[toolfetch.FLOOR], "tar"))).extractall(folder, filter="data")
    os.environ["HX_UNBOUND_FLOOR"] = str(folder / "made-up")
    try:
        return rows.store(floor, True)
    finally:
        del os.environ["HX_UNBOUND_FLOOR"]


def only_converters(ran):
    begin = subprocess.Popen.__init__

    def noted(self, args, *rest, **more):
        name = next((Path(str(word)).name for word in args if str(word).endswith(".py")), str(args[0]))
        ran.append(name)
        if name not in CONVERTERS:
            raise OSError(f"{name} is not run in this test")
        begin(self, args, *rest, **more)
    subprocess.Popen.__init__ = noted


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("--fake", "--data", "--library", "--checkouts"):
        parser.add_argument(name, type=Path, required=True)
    asked = parser.parse_args()
    source, out = host._pipes()
    github, ran = GitHub(), []
    github.zips = {tool.project: archive(asked.checkouts, tool, "zip") for tool in toolfetch.TOOLS.values()}
    toolfetch.SERVER = github.address
    os.environ["HXU_LINK_PIPE"] = r"\\.\pipe\hxu-rows-" + uuid.uuid4().hex      # (another editor's on this PC is left alone)
    toolpipe.ToolPipe.__init__.__defaults__ = (os.environ["HXU_LINK_PIPE"],)
    rows.site()
    shown = host.Files(Path(os.environ["HX_EDIT_DIR"]), asked.data)
    floor = rows.read_folder(asked.fake, rows.elements(shown))
    rows.unbound(floor)
    held = store(floor, asked.checkouts, asked.data / "firmware")
    # (a checkout beside this one is not what a player has)
    module("floor_send").ROOT = asked.data / "nowhere" / "src"
    module("floor_lite_store").CONVERTER = asked.data / "nowhere" / "nam2ir.py"
    shown.choices.followed = tools = ToolsFolder(toolfetch.Fetched(asked.data).folder)      # (as main.py does)
    tools(shown.choices.settings)
    only_converters(ran)
    transport = floor.transport(Timing(purge=0.0, between=0.0, settle=0.0))
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    host.serve(transport, shown, source, out, areas=host.make_areas(jobs, facts, shown, asked.data, asked.library), ask_firmware=facts.learn, work=jobs.work)
    region = [{"number": number, "place": place, "name": each["name"], "state": each["state"], "bytes": len(each["data"] or b"")}
              for (number, place), each in sorted(held.region.items())]
    (asked.data / "seen.json").write_text(json.dumps({"store": region, "ran": ran, "asked_of_github": [path for path, _ in github.asked]}), encoding="utf-8")
    sys.stderr.flush()
    os._exit(0)
