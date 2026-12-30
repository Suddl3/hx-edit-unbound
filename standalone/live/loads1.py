"""Preset changes on the real Floor: is a preset whole when the Floor says it is loaded, do quick steps end where they should, and is a
change made at the Floor (by MIDI over USB, program change and CC 69) followed? Edit buffer only.

    python loads1.py HX_EDIT_FOLDER        nothing unsaved on the Floor; ends on the preset it began with
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import midi                                                 # noqa: E402
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.view import Place                               # noqa: E402

SOME = (1, 5, 9, 14, 22, 31, 40, 57, 73, 88, 101, 120)


def until(true, seconds=6.0):
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def run(transport, shown) -> None:
    desk = Desk(transport, shown, [])
    session, client, loads = desk.session, desk.client, []
    real = client.load_preset
    client.load_preset = lambda setlist, number: loads.append(number) or real(setlist, number)

    def at(number):
        return session.view.place.number == number and session.view.preset is not None

    def held():
        blob = []
        session.ask(lambda: blob.append(client.read_edit_buffer()))
        until(lambda: blob)
        return blob[0]
    try:
        desk.start()
        start = session.view.place
        try:
            times, other = [], []
            for number in SOME:
                began = time.monotonic()
                desk.pages.handle({"type": "action", "page": "workbench", "name": "preset", "value": number})
                if not until(lambda: at(number)):
                    raise Failed(f"preset {number} was not loaded")
                times.append(time.monotonic() - began)
                read = session.view.preset.encode()
                time.sleep(1.0)
                if held() != read:
                    other.append(number)
            ok(f"{len(SOME)} presets are whole when they are read, {sum(times) / len(times):.2f} s each (slowest {max(times):.2f}); not so: {other}", not other)
            loads.clear()
            for _ in range(8):
                desk.pages.handle({"type": "action", "page": "workbench", "name": "preset", "value": "next"})
                time.sleep(0.12)
            began = time.monotonic()
            there = until(lambda: at((SOME[-1] + 8) % 128))
            ok(f"eight quick steps end eight places on, {time.monotonic() - began:.1f} s after the last, by the loads {loads}", there)
            time.sleep(1.5)
            now = client.current()
            ok("and the Floor is there too", now.preset == session.view.place.number)
            for number in (3, 4):
                count = session.view.undo.loads
                midi.send((0xC0, number))
                ok(f"changed at the Floor to {number}: followed, as one load",
                   until(lambda: at(number)) and time.sleep(1.2) is None and session.view.undo.loads == count + 1 and held() == session.view.preset.encode())
            for snapshot in (1, 0):
                midi.send((0xB0, 69, snapshot))
                ok(f"snapshot {snapshot + 1} chosen at the Floor: followed", until(lambda: session.view.preset.current_snapshot == snapshot))
        finally:
            desk.load(Place(start.setlist, start.number, ""))
            until(lambda: at(start.number))
            time.sleep(1)
            now = client.current()
            ok("back on the first preset, as stored", (now.setlist, now.preset, now.edited) == (start.setlist, start.number, False))
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)))
        except Failed as error:
            sys.exit(f"stopped: {error}")
