"""What is done to many at once, on a real Floor: Command Center Copy All, Paste All and Clear All, Clear All Assignments, and several
favourites deleted.

    python bulk1.py HX_EDIT_FOLDER --go [--fake BACKUP_FOLDER]

The commands and assignments: edit buffer only, each taken back by one Undo, and the preset is loaded again. The favourites WRITE
STORAGE: three "ZZ Test" are added at the end of the list and deleted; the others are compared byte for byte."""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from favs1 import MARK, every, names, remove_ours           # noqa: E402
from hxhost import commands                                 # noqa: E402
from hxhost.area_assign import AssignArea                   # noqa: E402
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_command import CommandArea                 # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.choices import Choices                          # noqa: E402
from hxhost.area_favourites import FavouritesArea           # noqa: E402
from hxhost.floorjobs import FloorJobs                      # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import Place, _content                  # noqa: E402

MIDI_SWITCH, MIDI_INSTANT = 1, 18                           # (only stored values: nothing is switched by them)


class Bulk:
    def __init__(self, transport, shown):
        jobs = FloorJobs(transport)
        self.command = CommandArea()
        self.desk = Desk(transport, shown, [self.command, AssignArea(), FavouritesArea(jobs, shown.models, ClipArea(EditArea()), Choices(Path(tempfile.mkdtemp())))])
        self.desk.start()
        self.session, self.client = self.desk.session, self.desk.client

    def buffer(self):
        return Preset.decode(self.client.read_edit_buffer())

    def listed(self):
        return [(e["source"], e["type"], [v["value"] for v in e["values"]], e["switch"] and e["switch"]["ownLabel"] and e["switch"]["label"],
                 e["switch"] and e["canColour"] and e["switch"]["colour"]) for e in self.command._listed(self.buffer())]

    def timed(self, name, value=None):
        begun, at = time.monotonic(), self.session.view.undo.at
        self.desk.ask(name, value)
        return time.monotonic() - begun - 3 * 0.15, self.session.view.undo.at - at

    def undone(self, what, before):
        self.desk.ask("undo")
        ok(f"one Undo takes {what} back", _content(self.buffer()) == _content(before))

    def commands(self, home):
        free = [e["source"] for e in self.command._listed(self.buffer()) if not e["type"]]
        switches = [s for s in free if commands.source(s).group == "switch" and commands.source(s).label][:2]
        instants = [s for s in free if commands.source(s).group == "instant"][:2]
        ok("free places for four commands", len(switches) == len(instants) == 2, stop=True)
        for source in switches:
            self.desk.ask("command", {"what": "type", "source": source, "type": MIDI_SWITCH})
        for source in instants:
            self.desk.ask("command", {"what": "type", "source": source, "type": MIDI_INSTANT})
        self.desk.ask("command", {"what": "label", "source": switches[0], "text": "ZZ"})
        copied = self.listed()
        ok("a label of its own right after the type", any(row[0] == switches[0] and row[3] == "ZZ" for row in copied))
        self.desk.ask("command", {"what": "copyAll"})
        self.desk.load(Place(home.setlist, home.number + 1, ""))
        before = self.buffer()
        took, steps = self.timed("command", {"what": "pasteAll"})
        ok(f"Paste All: every position as copied ({took:.1f} s)", self.listed() == copied)
        ok("in one step", steps == 1)
        self.undone("Paste All", before)
        self.desk.ask("command", {"what": "pasteAll"})
        held = self.buffer()
        took, steps = self.timed("command", {"what": "clearAll"})
        ok(f"Clear All: no command is left ({took:.1f} s)", not any(row[1] for row in self.listed()) and steps == 1)
        print("     a cleared switch's label is", next(row[3] for row in self.listed() if row[0] == switches[0]) or "gone", flush=True)
        self.undone("Clear All", held)

    def assignments(self):
        before = self.buffer()
        count = len(before.controllers())
        ok(f"the preset has controllers ({count})", count > 0, stop=True)
        took, steps = self.timed("edit:clearAssignments")
        ok(f"Clear All Assignments: none is left ({took:.1f} s)", not self.buffer().controllers() and steps == 1)
        self.undone("Clear All Assignments", before)

    def favourites(self):
        first, own = every(self.client), names(self.client)
        ok(f"{len(own)} favourites, none of ours", not any(name.startswith(MARK) for name in own), stop=True)
        block = self.buffer().blocks()[0].grid
        try:
            for n, letter in enumerate("ABC"):
                self.client.save_favourite(block, len(own) + n, f"{MARK} {letter}", True)
            self.desk.ask("fav", {"what": "read"})
            self.desk.ask("fav", {"what": "delete", "several": [[len(own) + n, f"{MARK} {letter}"] for n, letter in enumerate("ABC")]})
            ok("three deleted at once, the others are there", names(self.client) == own)
        finally:
            remove_ours(self.client, len(own))
            ok("the other favourites are byte for byte as before", every(self.client) == first)


def run(transport, shown) -> None:
    bulk = Bulk(transport, shown)
    home = bulk.session.view.place
    before = bulk.buffer()
    try:
        bulk.commands(home)
        bulk.desk.load(home)
        bulk.assignments()
    finally:
        bulk.desk.load(home)
        ok("the preset is as before, nothing unsaved", _content(bulk.buffer()) == _content(before) and not bulk.client.current().edited)
    bulk.favourites()


def main() -> None:
    from hxhost.main import Files, _transport
    if sys.argv[2:3] != ["--go"]:
        sys.exit(__doc__)
    if sys.argv[3:4] == ["--fake"]:
        from fakefloor.command import with_command_center
        from fakefloor.folder import read_folder
        from hxhost.transport import Timing
        transport = with_command_center(read_folder(Path(sys.argv[4]))).transport(Timing(purge=0.0, between=0.0, settle=0.0))
    else:
        transport = _transport(None)
    try:
        run(transport, Files(Path(sys.argv[1]), Path(tempfile.mkdtemp(prefix="hxu-bulk-"))))
    finally:
        transport.close()


if __name__ == "__main__":
    try:
        main()
    except Failed:
        sys.exit(1)
