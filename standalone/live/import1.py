"""A setlist and a bundle imported on the real Floor. WRITES STORAGE: FACTORY 2 (all 128), then three places of FACTORY 1 and 2.

    python import1.py BACKUP.hxb DATA_FOLDER setlist|bundle --go

BACKUP.hxb: a backup that restore1.py has just shown to be as the Floor is ("has all of this already"); both setlists must be full in it.
What is imported comes from it: the presets of the other setlist. Each place is read back afterwards. Put back with restore1.py BACKUP.hxb --go.
"""
import os
import sys
from pathlib import Path

from files1 import HX_EDIT, Run


def main() -> int:
    if len(sys.argv) != 5 or sys.argv[3] not in ("setlist", "bundle") or sys.argv[4] != "--go":
        sys.exit(__doc__)
    backup, data, kind = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
    os.environ["LOCALAPPDATA"] = str(data / "editor")       # (before any of the editor's modules is loaded)
    from hxhost import hxbackup, hxfiles
    from hxhost.area_files import FilesArea
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    from hxhost.kept import Kept
    from hxhost.main import Files, _Models
    from hxhost.presetstore import Held
    from hxhost.floorusb import usb_transport
    lists = hxbackup.read(backup.read_bytes()).setlists
    assert all(preset is not None for n in (0, 1) for preset in lists[n].presets), "a place that is empty cannot be put back"
    if kind == "setlist":
        file, wanted = data / "import1.hls", {(1, n): lists[0].presets[n] for n in range(128)}
        file.write_bytes(hxfiles.write_setlist(lists[0]))
    else:
        file, wanted = data / "import1.hlb", {(s, n): lists[1 - s].presets[n] for s in (0, 1) for n in (5, 64, 127)}
        parts = [hxfiles.FileSetlist(one.name, tuple(wanted.get((s, n)) for n in range(128))) for s, one in enumerate(lists)]
        file.write_bytes(hxfiles.write_bundle("Made for a check", parts))
    files, transport = Files(HX_EDIT, data), usb_transport()
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    run = Run(transport, files, FilesArea(jobs, _Models(files), facts, data, Kept(data / "replaced presets")), facts.learn, 60)
    session, store, catalog = run.session, run.area._store, run.area._catalog

    def load(place):
        session.ask(lambda: session.load(*place))
        run.check(f"on {place}", lambda: session.view.place and (session.view.place.setlist, session.view.place.number) == place)
    try:
        if not (run.check("connected", lambda: session.view.connected and session.view.preset and session.view.names)
                and run.check("nothing unsaved on the Floor", lambda: not session.client.current().edited, 1)):
            return 1
        load((1, 0) if kind == "setlist" else (0, 0))

        def go(question: dict) -> int:
            print("ASKED " + question["text"], flush=True)
            return 0
        run.answer = go
        told = len(run.notices)
        run.job(f"the {kind} imported", "importSetlist" if kind == "setlist" else "importBundle", file, 600)
        print("     " + "\n     ".join(run.notices[told:]), flush=True)
        there = store.read_all(list(wanted))
        wrong = [spot for spot, one in wanted.items() if not there[spot] or there[spot].name.strip() != one.name.strip()      # (an import takes the spaces off)
                 or not store.same(Held(one.name, there[spot].blob), hxbackup_held(one, catalog))]
        run.check(f"all {len(wanted)} places hold what the file has {wrong[:5]}", lambda: not wrong, 0.1)
        load((0, 0))
        return 0 if run.good else 1
    finally:
        run.close()


def hxbackup_held(preset, catalog):
    from hxhost.presetstore import Held
    return Held(preset.name, preset.preset(catalog)[0].encode())


if __name__ == "__main__":
    sys.exit(main())
