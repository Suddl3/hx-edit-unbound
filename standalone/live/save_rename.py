"""Save and rename on the real Floor, at one place of your choosing, and that place put back.

    python save_rename.py BACKUP_FOLDER S_PPP --go

BACKUP_FOLDER has the Floor's presets as S_PPP.bin. WRITES STORAGE at S_PPP only: a changed preset, another name, then the old
preset and name again by the same two commands. Refuses a place whose stored preset is not the backup's, or an empty one.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.session import Session, _sound                  # noqa: E402


class Failed(Exception):
    pass


def ok(what, true, stop=False):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    if stop and not true:
        raise Failed(what)


def run(transport, backup: Path, setlist: int, number: int) -> None:
    said = []
    client = FloorClient(transport)
    session = Session(client, lambda view: None, said.append)

    def until(what, true, seconds=8.0):
        end = time.monotonic() + seconds
        while not true(session.view) and time.monotonic() < end:
            time.sleep(0.01)
        ok(what, true(session.view), stop=True)

    def save(what):
        view, n = session.view, session.view.undo.saves
        session.ask(lambda: session.save((view.place.setlist, view.place.number, view.undo.loads)))
        until(what, lambda v: v.undo.saves == n + 1 and not v.changed)

    def rename(name):
        session.ask(lambda: session.rename(setlist, number, name))
        until(f"renamed to {len(name)} letters, read back", lambda v: v.rename and (v.rename.name, v.rename.state) == (name, "ok"))
    session.start()
    try:
        until("connected", lambda v: v.connected and v.preset is not None)
        start = session.view.place
        ok("nothing unsaved on the Floor", not session.view.changed, stop=True)
        old = client.read_stored_preset(setlist, number)
        ok("the stored preset is the backup's", old == backup.read_bytes(), stop=True)
        session.ask(lambda: session.load(setlist, number))
        until("loaded", lambda v: (v.place.setlist, v.place.number) == (setlist, number) and not v.changed)
        name, held = session.view.place.name, client.read_edit_buffer()
        value = session.view.preset.routing()[0].outputs[0].values[0]
        try:
            session.ask(lambda: session.set_value(9, 0, 0.25 if value != 0.25 else 0.375))      # (the output's first value)
            until("changed", lambda v: v.changed)
            save("saved, told by the Floor")
            new = client.read_stored_preset(setlist, number)
            ok("the stored preset has the change", Preset.decode(new).routing()[0].outputs[0].values[0] != value)
            buffer = client.read_edit_buffer()
            print(f"     stored {len(new)} bytes, buffer {len(buffer)}, equal: {new == buffer}")
            rename("Live Test")
        finally:
            session.ask(lambda: client.write_edit_buffer(held))
            time.sleep(1.5)
            save("the old preset saved again")
            if session.view.place.name != name:
                rename(name)
        back = client.read_stored_preset(setlist, number)
        ok("the old blocks and values are back", _sound(Preset.decode(back)) == _sound(Preset.decode(old)))
        ok("the output's old value is back", Preset.decode(back).routing()[0].outputs[0].values[0] == value)
        ok("the old name is back", client.preset_names(setlist)[number].name == name)
        print(f"     byte for byte as before: {back == old}")
        session.ask(lambda: session.load(start.setlist, start.number))
        until("back on the first preset", lambda v: v.place == start and not v.changed)
    finally:
        session.close()
        print("said:", said)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] != "--go":
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    where = [int(n) for n in sys.argv[2].split("_")]
    try:
        run(usb_transport(), Path(sys.argv[1]) / (sys.argv[2] + ".bin"), *where)
    except Failed as error:
        sys.exit(f"stopped: {error}")
