"""HX Edit's files on the real Floor: exports and a whole backup (read only), then the loaded preset imported to setlist 8, place 124.

    python files1.py [--import] [--may-stay] [--hx-edit FOLDER] [--out FOLDER]

Close HX Edit first. Without --import nothing on the Floor is written. With it, STORAGE is written: that one place, through the
area's own question, and then what was there before is written back and read. A place that was empty cannot be made empty again:
then the script stops before it writes, unless --may-stay says the preset may stay there. The loaded preset must have no unsaved
changes: another one is loaded for the import, and it is loaded again at the end. The files hold names: they go to a temporary
folder, or to --out to look at them in HX Edit. No names are printed. It never restores a backup.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
HX_EDIT = Path(os.environ.get("HX_EDIT_DIR") or r"C:\Program Files (x86)\Line6\HX Edit")
SPOT = (7, 124)


class Run:
    """The pages' and the app's side: asks, answers the area's questions, keeps what is told."""

    def __init__(self, transport: Any, shown: Any, area: Any, learn: Callable[[], Any], wait: float):
        from hxhost.client import FloorClient
        from hxhost.pages import Pages
        from hxhost.session import Session
        self.good, self._wait = True, wait
        self.notices: list = []
        self.questions: list = []
        self.answer: Callable[[dict], int] = lambda question: question["cancel"]
        self.area = area
        self.pages = Pages(shown, self._line, [area])
        self.session = Session(FloorClient(transport), self.pages.changed, self.pages.say, ask_firmware=learn)
        self.pages.attach(self.session)
        self.session.start()
        self.pages.handle({"type": "ready", "page": "workbench"})

    def _line(self, line: dict) -> None:
        message = line.get("message") or {}
        if line.get("type") == "ask":
            self.questions.append(line)
        elif message.get("type") == "notice":
            self.notices.append(message.get("text"))

    def _choose(self, value: dict) -> None:
        self.pages.handle({"type": "action", "page": "workbench", "name": "chosen", "value": value})

    def check(self, name: str, true: Callable[[], Any], wait: float = 0) -> bool:
        start = time.monotonic()
        while not (found := bool(true())) and time.monotonic() - start < (wait or self._wait):
            time.sleep(0.02)
        self.good &= found
        print(f"{'ok   ' if found else 'FAIL '}{name} ({time.monotonic() - start:.1f} s)", flush=True)
        return found

    def job(self, name: str, kind: str, path: Path, wait: float = 300) -> bool:
        """One file job, to its end; its questions are answered by self.answer."""
        told, asked = len(self.notices), len(self.questions)

        def ended() -> bool:
            nonlocal asked
            if len(self.questions) > asked:
                question = self.questions[asked]
                asked += 1
                self._choose({"kind": "answer", "id": question["id"], "button": self.answer(question)})
            return len(self.notices) > told and not self.area._running.locked()
        self._choose({"kind": kind, "id": None, "paths": [str(path)]})
        return self.check(name, ended, wait)

    def close(self) -> None:
        self.area.close()
        self.session.close()


def run(transport: Any, shown: Any, area: Any, learn: Callable[[], Any], out: Path, write: bool = False, may_stay: bool = False, wait: float = 60) -> bool:
    """True when everything held and the Floor has what it had."""
    run = Run(transport, shown, area, learn, wait)
    try:
        if not run.check("connected", lambda: run.session.view.connected and run.session.view.preset and run.session.view.names):
            return False
        _exports(run, out)
        if write and run.good:
            _import(run, out, may_stay)
        return run.good
    finally:
        run.close()


def _exports(run: Run, out: Path) -> None:
    from hxhost import hxbackup, hxfiles
    client, catalog, place = run.session.client, run.area._catalog, run.session.view.place
    preset, setlist, bundle, backup = (out / name for name in ("preset.hlx", "setlist.hls", "bundle.hlb", "floor.hxb"))
    if run.job("the loaded preset exported", "exportPreset", preset) and run.check("  its file is there", preset.is_file, 0.1):
        want = hxfiles.FilePreset.of(place.name, client.read_edit_buffer(), catalog)
        run.check("  and holds what the edit buffer does", lambda: hxfiles.read_preset(preset.read_bytes()) == want, 0.1)
    run.job("the loaded setlist exported", "exportSetlist", setlist)
    run.job("all setlists exported", "exportBundle", bundle)
    run.job("a whole backup made", "backup", backup, 900)
    if not run.check("  the files are there", lambda: setlist.is_file() and bundle.is_file() and backup.is_file(), 0.1):
        return
    lists, held = hxfiles.read_bundle(bundle.read_bytes()), hxbackup.read(backup.read_bytes())
    run.check("  setlist, bundle and backup agree", lambda: lists == list(held.setlists) and lists[place.setlist]
              == hxfiles.read_setlist(setlist.read_bytes()), 0.1)
    print(f"     {sum(p is not None for s in lists for p in s.presets)} presets, {len(held.irs)} IRs, "
          f"{sum(map(len, held.settings.values()))} settings, {len(held.favourites)} favourites")
    run.check("  every IR of the Floor's list is in it", lambda: set(held.irs) == {entry.index for entry in client.irs()}, 0.1)
    run.check("  nothing could not be read", lambda: not any("could not be read" in text for text in run.notices), 0.1)
    refused = []
    for saved in (p for s in lists for p in s.presets if p):
        try:
            _, notes = saved.preset(catalog)
            refused += notes
        except ValueError as error:
            refused.append(str(error))
    run.check("  every preset of it can be made a preset again", lambda: not refused, 0.1)


def _import(run: Run, out: Path, may_stay: bool) -> None:
    view, store = run.session.view, run.area._store
    home = (view.place.setlist, view.place.number)
    before = store.read_all([SPOT])[SPOT]
    if home == SPOT or run.session.client.current().edited:
        run.check("the loaded preset has no unsaved changes and is not the one at the test's place", lambda: False, 0.01)
        return
    if before is None and not may_stay:
        run.check("the test's place holds a preset (it is empty: --may-stay lets the import stay there)", lambda: False, 0.01)
        return
    # (what was exported: the edit buffer. A stored preset can also hold a table of IR names, which the Floor drops as it loads)
    new = replace(store.read_all([home])[home], blob=run.session.client.read_edit_buffer())
    try:
        if not _load(run, SPOT):
            return
        # (only this one place may be named in the question)
        run.answer = lambda question: 0 if question["buttons"][0] in (f"Replace {SPOT[1]:03d}", f"Import to {SPOT[1]:03d}") else question["cancel"]
        run.job("the import asked, and was answered", "importPresets", out / "preset.hlx")
        there = store.read_all([SPOT])[SPOT]
        run.check("the place holds the imported preset", lambda: there and there.blob and store._content(there) == store._content(new), 0.1)
        if there:
            print(f"     name kept: {there.name == new.name}; bytes as in the edit buffer: {there.blob == new.blob}")
        run.check("it is loaded from there", lambda: not run.session.view.changed and (run.session.view.place.setlist, run.session.view.place.number) == SPOT)
    finally:
        _back(run, before, home)


def _load(run: Run, spot: tuple) -> bool:
    loads = run.session.view.undo.loads
    run.session.ask(lambda: run.session.load(*spot))
    return run.check("a preset loaded", lambda: run.session.view.undo.loads > loads and run.session.view.place
                     and (run.session.view.place.setlist, run.session.view.place.number) == spot)


def _back(run: Run, before: Any, home: tuple) -> None:
    from hxhost.errors import FloorError
    store = run.area._store
    try:
        if before is None:
            print("     the place was empty: the imported preset stays there")
        else:
            store.write(SPOT, before, store.read_all([SPOT])[SPOT])
            now = store.read_all([SPOT])[SPOT]
            run.check("what was there is there again", lambda: store.same(now, before), 0.1)
            print(f"     byte for byte: {now is not None and now.blob == before.blob}")
    except FloorError as error:
        run.check(f"what was there is there again: {error}", lambda: False, 0.01)
    _load(run, home)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--import", dest="write", action="store_true")
    parser.add_argument("--may-stay", action="store_true")
    asked = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hxu-files-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.area_files import FilesArea
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.kept import Kept
        from hxhost.main import Files, _Models
        from hxhost.floorusb import usb_transport
        out = asked.out or data / "out"
        out.mkdir(parents=True, exist_ok=True)
        files, transport = Files(asked.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        facts = FloorFacts(transport, jobs.tools, jobs.lock)
        area = FilesArea(jobs, _Models(files), facts, data, Kept(data / "replaced presets"))
        good = run(transport, files, area, facts.learn, out, asked.write, asked.may_stay)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
