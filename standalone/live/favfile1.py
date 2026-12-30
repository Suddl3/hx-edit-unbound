"""The favourites written to a file and read in again on the real Floor, through the program's own code; then the copies deleted.

    python favfile1.py OUT_FOLDER --go

WRITES STORAGE: an import adds the file's favourites at the END of the list, where only as many as were added are deleted again, the
last first. What was there is read first, kept in OUT_FOLDER and compared byte for byte afterwards. Refuses an edited preset.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from favs1 import every, names, values                      # noqa: E402
from files1 import HX_EDIT, Run                             # noqa: E402
from hxhost import wire                                     # noqa: E402
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.area_favourites import FavouritesArea           # noqa: E402
from hxhost.choices import Choices                          # noqa: E402
from hxhost.floorfacts import FloorFacts                    # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.main import Files, _Models                      # noqa: E402
from hxhost.floorusb import usb_transport                   # noqa: E402


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    file, transport = out / "favourites.json", usb_transport()
    file.unlink(missing_ok=True)
    files, jobs = Files(HX_EDIT, out), FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    run = Run(transport, files, FavouritesArea(jobs, _Models(files), ClipArea(EditArea()), Choices(out)), facts.learn, 60)
    client = run.session.client
    try:
        if not (run.check("connected", lambda: run.session.view.connected and run.session.view.preset)
                and run.check("nothing unsaved on the Floor", lambda: not client.current().edited, 1)):
            return 1
        first = every(client)
        (out / f"favourites-{time.strftime('%Y%m%d-%H%M%S')}.msgpack").write_bytes(wire.pack(list(first)))
        own = names(client)
        if not run.check(f"{len(own)} favourites there", lambda: own, 0.1):
            return 1
        run._choose({"kind": "exportFavourites", "paths": [str(file)]})
        if not run.check("exported", lambda: any(told.endswith("exported.") for told in run.notices)):
            return 1
        try:
            run._choose({"kind": "importFavourites", "paths": [str(file)]})
            run.check("imported", lambda: any(told.endswith("added at the end.") for told in run.notices))
            run.check("listed once more, at the end", lambda: names(client) == own + own, 1)
            run.check("each copy has the values of its own", lambda: all(
                values(client, len(own) + n) == values(client, n) for n in range(len(own))), 0.1)
        finally:
            print("     " + " | ".join(run.notices), flush=True)
            added = names(client)[len(own):]
            if added == own[:len(added)]:
                for number in reversed(range(len(own), len(own) + len(added))):
                    client.delete_favourite(number)
            run.check("the favourites are byte for byte as before", lambda: every(client) == first, 1)
        return 0 if run.good else 1
    finally:
        run.session.close()


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])) if sys.argv[2:] == ["--go"] else __doc__)
