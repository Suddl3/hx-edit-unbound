"""The looks on the real Floor. Reads what its card has and says whether all of it is known here; with --write also a look of the
loaded preset that is not saved, live on the screen and taken back. About a minute.

    python looks1.py [--write] [--save SETLIST PRESET] [--tools hx-unbound-floor] [--live-json FILE] [--hx-edit FOLDER] [--library FOLDER]

Close HX Edit first; begin on a preset without unsaved changes. HX Edit Unbound's looks and library are copied to a folder that is
gone afterwards. --write: the live look also saves to the card whatever of the look here differs from it (which picture each
capture shows, for one); the presets' looks on the card must be the same at the end. --save: WRITES that blank preset, twice, with a
background of its own and without; the rest of the card must stay as it is. Nothing is written when the card has looks
that are not known here. No names are printed.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from library import HX_EDIT, Run                         # noqa: E402


def run(transport: Any, shown: Any, area: Any, looks_area: Any, write: bool, save: Any = None, wait: float = 60) -> bool:
    from hxhost.editor import module
    looks = area._looks
    pages = Run(transport, shown, [looks_area, area], wait)
    try:
        if not pages.check("connected, the store's list read", pages.store_read):
            return False
        before = looks.scenes()
        if not pages.check("the looks on the Floor were read", lambda: before.get("event") == "scenes", 0.01):
            print("     ", before.get("message"))
            return False
        print(f"     {len(before['card'] or {})} presets with a background, {len((before['blocks']['card'] or {}))} with looks of blocks")
        why = looks._alone(looks._strangers)
        if not pages.check("all of them are known here", lambda: why is None, 0.01):
            print("     ", why)
            return False
        pages.check("and no other program changed the look since", lambda: not looks.guard.others_wrote(), 0.01)
        if write and pages.good:
            _draft(pages, looks, before, module("floor_send"))
        if save and pages.good:
            _save(pages, looks, before, module("floor_send"), *save)
        return pages.good
    finally:
        area.close()
        pages.session.close()
        print("     notices:", *pages.notices)


def _save(pages: Any, looks: Any, before: dict, send: Any, setlist: int, number: int) -> None:
    session, home, view = pages.session, pages.session.view.place, looks.live.view
    key, rest = str(setlist * 128 + number), dict(before["card"] or {})
    if int(key) >= 1016 or key in rest:
        raise SystemExit("take another preset: that one has a background, or its number is past the Floor's look tables (0 to 1015)")
    scene = send._read(looks.record)["scenes"][0]

    def store() -> None:
        now = session.view
        session.ask(lambda: session.save((now.place.setlist, now.place.number, now.undo.loads)))

    def choose(what: Any) -> None:
        pages.ask("look", {"scope": "preset", "preset": {"setlist": setlist, "number": number}, "scene": what})
    session.ask(lambda: session.load(setlist, number))
    if not pages.check("the blank preset is loaded", lambda: (session.view.place.setlist, session.view.place.number) == (setlist, number)):
        return
    try:
        choose(scene)
        pages.check("the draft is on the Floor", lambda: view()["draft"] and view()["phase"] == "ready")
        store()
        pages.check("saved with the preset", lambda: not view()["draft"] and not view()["saving"] and view()["phase"] == "ready")
        now = looks.scenes()
        pages.check("the card has this one more, and the rest as it was", lambda: now["card"] == {**rest, key: scene}, 0.01)
    finally:
        choose(None)
        store()
        pages.check("taken off again", lambda: not view()["draft"] and not view()["saving"] and view()["phase"] == "ready")
        after = looks.scenes()
        pages.check("the card is as it was", lambda: (after["card"] or {}) == rest and after["blocks"]["card"] == before["blocks"]["card"], 0.01)
        session.ask(lambda: session.load(home.setlist, home.number))
        pages.check("back on the first preset", lambda: session.view.place.number == home.number)


def _draft(pages: Any, looks: Any, before: dict, send: Any) -> None:
    place = pages.session.view.place
    here = (before["card"] or {}).get(str(place.setlist * 128 + place.number))
    scene = next(s for s in send._read(looks.record)["scenes"] if s != here)
    view = looks.live.view
    pages.ask("look", {"scope": "preset", "preset": {"setlist": place.setlist, "number": place.number}, "scene": scene})
    try:
        if not pages.check("a look that is not saved is on the Floor", lambda: view()["draft"] and view()["phase"] == "ready"):
            print("     ", view())
        pages.check("what waited for the card is saved", lambda: not view()["saving"])
        now = looks.scenes()
        pages.check("the card's looks are as they were", lambda: now.get("card") == before["card"], 0.01)
        pages.check("the screen has it", lambda: scene in (now.get("ram") or {}).values() and bool(now.get("differ")), 0.01)
    finally:
        pages.ask("undo", {})
        pages.check("taken back", lambda: not send.draft_on_floor(looks.library.folder) and view()["phase"] == "ready")
        after = {}
        pages.check("card and screen are as they were",
                    lambda: after.update(looks.scenes()) or after.get("card") == before["card"] and after.get("ram") == before["ram"], 3)
        pages.check("the blocks' looks too", lambda: (after.get("blocks") or {}).get("card") == before["blocks"]["card"], 0.01)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--save", type=int, nargs=2, metavar=("SETLIST", "PRESET"))
    parser.add_argument("--tools", type=Path, default=os.environ.get("HX_UNBOUND_FLOOR"))
    parser.add_argument("--live-json", type=Path)
    parser.add_argument("--hx-edit", type=Path, default=HX_EDIT)
    parser.add_argument("--library", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "HX Edit NAM" / "NAM Library")
    asked = parser.parse_args()
    for name, value in (("HX_UNBOUND_FLOOR", asked.tools), ("HX_LIVE_JSON", asked.live_json)):
        if value:
            os.environ[name] = str(value.resolve())
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.main import Files, make_areas
        from hxhost.floorusb import usb_transport
        files, transport = Files(asked.hx_edit, data), usb_transport()
        files.choices.save({"linkBridge": True})
        jobs = FloorJobs(transport)
        areas = make_areas(jobs, FloorFacts(transport, jobs.tools, jobs.lock), files, data, asked.library)
        kind = {type(area).__name__: area for area in areas}
        good = run(transport, files, kind["LibraryArea"], kind["LooksArea"], asked.write, asked.save)
    print("all ok" if good else "NOT all ok")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
