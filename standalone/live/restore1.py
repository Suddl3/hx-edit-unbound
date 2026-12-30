"""A whole backup restored on the real Floor. WRITES STORAGE (presets, IRs, settings) with --go; without it: shows what would change, and stops.

    python restore1.py BACKUP.hxb DATA_FOLDER [--go] [--hx-edit FOLDER]

Close HX Edit first. The area's own way: it first makes a backup of the Floor as it is now, in DATA_FOLDER\\backups, and asks.
No personal names are printed but in the area's question. After --go the Floor is compared with the backup once more.
To go back: the same script with the backup it made.
"""
import argparse
import os
import sys
from pathlib import Path

from files1 import HX_EDIT, Run


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("backup", type=Path)
    parser.add_argument("data", type=Path)
    parser.add_argument("--go", action="store_true")
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    given = parser.parse_args()
    data = given.data.resolve()
    os.environ["LOCALAPPDATA"] = str(data / "editor")       # (before any of the editor's modules is loaded)
    from hxhost.area_files import FilesArea
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    from hxhost.kept import Kept
    from hxhost.main import Files, _Models
    from hxhost.floorusb import usb_transport
    data.mkdir(parents=True, exist_ok=True)
    files, transport = Files(given.hx_edit, data), usb_transport()
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    run = Run(transport, files, FilesArea(jobs, _Models(files), facts, data, Kept(data / "replaced presets")), facts.learn, 60)
    try:
        if not run.check("connected", lambda: run.session.view.connected and run.session.view.preset and run.session.view.names):
            return 1
        if not run.check("nothing unsaved on the Floor", lambda: not run.session.client.current().edited, 1):
            return 1

        def answer(go: bool):
            def choose(question: dict) -> int:
                if question["text"].startswith("What of the backup"):
                    return 0                                # (everything)
                print("ASKED " + question["text"] + "\n" + question["detail"], flush=True)
                return 0 if go else question["cancel"]
            return choose
        for go in (True, False) if given.go else (False,):
            run.answer = answer(go)
            told = len(run.notices)
            run.job("restored" if go else "compared", "restoreBackup", given.backup.resolve(), 1500)
            print("     " + "\n     ".join(run.notices[told:]), flush=True)
        return 0 if run.good else 1
    finally:
        run.close()


if __name__ == "__main__":
    sys.exit(main())
