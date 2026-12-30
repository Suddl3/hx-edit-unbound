"""The command page's requests on the real Floor. Needs a loaded preset without unsaved changes and two free footswitches
of FS1..FS3 (no command and no other use). With the toe switch free, it also shows which switch list entry is its.

    python command_edits.py --go            EDIT BUFFER only: nothing is stored; ends by loading the preset again
    python command_edits.py --go --geq      also WRITES each Global EQ setting 190..202 (storage) one step and back

Every change is made as the page asks it and taken back with one undo.
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost import geq                                    # noqa: E402
from hxhost.area_command import CommandArea              # noqa: E402
from hxhost.area_geq import GeqArea                      # noqa: E402
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.commands import TOE                             # noqa: E402
from hxhost.pages import Pages                              # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import Session, _content                # noqa: E402


PAUSE, RELOAD = 0.15, 1.5       # seconds for the Floor's notices after a request, and after a load


def ok(what, true):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    return true


class _Colours:
    """All the command page needs of the pack."""

    def catalog(self):
        return {"ledColors": []}

    def follow(self, firmware):
        return []

    def state(self, view):
        return {}


def run(transport, geq: bool = False) -> None:
    lines, client = [], FloorClient(transport)
    pages = Pages(_Colours(), lines.append, [CommandArea(), GeqArea()])
    session = Session(client, pages.changed, pages.say)
    pages.attach(session)

    def rest():
        for _ in range(3):
            done = threading.Event()
            session.ask(done.set)
            done.wait(10)
            time.sleep(PAUSE)

    def ask(name, value=None):
        said = len(lines)
        pages.handle({"type": "action", "page": "command", "name": name, "value": value})
        rest()
        for line in lines[said:]:
            if line["type"] == "post" and line["message"]["type"] == "notice":
                print("     said:", line["message"]["text"])

    def held(source):
        preset = Preset.decode(client.read_edit_buffer())
        return preset.value((2, 0, source)), preset.value((2, 1, source))

    def step(what, value, true):
        before, at = session.view.preset, session.view.undo.at
        ask("command", value)
        ok(what, true() and session.view.undo.at == at + 1)
        return before

    def back(before):
        ask("undo")
        return ok("  undone by one", _content(Preset.decode(client.read_edit_buffer())) == _content(before))

    session.start()
    try:
        end = time.monotonic() + 15
        while not (session.view.connected and session.view.preset) and time.monotonic() < end:
            time.sleep(0.05)
        if not ok("connected, nothing unsaved", session.view.connected and not client.current().edited):
            return
        pages.handle({"type": "ready", "page": "command"})
        rest()
        place, start = session.view.place, session.view.preset
        used = Preset.decode(client.read_edit_buffer()).value((3, 8))
        free = [n for n in (6, 7, 8) if not held(n)[0] and not used[n - 6]]
        if not ok(f"two free footswitches among FS1..FS3: {free}", len(free) >= 2):
            return
        one, two = free[:2]
        try:
            first = step("a type: MIDI CC", {"what": "type", "source": one, "type": 1}, lambda: held(one)[0] == 1)
            second = step("a value: CC 80", {"what": "value", "source": one, "number": 2, "value": 80},
                          lambda: held(one)[1][2] == 80)
            third = step("a label", {"what": "label", "source": one, "text": "Live test"},
                         lambda: "Live test" in str(Preset.decode(client.read_edit_buffer()).value((3, 8, one - 6))))
            fourth = step("a colour", {"what": "colour", "source": one, "colour": 3},
                          lambda: [u[16] for u in Preset.decode(client.read_edit_buffer()).value((3, 8, one - 6))] == [3])
            ask("command", {"what": "copy", "source": one})
            fifth = step("pasted onto the next", {"what": "paste", "source": two}, lambda: held(two) == held(one))
            for before in (fifth, fourth, third, second, first):
                back(before)
            if not held(TOE)[0] and not used[TOE - 6]:
                first = step("a type on the toe switch", {"what": "type", "source": TOE, "type": 1}, lambda: held(TOE)[0] == 1)
                second = step("its label, at switch list entry 12", {"what": "label", "source": TOE, "text": "Toe test"},
                              lambda: "Toe test" in str(Preset.decode(client.read_edit_buffer()).value((3, 8, TOE - 6))))
                back(second)
                back(first)
        finally:
            session.ask(lambda: session.load(place.setlist, place.number))
            time.sleep(RELOAD)
            rest()
            ok("loaded again, as it was", session.view.place == place and not session.view.changed
               and _content(session.view.preset) == _content(start))
        if geq:
            _geq(client, ask, rest)
    finally:
        session.close()


# One step from a value, per setting: small, and towards the middle where the value stands at an end.
STEPS = {190: 5.0, 191: 0.1, 192: 0.5, 193: 25.0, 194: 0.1, 195: 0.5, 196: 100.0, 197: 0.1, 198: 0.5, 199: 5.0, 200: 100.0,
         201: 0.5, geq.APPLY: 1}


def stepped(number: int, value):
    up = value + STEPS[number]
    other = value - STEPS[number]
    return geq.fits(number, up if up <= geq.SETTINGS[number].hi else other)


def _geq(client, ask, rest) -> None:
    ask("geq", {"what": "read"})
    first = geq.held(client.global_eq().on, client.global_eq().values)
    try:
        for number in STEPS:
            new = stepped(number, first[number])
            if new is None:                             # (the Floor holds a value outside the range this editor knows)
                ok(f"setting {number} holds {first[number]!r}", False)
                continue
            ask("geq", {"what": "set", "id": number, "value": new})
            now = geq.held(client.global_eq().on, client.global_eq().values)
            moved = [n for n in first if now[n] != first[n]]
            ok(f"setting {number}: {first[number]:.4g} to {new:.4g} (changed: {moved})",
               moved == [number] and geq.same(new, now[number]))
            _back(client, number, first[number])
    finally:
        for number in STEPS:                            # (by the client: no check of the page's may hold a value back)
            _back(client, number, first[number])
        rest()
        ok("Global EQ as it was", geq.held(client.global_eq().on, client.global_eq().values) == first)


def _back(client, number: int, value) -> None:
    """WRITES STORAGE, if the setting is not as it was. One that fails does not keep the others from being put back."""
    try:
        if client.setting(number) != value:
            client.write_setting(number, value)
    except Exception as error:                          # noqa: BLE001
        ok(f"setting {number} put back to {value!r} ({error})", False)


if __name__ == "__main__":
    if not set(sys.argv[1:]) <= {"--go", "--geq"} or "--go" not in sys.argv:
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    run(usb_transport(), "--geq" in sys.argv)
