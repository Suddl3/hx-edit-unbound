"""The host on a made-up Floor whose cable restart1.js --fake can pull: the request "cut" (seconds away) does it.

    python cut_host.py PRESETS_FOLDER DATA_FOLDER        (HX_EDIT_DIR: HX Edit's folder)
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fakefloor.folder import read_folder                   # noqa: E402
from hxhost import main as host                            # noqa: E402
from hxhost.floorfacts import FloorFacts                 # noqa: E402
from hxhost.floorjobs import FloorJobs                   # noqa: E402
from hxhost.transport import Timing                        # noqa: E402


def lines(source, floor):
    for text in source:
        line = json.loads(text)
        if line.get("name") == "cut":
            floor.lose_link(away=line["value"])
        else:
            yield text


if __name__ == "__main__":
    source, out = host._pipes()
    floor = read_folder(Path(sys.argv[1]))
    shown = host.Files(Path(os.environ.get("HX_EDIT_DIR") or host.HX_EDIT), Path(sys.argv[2]))
    transport = floor.transport(Timing(purge=0.0, between=0.0, settle=0.0))
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    host.serve(transport, shown, lines(source, floor), out, areas=host.make_areas(jobs, facts, shown, Path(sys.argv[2])),
               ask_firmware=facts.learn)
    sys.stderr.flush()
    os._exit(0)
