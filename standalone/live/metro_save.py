"""A preset's own metronome through a save and a restart, on the real Floor. Three runs, a restart between the first and the second:

    python metro_save.py save  S_PPP FILE --go      changes the tile's beats and accent, saves as the page does, reads the stored preset
    python metro_save.py check S_PPP FILE           loads the place by way of another; the tile and the stored preset say what was saved
    python metro_save.py back  S_PPP FILE --go      the preset that was there is written back

WRITES STORAGE at S_PPP only, a place whose preset is called New Preset. FILE keeps the preset that was there. Close HX Edit first.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from hxhost import main as host                         # noqa: E402
from hxhost.area_metronome import MetronomeArea          # noqa: E402
from hxhost.area_save import SaveArea                    # noqa: E402
from hxhost.area_settings import SettingsArea            # noqa: E402
from hxhost.client import FloorClient                   # noqa: E402
from hxhost.floorfacts import FloorFacts                # noqa: E402
from hxhost.preset import Preset                        # noqa: E402
from settings1 import Page                              # noqa: E402

EMPTY = "New Preset"


def code(own: Any) -> int:
    return 1 + 2 * (own["beats"] - 2) + own["accent"] if own else 0


def metronome_of(blob: bytes) -> str:
    return (Preset.decode(blob).metronome or b"").hex()


def run(transport: Any, shown: Any, facts: FloorFacts, what: str, place: tuple[int, int], file: Path, say: Callable[[str], None] = print) -> int:
    """0: all as it should be."""
    page, client = Page(), FloorClient(transport)
    page.lines.put(json.dumps({"type": "ready", "page": "workbench"}))
    thread = threading.Thread(target=host.serve, daemon=True, args=(transport, shown, iter(page.lines.get, None), page),
                              kwargs={"areas": [SettingsArea(facts, shown.choices), MetronomeArea(facts), SaveArea()], "ask_firmware": facts.learn})
    state, tile = lambda: page.get("state") or {}, lambda: page.get("metronome") or {}
    where = lambda: (state()["preset"]["setlist"], state()["preset"]["number"])

    def expect(true: Any, words: str) -> None:
        if not true:
            raise AssertionError(words)
        say(f"ok   {words}")

    def load(setlist: int, number: int) -> None:
        if where() != (setlist, number):
            if where()[0] != setlist:                       # (as on the page: a setlist is looked at before one of its presets is loaded)
                page.ask("setlist", {"setlist": setlist})
                page.until(lambda: (state().get("looking") or {}).get("setlist") == setlist and state()["looking"]["state"] == "ok")
            page.ask("preset", {"setlist": setlist, "number": number})
            page.until(lambda: where() == (setlist, number) and not state()["changed"], 30)     # (it waits for a rest first)
        page.until(lambda: tile().get("state") == "read", 20)

    def save() -> None:
        name = client.preset_names(place[0])[place[1]].name
        expect(name == EMPTY, "the place is an empty one")
        old = client.read_stored_preset(*place)
        expect(old, "its preset is read")
        file.write_text(json.dumps({"old": old.hex(), "name": name}))
        load(*place)
        expect(tile()["perPreset"], "Per Preset is on")
        to = 7 if code(tile()["own"]) != 7 else 9
        file.write_text(json.dumps({"old": old.hex(), "name": name, "code": to}))
        page.ask("metronome", {"epoch": tile()["epoch"], "to": to})
        page.until(lambda: code(tile()["own"]) == to and not tile()["busy"] and state().get("metronomeUnsaved"))
        expect(state()["changed"], "the tile has the new beats and accent, not saved yet")
        page.ask("save")
        page.until(lambda: not state().get("metronomeUnsaved") and not state()["changed"], 15)
        new = client.read_stored_preset(*place)
        expect(metronome_of(new) not in ("", metronome_of(old)), "saved: the stored preset has another metronome")
        file.write_text(json.dumps({"old": old.hex(), "name": name, "code": to, "metronome": metronome_of(new)}))

    def check() -> None:
        kept = json.loads(file.read_text())
        load(place[0], place[1] - 1 if place[1] else 1)
        expect(code(tile()["own"]) != kept["code"], "another preset does not have these beats and accent")
        load(*place)
        page.until(lambda: code(tile()["own"]) == kept["code"])
        say("ok   the preset loaded again has them in the tile")
        expect(metronome_of(client.read_stored_preset(*place)) == kept["metronome"], "the stored preset has the same metronome, byte for byte")

    def back() -> None:
        kept = json.loads(file.read_text())
        old = bytes.fromhex(kept["old"])
        load(place[0], place[1] - 1 if place[1] else 1)
        client.write_stored_preset(*place, kept["name"], old)
        now = client.read_stored_preset(*place)
        expect(metronome_of(now) == metronome_of(old), "the metronome is the old one again")
        expect(client.preset_names(place[0])[place[1]].name == kept["name"], "and so is the name")
        say(f"     byte for byte as before: {now == old}")

    thread.start()
    try:
        page.until(lambda: state().get("preset") and page.get("options"), 15)
        expect(not client.current().edited, "nothing unsaved on the Floor")
        {"save": save, "check": check, "back": back}[what]()
        say("all ok")
        return 0
    except Exception as error:
        say(f"FAIL {type(error).__name__}: {str(error)[:300]}")
        return 1
    finally:
        page.lines.put(None)
        thread.join(5)


def main() -> int:
    asked = sys.argv[1:]
    if len(asked) not in (3, 4) or asked[0] not in ("save", "check", "back") or (asked[0] != "check") != (asked[3:] == ["--go"]):
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    setlist, number = (int(n) for n in asked[1].split("_"))
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        transport = usb_transport()
        shown = host.Files(Path(os.environ.get("HX_EDIT_DIR") or host.HX_EDIT), Path(folder))
        return run(transport, shown, FloorFacts(transport), asked[0], (setlist, number), Path(asked[2]))


if __name__ == "__main__":
    sys.exit(main())
