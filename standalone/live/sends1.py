"""Three captures sent to the real Floor's store one click after another, as the window does it: each to a free number of its own, the
second asked for the first one's number before; the last taken back while it waits, the others taken off again. WRITES STORAGE at free numbers only that no stored preset plays.

    python sends1.py FILE.nam FILE.nam FILE.nam [--hx-edit FOLDER]

Close HX Edit first. The captures are A2 Lites, none of them on the Floor yet: a Full would start the
converter of the firmware checkout. The library is a new one in a temporary folder. At the end the store
must hold what it held. The first send reads every preset. No names are printed.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from library import HX_EDIT, Run, _list, _unplayed         # noqa: E402


class Page(Run):
    def __init__(self, *given: Any):
        self.dones: list = []
        super().__init__(*given)

    def _line(self, line: dict) -> None:
        message = line.get("message") or {}
        if message.get("type") == "session" and message.get("kind") == "ampDone":
            self.dones.append(message["data"])
        super()._line(line)

    def amps(self) -> dict:
        return (self.last.get("library", {}).get("library") or {}).get("amps") or {}

    def numbers(self) -> set:
        """All that hold something, as the Floor's own count says."""
        return set(self.store()) | set(self.area._store.live.summary or ())


def run(transport: Any, shown: Any, areas: list, files: list, wait: float = 60) -> bool:
    page = Page(transport, shown, areas, wait)
    ids: list = []
    try:
        if not page.check("connected, the store's list read", page.store_read):
            return False
        before, store = page.numbers(), page.store()
        print(f"     {len(before)} numbers in use")
        for n, file in enumerate(files, 1):
            page.ask("chosen", {"kind": "nam", "paths": [str(file)]})
            if not page.check("a capture is in the library", lambda: len(page.area.library.entries()) == n):
                return False
            ids += [key for key in page.area.library.entries() if key not in ids]
        if not _list(page) or not page.check("none of them is on the Floor", lambda: page.amps() and not any(
                page.amps()["rows"][i].get("num") for i in ids), 2):
            return False
        page.area._players.read(page.session.client, threading.Event())
        free = [n for n in range(1, 129) if n not in before and _unplayed(page.area, n)][:3]
        if not page.check("three free numbers that no preset plays", lambda: len(free) == 3, 0.01):
            return False
        try:
            _send(page, ids, free)
            page.check("the numbers of before are as they were", lambda: store.items() <= page.store().items())
        finally:
            page.ask("library", {"do": "ampCancel", "id": ids[2]})       # (nothing, where it is taken back or there)
            page.check("nothing is on its way any more", lambda: not page.area._sends.busy, page.long)
            _list(page)
            for identity in ids:
                if page.amps()["rows"][identity].get("num"):
                    done = len(page.dones)
                    page.ask("library", {"do": "ampOff", "id": identity})
                    page.check("taken off again", lambda: len(page.dones) > done and page.dones[-1]["ok"], page.long)
            _list(page)
            page.check("the store holds what it held", lambda: page.numbers() == before and page.store() == store, 10)
        return page.good
    finally:
        page.area.close()
        page.session.close()
        if not page.good:
            print("     last notices:", len(page.notices), page.dones[-3:])


def _send(page: Page, ids: list, free: list) -> None:
    def row(identity: str) -> dict:
        return page.amps()["rows"][identity]

    def send(identity: str, number: int) -> None:
        versions = row(identity)["versions"]
        version = next(v for v in ("original", "light16", "light14", "pedal") if (versions.get(v) or {}).get("state") == "pc")
        page.ask("library", {"do": "ampSend", "id": identity, "value": {"num": number, "variants": [version], "replace": False}})

    send(ids[0], free[0])
    send(ids[1], free[0])
    page.check("the first one's number is refused to the second", lambda: any(d["id"] == ids[1] and not d["ok"] for d in page.dones), 3)
    send(ids[1], free[1])
    send(ids[2], free[2])
    page.check("the last one waits and can be taken back", lambda: row(ids[2]).get("takeBack") == free[2], 3)
    page.ask("library", {"do": "ampCancel", "id": ids[2]})
    page.check("it waits no more", lambda: not row(ids[2]).get("takeBack") and not row(ids[2]).get("num"), 5)
    page.check("the other two are said to be there", lambda: sum(1 for d in page.dones if d["id"] in ids[:2] and d["ok"]) == 2, page.long)
    _list(page)
    page.check("the Floor has those two and not the last", lambda: set(free[:2]) <= page.numbers() and free[2] not in page.numbers(), 10)
    page.check("the page says so", lambda: [row(i).get("num") for i in ids] == [*free[:2], None], 5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("nam", type=Path, nargs=3)
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    asked = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.floorusb import usb_transport
        from hxhost.main import Files, make_areas
        files, transport = Files(asked.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        good = run(transport, files, make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), files, data, data / "library"), asked.nam)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
