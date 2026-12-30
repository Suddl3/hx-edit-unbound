"""Presets and IRs exported from and imported to the places that are picked, and a setlist with its file's name, on the real Floor through
every part of the program, asked as the pages ask it.

    python files2.py HX_EDIT_FOLDER OUT_FOLDER SETLIST NUMBER --go|--fake=BACKUP_FOLDER        (--fake: the made-up Floor)

WRITES STORAGE: the place SETLIST NUMBER, that setlist's name, and two free IR slots; all of it is put back and compared. The place must
hold a blank "New Preset", nothing may be unsaved. What was there is kept in OUT_FOLDER. The program's own files go to a folder that is
thrown away. Replacing an IR waits until the program has read every stored preset (about 90 s): it is done last.
"""
import math
import os
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)

SHOWN, TEST = 2.0, "ZZ TEST"


def sound(path: Path, pitch: float) -> Path:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(48000)
        out.writeframes(b"".join(struct.pack("<h", int(20000 * math.exp(-n / 200) * math.cos(pitch * n))) for n in range(1024)))
    return path


def run(transport, files, areas, out, place, learn):
    from hxhost import hxfiles
    from hxhost.area_places import _blank, _same
    from hxhost.irs import IrLibrary
    from hxhost.irslots import hash_of
    from hxhost.preset import Preset
    from hxhost.session import _content
    desk = Desk(transport, files, areas, ask_firmware=learn)
    session, client, bad = desk.session, desk.client, 0
    setlist, number = place

    def check(what, true):
        nonlocal bad
        bad += not ok(what, bool(true))
        return true

    def chosen(kind, *, button=None, wait=60, **value):
        """What a dialog of the window sends; button: the one pressed when the program asks. The words of the question, or ""."""
        lines, told, asked = len(desk.lines), len(desk.posts("notice")), ""
        desk.pages.handle({"type": "action", "page": "workbench", "name": "chosen", "value": {"kind": kind, "id": None, **value}})
        end = time.monotonic() + wait
        while time.monotonic() < end:
            question = next((line for line in list(desk.lines)[lines:] if line["type"] == "ask"), None)
            if question and not asked:
                asked = f"{question.get('text')} | {question.get('detail')}"
                press = question["cancel"] if button is None else button
                print(f"     asked: {question['buttons']}, pressed {press}")
                desk.pages.handle({"type": "action", "page": "workbench", "name": "chosen",
                                   "value": {"kind": "answer", "id": question["id"], "button": press}})
            words = [m["text"] for m in desk.posts("notice")[told:] if not m["text"].startswith("Reading")]
            if words and (asked or button is None):
                break
            time.sleep(0.1)
        time.sleep(SHOWN)
        desk.rest()
        print("     said:", [m["text"][:150] for m in desk.posts("notice")[told:]])
        return asked

    listed = lambda: {n: (e.name, hash_of(e)) for n, e in IrLibrary(client).entries().items()}
    names = lambda: [e.name for e in client.preset_names(setlist)]
    first, old, slots = None, None, ()
    try:
        desk.start()
        time.sleep(5)
        first, called = session.view.place, [e.name for e in client.setlists()]
        old, was, before = client.read_stored_preset(*place), names(), listed()
        ok("the place is blank and not loaded", old and _blank(was[number], old) and (first.setlist, first.number) != place, stop=True)
        (out / f"{setlist}_{number:03d}.bin").write_bytes(old)
        session.ask(lambda: session.load(setlist, number - 1))
        time.sleep(7)
        desk.rest()
        # presets picked in the list, out to a folder
        folder = out / f"picked-{time.strftime('%H%M%S')}"
        folder.mkdir()
        chosen("exportSeveral", paths=[str(folder)], places=[{"setlist": 0, "number": 0}, {"setlist": setlist, "number": number}])
        made = sorted(folder.glob("*.hlx"))
        check(f"two picked presets are two files: {len(made)}", len(made) == 2)
        source = client.read_stored_preset(0, 0)
        read = hxfiles.read_preset(made[0].read_bytes())
        want = _content(read.preset(files.models)[0])
        same = lambda blob: _content(Preset.decode(blob)).blocks() == want.blocks()
        check("the file holds what the Floor has stored", same(source))
        # one of them to the place that is picked
        chosen("importPresets", paths=[str(made[0])], to={"setlist": setlist, "number": number})
        check("not answered with Replace: nothing is changed", client.read_stored_preset(*place) == old)
        asked = chosen("importPresets", paths=[str(made[0])], to={"setlist": setlist, "number": number}, button=0)
        check("the question names the place", f"{number:03d}" in asked or "32D" in asked or read.name in asked)
        time.sleep(4)
        check("the preset is in the place that was picked, no other name changed", same(client.read_stored_preset(*place))
              and names() == was[:number] + [read.name] + was[number + 1:])
        # a setlist file with one preset, whose name is taken too
        one = hxfiles.FileSetlist(TEST, tuple(hxfiles.FilePreset.of("ZZ One", old, files.models) if n == number else None for n in range(128)))
        (out / "one.hls").write_bytes(hxfiles.write_setlist(one))
        chosen("importSetlist", paths=[str(out / "one.hls")], button=1, wait=90)
        time.sleep(5)
        check("the setlist has the file's name", [e.name for e in client.setlists()] == called[:setlist] + [TEST] + called[setlist + 1:])
        check("only the one place of the file was written", names() == was[:number] + ["ZZ One"] + was[number + 1:])
        client.rename_setlist(setlist, called[setlist])
        time.sleep(5)
        client.write_stored_preset(setlist, number, was[number], old)
        check("name and preset are back", [e.name for e in client.setlists()] == called and names() == was)
        # IRs into the slots that are picked
        a, b = slots = [n for n in range(126, -1, -1) if n not in before][:2]
        wavs = [sound(out / f"{TEST} {name}.wav", pitch) for name, pitch in (("A", 0.3), ("B", 0.9))]
        chosen("irsInto", paths=[str(wavs[0])], slot=a + 1)
        now = listed()
        check(f"an IR is in slot {a + 1}, which was picked", now.get(a, ("",))[0] == f"{TEST} A" and {n: v for n, v in now.items() if n != a} == before)
        told = len(desk.posts("notice"))
        desk.ask("irCopy", {"from": [[a + 1, f"{TEST} A"]], "to": b + 1})
        end = time.monotonic() + 30
        while time.monotonic() < end and len(desk.posts("notice")) == told:
            time.sleep(0.1)
        time.sleep(1)
        now = listed()
        check(f"its copy is in slot {b + 1}, the same", now.get(b) == now.get(a) is not None and client.read_ir(b) == client.read_ir(a))
        chosen("irExport", paths=[str(folder)], slots=[b + 1])
        check("exported to a WAV file", len(list(folder.glob("*.wav"))) == 1)
        end = time.monotonic() + 150
        asked = ""
        while not asked and time.monotonic() < end:         # (refused until every stored preset has been read)
            asked = chosen("irsInto", paths=[str(wavs[1])], slot=a + 1, button=0, wait=12)
            time.sleep(0 if asked else 8)
        now = listed()
        check("replaced after the question; the copy is as it was", now.get(a, ("",))[0] == f"{TEST} B" and now.get(b, ("",))[0] == f"{TEST} A")
    finally:
        try:
            if first is not None and old:
                session.ask(lambda: session.load(first.setlist, first.number))
                time.sleep(7)
                desk.rest()
                if [e.name for e in client.setlists()] != called:
                    client.rename_setlist(setlist, called[setlist])
                    time.sleep(5)
                if client.read_stored_preset(*place) != old or names() != was:
                    client.write_stored_preset(setlist, number, was[number], old)
                for slot in slots:
                    if listed().get(slot, ("",))[0].startswith(TEST):
                        IrLibrary(client).clear(slot)
                bad += not ok("the IRs are as before", listed() == before)
                bad += not ok("the preset, its setlist and the names are as before", _same(client.read_stored_preset(*place), old)
                              and names() == was and [e.name for e in client.setlists()] == called)
                bad += not ok("the first preset is loaded, not edited", session.view.place == first and not client.current().edited)
            print(f"{bad} FAILED" if bad else "all ok")
        finally:
            for area in areas:
                getattr(area, "close", lambda: None)()
            session.close()
    return bad


if __name__ == "__main__":
    if len(sys.argv) != 6 or not (sys.argv[5] == "--go" or sys.argv[5].startswith("--fake=")):
        sys.exit(__doc__)
    fake = Path(sys.argv[5][7:]) if sys.argv[5] != "--go" else None
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hxu-files2-", ignore_cleanup_errors=True) as temporary:
        data = Path(temporary)
        os.environ["LOCALAPPDATA"] = str(data / "editor")   # (before any of the editor's modules is loaded)
        from hxhost.floorfacts import FloorFacts
        from hxhost.floorjobs import FloorJobs
        from hxhost.main import Files, _transport, make_areas
        shown, link = Files(Path(sys.argv[1]), data), _transport(fake)
        jobs = FloorJobs(link)
        facts = FloorFacts(link, jobs.tools, jobs.lock)
        try:
            sys.exit(1 if run(link, shown, make_areas(jobs, facts, shown, data), folder, (int(sys.argv[3]), int(sys.argv[4])), facts.learn) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
