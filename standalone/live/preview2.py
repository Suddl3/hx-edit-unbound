"""A capture of the library heard on a NAM block of the real Floor, and all of it given back: by End, by the page closed, by another
preset loaded, and by the next start after a crash.

    python preview2.py HX_EDIT_FOLDER LIBRARY SETLIST NUMBER --go|--fake=BACKUP_FOLDER

On the blank preset SETLIST NUMBER (not the loaded one), in its edit buffer. LIBRARY: the folder of HX Edit Unbound's captures, only read.
WRITES STORAGE: IR slot 128, four times; what it holds is copied to this PC first and put back. Nothing else is stored.
The copy is in "HX Unbound preview2" of the user's Local AppData folder, which goes when all is given back. After a run that was cut off
the same command only gives back what that one left, and says what to do next.
On a Floor whose NAM A2 Lite blocks play from its capture store there is no preview: then only that is checked, and nothing is written.
"""
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)

LITE, SLOT = "HD2_AmpNAMLite", 127                          # (the slot as the Floor counts)
LOADED = 7.0                                                # s after a load: no stored preset or IR is read before
WAIT = 60.0


class Run:
    """make(): (the areas, FloorFacts.learn) on a transport, with the same data folder each time, as the program's next start has."""

    def __init__(self, connect, files, make, data, loaded=LOADED):
        self.connect, self.files, self.make, self.note, self.loaded, self.bad = connect, files, make, data / "preview.json", loaded, 0
        self.begin()

    def begin(self):
        transport = self.connect()
        self.jobs, self.areas, learn = self.make(transport)
        self.desk = Desk(transport, self.files, self.areas, ask_firmware=learn)
        self.session, self.client = self.desk.session, self.desk.client

    def check(self, what, true, stop=False):
        self.bad += not ok(what, true, stop)

    def until(self, what, true, seconds=WAIT):
        end = time.monotonic() + seconds
        while not (found := true()) and time.monotonic() < end:
            time.sleep(0.05)
        self.check(what if found else f"{what}: {self.status().get('text')}", found, stop=True)

    def status(self):
        return next((m["data"] for m in reversed(self.desk.posts("session")) if m["kind"] == "status"), {})

    def load(self, setlist, number):
        self.session.ask(lambda: self.session.load(setlist, number))
        time.sleep(self.loaded)
        self.desk.rest()

    def slots(self):
        """{slot: (name, hash)}, asked of the Floor."""
        from hxhost.irs import IrLibrary
        from hxhost.irslots import hash_of
        with self.jobs.asked(), self.jobs.irs(WAIT):
            return {slot: (entry.name, hash_of(entry)) for slot, entry in IrLibrary(self.client).entries().items()}

    def numbers(self):
        """What the NAM blocks of the Floor's edit buffer play."""
        from hxhost.players import nam_at
        from hxhost.preset import Preset
        preset = Preset.decode(self.client.read_edit_buffer())
        return [found[1] for block in preset.blocks() if (found := nam_at(preset, block.grid))[0]]

    def block(self, place):
        """The test preset with one NAM block, selected; what the block plays."""
        from hxhost.area_edit import EditArea
        self.load(*place)
        self.check("the test preset is blank", not self.session.view.preset.blocks(), stop=True)
        # (as a capture dragged there, but whatever number 1 holds: the page adds only captures that are on the Floor)
        edit = next(area for area in self.areas if isinstance(area, EditArea))
        self.session.ask(lambda: edit.change(*edit._new(1, LITE, slot=1, added=True), edit._slot(1, 1)))
        time.sleep(min(self.loaded, 1.5))
        self.desk.rest()
        found = next(iter(self.session.view.preset.blocks()), None)
        self.check("a NAM A2 Lite block is there", found, stop=True)
        name = self.session.view.ids.name_at(found.grid)
        self.desk.ask("select", {"dsp": 0, "id": name})
        time.sleep(self.loaded)                             # (the Floor may still be busy with the block)
        return self.numbers()

    def hear(self, capture):
        self.until("the page offers Preview", lambda: self.status().get("can_audition"))
        self.desk.ask("levels", {"do": "pick", "arg": capture})
        self.until("it is heard, or slot 128 is asked about", lambda: self.status().get("trial") or self.status().get("replace"))
        if self.status()["replace"]:
            print("     " + self.status()["text"])
            self.desk.ask("levels", {"do": "replace", "arg": SLOT + 1})
            self.until("it is heard", lambda: self.status().get("trial"))
        self.check(f"the block plays slot 128: {self.numbers()}", self.numbers() == [SLOT + 1])
        self.check("the capture is in slot 128, and the note is there", self.slots().get(SLOT) not in (None, self.before.get(SLOT)) and self.note.exists())

    def back(self, how, numbers):
        self.until(f"{how}: the preview is over", lambda: not self.note.exists())
        self.desk.rest()
        self.check(f"{how}: the blocks play what they did: {numbers}", self.numbers() == numbers)
        self.check(f"{how}: the IR slots are as before", self.slots() == self.before)

    def refused(self, capture, was):
        """There is no preview on this Floor."""
        why = (self.status().get("why") or {}).get("audition") or ""
        self.check(f"this Floor has no preview, and it is said: {why}", "no preview" in why)
        self.desk.ask("levels", {"do": "pick", "arg": capture})
        self.check("asked for all the same, nothing is changed", self.numbers() == was and self.slots() == self.before and not self.note.exists())

    def connected(self):
        """As the program's next start: what was cut off is given back by itself."""
        self.session.start()
        self.until("connected", lambda: self.session.view.connected)
        self.desk.pages.handle({"type": "ready", "page": "workbench"})

    def close(self):
        for area in self.areas:
            area.close()
        self.session.close()

    def left(self):
        """What a run before this one left on the Floor is given back."""
        try:
            self.connected()
            self.until("what was left is given back", lambda: not self.note.exists())
            print("     load another preset at the Floor (the test one is edited), then run it once more for the test")
        finally:
            self.close()
        return self.bad

    def all(self, place):
        from hxhost.area_library import LibraryArea
        first, desk = None, self.desk
        try:
            desk.start()
            time.sleep(min(self.loaded, 5))
            shelf = next(area for area in self.areas if isinstance(area, LibraryArea))
            first, self.before = self.session.view.place, self.slots()
            self.check("the test place is not loaded", (first.setlist, first.number) != place, stop=True)
            capture = next(iter(shelf.library.entries()), None)
            self.check("the library has a capture", capture, stop=True)
            was = self.block(place)
            stored = self.client.read_stored_preset(*place)
            desk.ask("levels", {"do": "open", "page": "library"})
            self.until("what the Floor's NAM blocks play is known", lambda: self.status().get("can_install"))
            if not self.status()["can_audition"]:
                self.refused(capture, was)
                return self.bad
            self.hear(capture)
            self.check("Save is refused while it plays", self.session.no_save())
            desk.ask("levels", {"do": "end"})
            self.back("End", was)
            self.hear(capture)
            desk.ask("levels", {"do": "close"})
            self.back("the page closed", was)
            desk.ask("levels", {"do": "open", "page": "library"})
            self.hear(capture)
            home = self.session.view.place
            self.load(first.setlist, first.number)
            self.back("another preset", self.numbers())
            self.check("the first preset is there, and plays no slot 128", self.session.view.place != home and SLOT + 1 not in self.numbers())
            was = self.block(place)
            self.hear(capture)
            self.session.close()                            # (as a crash: no area puts anything back)
            time.sleep(min(self.loaded, 3))
            self.check("the note outlives a crash", self.note.exists())
            self.begin()
            self.connected()
            self.back("the next start", was)
            self.check("the test preset is stored as before", self.client.read_stored_preset(*place) == stored)
        finally:
            try:
                if first is not None and self.session.view.connected:
                    self.load(first.setlist, first.number)
                    self.until("no preview is left", lambda: not self.note.exists())
                    self.check("the first preset is loaded, not edited", self.session.view.place == first and not self.client.current().edited)
                    self.check("the IR slots are as before", self.slots() == self.before)
            finally:
                self.close()
        return self.bad


def made_up(folder):
    """A made-up Floor whose NAM A2 Lite blocks play IR slots, with an IR of the player's in slot 128."""
    from fakefloor.folder import read_folder
    from hxhost import irfile
    from hxhost.protocol import Service
    from hxhost.toollink import IDENTIFY
    fake, held = read_folder(folder), bytes(8192)
    fake.irs[SLOT], fake.ir_samples[SLOT] = ("Mine", irfile.digest(held)), held
    fake.serve(Service.EDITOR, IDENTIFY, lambda _: {"fmt": 1, "ver": 1, "feat": [], "blocks": [[380, 3600]]})
    return fake


def main(hx_edit, library, place, data, fake=None, loaded=LOADED):
    data.mkdir(parents=True, exist_ok=True)
    os.environ["LOCALAPPDATA"] = str(data / "editor")       # (before any of the editor's modules is loaded)
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    from hxhost.main import Files, _transport, make_areas
    from hxhost.transport import Timing
    files, note, bad = Files(hx_edit, data), data / "preview.json", 1

    def make(link):
        jobs = FloorJobs(link)
        facts = FloorFacts(link, jobs.tools, jobs.lock)
        return jobs, make_areas(jobs, facts, files, data, library=library), facts.learn
    try:
        run = Run((lambda: fake.transport(Timing(purge=0.0, between=0.0, settle=0.0))) if fake else lambda: _transport(None), files, make, data, loaded)
        bad = run.left() if note.exists() else run.all(place)
    except Failed as error:
        print(f"stopped: {error}")
    finally:
        if note.exists():
            print(f"NOT ALL GIVEN BACK: run the same command again. What IR slot 128 held is in {data / 'kept-irs'}")
        elif not bad:
            shutil.rmtree(data, ignore_errors=True)
        else:
            print(f"what this run kept is in {data}")
    print(f"{bad} FAILED" if bad else "all ok")
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 6 or not (sys.argv[5] == "--go" or sys.argv[5].startswith("--fake=")):
        sys.exit(__doc__)
    real = sys.argv[5] == "--go"
    folder = Path(os.environ["LOCALAPPDATA"]) / ("HX Unbound preview2" if real else "HX Unbound preview2 made up")
    sys.exit(1 if main(Path(sys.argv[1]), Path(sys.argv[2]), (int(sys.argv[3]), int(sys.argv[4])), folder,
                       None if real else made_up(Path(sys.argv[5][7:])), LOADED if real else 0.5) else 0)
