"""One amp on one number of the real Floor: its A2 Lite and its Full, each played by its block, moved, and off again.

    python oneamp1.py --nam FILE --blank SETLIST NUMBER [--tone FILE] [--hx-edit FOLDER] [--off NUMBER]

Close HX Edit first. FILE: an A2 capture of a driven pedal or amp with a Full in it, whose Full is at file n of no number. STORAGE is written: two free numbers
that no stored preset plays; both are free again at the end. The preset at SETLIST NUMBER (from 0) must be a blank one, nothing unsaved
on the Floor; blocks are put in the edit buffer only. --tone: a Python file whose run(channels, level) plays 1 kHz into the Floor over
USB and gives back what came out; without it nothing is listened to. No names are printed. About three minutes: all presets are read.
Stopped halfway, it leaves the capture on its number: --off NUMBER takes it off again.
"""
import argparse
import importlib.util
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import library as rig                                       # (first: it finds hxhost)

FULL, LITE = "HD2_AmpNAMA2Full", "HD2_AmpNAMLite"
USB_5_6 = 15                                                # (HX Edit's own list of inputs)
REST = 6.0                                                  # (no stored place is read or written so soon after a load)


class Run(rig.Run):
    def __init__(self, *given):
        self.done = []                                      # (what each send, move and removal came to)
        super().__init__(*given)

    def _line(self, line):
        message = line.get("message") or {}
        if message.get("type") == "session" and message.get("kind") == "ampDone":
            self.done.append(message["data"])
        super()._line(line)

    def amp(self, words, do, identity, value=None):
        count = len(self.done)
        self.ask("library", {"do": do, "id": identity, **({"value": value} if value else {})})
        came = self.check(words, lambda: len(self.done) > count, self.long)
        if came and not self.done[count]["ok"]:
            self.good = came = False
            print("FAIL     ", self.done[count]["words"])
        return came


def held(area):
    """(the files n: {number: (kind, id)}, the version region: {number: mask without file n})"""
    live = area._store.live
    return ({e.idx: (e.kind, bytes(e.cid)) for e in live.listing()[0] or ()},
            {n: mask & ~1 for n, (mask, _amp) in (live.summary or {}).items() if mask & ~1})


def blank(pages, given):
    pages.session.ask(lambda: pages.session.load(*given.blank))
    time.sleep(1)
    return pages.check("the blank preset is loaded", lambda: (pages.session.view.place.setlist, pages.session.view.place.number)
                       == tuple(given.blank) and not pages.session.view.changed and not pages.session.view.preset.blocks(), 20)


def heard(sound):
    """1 kHz as it comes out, dB, quiet and 20 dB louder: an empty chain gives 20 dB more, a driven pedal or amp less."""
    return tuple(max(sound.run((4, 5), level)[3]) for level in (0.025, 0.25))


def play(pages, sound, given, symbol, number):
    """What comes through a block of the number alone in the blank preset, and that one Undo takes it away."""
    if not blank(pages, given):
        return None
    pages.ask("endpoint", {"dsp": 0, "id": "inputA", "value": USB_5_6})
    if symbol:
        pages.ask("add", {"dsp": 0, "lane": 0, "place": 3, "slot": number, **({"symbol": FULL} if symbol == FULL else {"engine": symbol})})
        numbers = lambda: [b.values[0] for b in pages.session.view.preset.blocks() if b.grid == 4]
        pages.check(f"a block that plays number {number}", lambda: numbers() == [number], 10)
    time.sleep(3)
    levels = heard(sound) if sound else None
    if symbol:
        pages.ask("undo", None)
        pages.check("one Undo takes it away", lambda: not pages.session.view.preset.blocks(), 5)
    return levels


def checks(pages, area, shelf, given):
    from hxhost.editor import module
    number_of = module("floor_amps").number_of
    session, sound = pages.session, None
    if given.tone:
        spec = importlib.util.spec_from_file_location("tone_file", given.tone)
        sound = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sound)
    if not (pages.check("connected, the store's list read", pages.store_read) and pages.check("every IR slot read", pages.ready, pages.long)):
        return
    if session.view.changed:
        pages.good = False
        print("FAIL the loaded preset has unsaved changes: nothing was done")
        return
    before, start = held(area), session.view.place
    pages.ask("chosen", {"kind": "nam", "paths": [str(given.nam)]})
    if not pages.check("the .nam is in the library", shelf.entries):
        return
    [identity] = shelf.entries()
    rig._list(pages)                                        # (marks it, if the Floor has it)
    if given.off:                                           # (what a run that was stopped left)
        if pages.check(f"it is on number {given.off}", lambda: number_of(shelf.entries()[identity]) == given.off, 1):
            pages.amp("taken off", "ampOff", identity)
        rig._list(pages)
        files, region = held(area)
        pages.check("the number is free", lambda: given.off not in files and given.off not in region, 1)
        print("     ", len(files), "files,", len(region), "numbers with versions")
        return
    if number_of(shelf.entries()[identity]) is not None:
        pages.good = False
        print("FAIL this amp is on the Floor already: give another")
        return
    area._players.read(session.client, threading.Event())
    taken = set(before[0]) | set(area._store.live.summary or {})
    free = [n for n in range(20, 121) if n not in taken and rig._unplayed(area, n)][:2]
    if not pages.check(f"two free numbers that no preset plays: {free}", lambda: len(free) == 2, 0.01):
        return
    first, second = free
    try:
        if not pages.amp("the A2 Lite and the Full sent", "ampSend", identity,
                         {"num": first, "variants": ["original", "full"], "replace": False}):
            return
        rig._list(pages)
        files, region = held(area)
        pages.check("the Full is file n, the Lite a version of the same number", lambda: files.get(first, (0,))[0] == 1 and
                    region.get(first) == 2, 0.01)
        time.sleep(REST)
        dry, full, lite = (play(pages, sound, given, symbol, first) for symbol in (None, FULL, LITE))
        if sound:
            print("      1 kHz out, dB, quiet and loud: empty chain", dry, "Full", full, "Lite", lite)
            pages.check("the tone comes through the empty chain", lambda: dry[0] > -80 and abs(dry[1] - dry[0] - 20) < 1, 0.01)
            for name, levels in (("Full", full), ("Lite", lite)):
                pages.check(f"the {name} plays the pedal", lambda: levels[0] > -80 and levels[1] - levels[0] < 15, 0.01)
        session.ask(lambda: session.load(start.setlist, start.number))
        pages.check("back on the first preset", lambda: session.view.place.number == start.number and not session.view.changed, 20)
        time.sleep(REST)
        if pages.amp("moved to the second number", "ampMove", identity, {"num": second, "replace": False}):
            rig._list(pages)
            files, region = held(area)
            pages.check("both are there, and nothing at the first", lambda: files.get(second, (0,))[0] == 1 and region.get(second) == 2
                        and first not in files and first not in region, 0.01)
    finally:
        if any(set(now) - set(was) for now, was in zip(held(area), before)):
            time.sleep(REST)
            pages.amp("taken off", "ampOff", identity)
        rig._list(pages)
        pages.check("the store is as it was", lambda: held(area) == before, 20)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--nam", type=Path, required=True)
    parser.add_argument("--blank", type=int, nargs=2, required=True)
    parser.add_argument("--tone", type=Path)
    parser.add_argument("--off", type=int, help="only take FILE off this number: after a run that was stopped")
    parser.add_argument("--hx-edit", type=Path, default=rig.HX_EDIT)
    given = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        data = Path(folder)
        os.environ["LOCALAPPDATA"] = str(data / "editor")           # (before any of the editor's modules is loaded)
        from hxhost.area_library import LibraryArea
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.floorusb import usb_transport
        from hxhost.main import Files, make_areas
        files, transport = Files(given.hx_edit, data), usb_transport()
        jobs = FloorJobs(transport)
        facts = FloorFacts(transport, jobs.tools, jobs.lock)
        areas = make_areas(jobs, facts, files, data)
        area = next(each for each in areas if isinstance(each, LibraryArea))
        pages = Run(transport, files, areas, 60, facts.learn)
        pages.area = area
        try:
            checks(pages, area, area.library, given)
        finally:
            for each in areas:
                if hasattr(each, "close"):
                    each.close()
            pages.session.close()
    print("all ok" if pages.good else "NOT all ok")
    return 0 if pages.good else 1


if __name__ == "__main__":
    sys.exit(main())
