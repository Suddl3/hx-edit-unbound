"""Settings, metronome, tempo and a look on the real Floor, through the whole host; everything is put back. About 20 seconds.

    python settings1.py [--hx-edit FOLDER]

Close HX Edit first; begin on a preset without unsaved changes. Writes to the Floor's storage: the Unbound setting Beats, one
step and back. The metronome's own values and the tempo only go to the edit buffer, and the preset is loaded again at the end, by way of the next one.
The look stays on this PC, in a folder that is gone afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hxhost import main as host                         # noqa: E402
from hxhost.area_looks import LooksArea                  # noqa: E402
from hxhost.area_metronome import MetronomeArea          # noqa: E402
from hxhost.area_settings import SettingsArea            # noqa: E402
from hxhost.area_tempo import TempoArea                  # noqa: E402
from hxhost.client import FloorClient                   # noqa: E402
from hxhost.floorfacts import FloorFacts                # noqa: E402
from hxhost.preset import Preset                        # noqa: E402

BEATS = 0x10000 + 0xD6                                  # the page's number of the Unbound setting Beats
TEMPO, TEMPO_SELECT = 16, 14                            # settings


class Page:
    """The app's side of the host's two pipes: one Workbench."""

    def __init__(self) -> None:
        self.lines: queue.Queue = queue.Queue()
        self.last: dict[str, Any] = {}
        self.notices: list[str] = []

    def write(self, text: str) -> None:
        line = json.loads(text)
        message = line.get("message") or {}
        if line.get("page") == "workbench" and message:
            self.last[message["type"]] = message
            if message["type"] == "notice":
                self.notices.append(message["text"])

    def flush(self) -> None:
        pass

    def ask(self, name: str, value: Any = None) -> None:
        self.lines.put(json.dumps({"type": "action", "page": "workbench", "name": name, "value": value}))

    def get(self, kind: str) -> Any:
        return (self.last.get(kind) or {}).get(kind)

    def until(self, true: Callable[[], Any], seconds: float = 8.0) -> Any:
        end = time.monotonic() + seconds
        while not (found := true()):
            if time.monotonic() > end:
                raise TimeoutError(f"waited in vain; notices: {self.notices[-3:]}")
            time.sleep(0.01)
        return found

    def rows(self) -> dict:
        shown = (self.get("options") or {}).get("floorSettings") or {}
        return {row["id"]: row for c in shown.get("categories", ()) for p in c["pages"] for row in p["rows"]}


def run(transport: Any, shown: Any, facts: FloorFacts, say: Callable[[str], None] = print) -> int:
    """How many steps failed."""
    page, failed, client = Page(), 0, FloorClient(transport)    # (serve() makes the client that takes the notices)
    page.lines.put(json.dumps({"type": "ready", "page": "workbench"}))
    thread = threading.Thread(target=host.serve, daemon=True, args=(transport, shown, iter(page.lines.get, None), page),
                              kwargs={"areas": [SettingsArea(facts, shown.choices), MetronomeArea(facts), TempoArea(), LooksArea(shown.choices)],
                                      "ask_firmware": facts.learn})

    def step(name: str, do: Callable[[], Optional[str]]) -> bool:
        nonlocal failed
        began = time.monotonic()
        try:
            more = do() or ""
            say(f"ok   {name} ({(time.monotonic() - began) * 1000:.0f} ms) {more}".rstrip())
            return True
        except Exception as error:
            failed += 1
            say(f"FAIL {name}: {type(error).__name__}: {str(error)[:300]}")
            return False

    def expect(true: Any, words: str) -> None:
        if not true:
            raise AssertionError(words)
    state = lambda: page.get("state") or {}
    metronome = lambda: page.get("metronome") or {}
    beats = lambda: page.rows()[BEATS]
    before: dict = {}

    def start() -> str:
        page.until(lambda: state().get("preset") and page.get("options"), 15)
        expect(not client.current().edited, "the preset has unsaved changes: nothing was done")
        before.update(settings=client.all_settings(), buffer=client.read_edit_buffer(), place=state()["preset"])
        firmware = facts.firmware
        return f"firmware from the {firmware.source if firmware else 'default'}, {len(page.rows())} settings"

    def setting() -> str:
        was = beats()["at"]
        for to in (was + 1 if was < 10 else was - 1, was):
            page.ask("floorSetting", {"id": beats()["id"], "to": to, "from": beats()["at"]})
            page.until(lambda: beats()["at"] == to and beats().get("said", {}).get("state") == "changed")
        return "there and back, each read back"

    def own() -> str:
        try:
            page.until(metronome, 4)
        except TimeoutError:
            return "SKIPPED: this Floor keeps no metronome in its presets"
        page.until(lambda: metronome()["state"] == "read")
        if not metronome()["perPreset"]:
            return "SKIPPED: Per Preset is off"
        code = lambda v: 1 + 2 * (v["beats"] - 2) + v["accent"] if v else 0
        was = code(metronome()["own"])
        for to in (7 if was != 7 else 9, was):
            page.ask("metronome", {"epoch": metronome()["epoch"], "to": to})
            page.until(lambda: code(metronome()["own"]) == to and not metronome()["busy"])
            expect(metronome()["said"] is None, f"said {metronome()['said']}")
        page.until(lambda: state().get("metronomeUnsaved") and state()["changed"])
        return f"there and back; the Floor itself says edited: {client.current().edited}"

    def tempo() -> str:
        now = Preset.decode(client.read_edit_buffer())
        to = now.tempo + 1 if now.tempo < 239 else now.tempo - 1
        was = client.setting(TEMPO)
        try:
            page.ask("tempo", to)
            page.until(lambda: abs((state().get("tempo") or 0) - to) < 0.01)
            after = Preset.decode(client.read_edit_buffer())
            expect(abs(after.tempo - to) < 0.01, f"the Floor has {after.tempo}")
            moved = [n for n, (a, b) in enumerate(zip(now.snapshots(), after.snapshots())) if a.tempo != b.tempo]
            page.ask("undo")
            page.until(lambda: abs(state()["tempo"] - now.tempo) < 0.01)
            expect(not any("undone" in text for text in page.notices), "undo was refused")
        finally:                                        # (it may be the global one, which no preset brings back)
            if client.setting(TEMPO) != was:
                client.set_tempo(was)
        return f"there and back by undo; Tempo Select {client.setting(TEMPO_SELECT)}; snapshots whose tempo went with it: {moved}"

    def look() -> str:
        where = {key: state()["preset"][key] for key in ("setlist", "number")}
        key, scene = f"{where['setlist']}:{where['number']}", next(iter(shown.catalog()["scenes"]))
        at, looks = state()["undoAt"], lambda: (page.get("look") or {}).get("presets", {})
        page.ask("look", {"scope": "preset", "preset": where, "scene": scene})
        page.until(lambda: key in looks() and state()["undoAt"] == at + 1)
        page.ask("undo")
        page.until(lambda: key not in looks() and state()["undoAt"] == at)
        return "a draft on this PC, and undone"

    def back() -> str:
        place = before["place"]                         # (the loaded preset is not loaded again: by way of the next)
        page.ask("preset", "next")
        page.until(lambda: state()["preset"]["number"] != place["number"])
        page.ask("preset", {"setlist": place["setlist"], "number": place["number"]})
        page.until(lambda: state()["preset"]["number"] == place["number"] and not state()["changed"])
        now, was = client.all_settings(), before["settings"]
        differ = [(group, n) for group in was for n in was[group] if now[group].get(n) != was[group][n]]
        expect(not differ, f"settings that differ (group, number): {differ}")
        expect(client.read_edit_buffer() == before["buffer"], "the edit buffer is not as it was")
        return "every setting and the edit buffer as before"

    thread.start()
    try:
        if step("start", start):
            for name, do in (("an Unbound setting", setting), ("the preset's metronome", own), ("the tempo", tempo), ("a look", look)):
                step(name, do)
            step("all as before", back)
    finally:
        page.lines.put(None)
        thread.join(5)
    say(f"{failed} FAILED" if failed else "all ok")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--hx-edit", type=Path, default=Path(os.environ.get("HX_EDIT_DIR") or host.HX_EDIT))
    asked = parser.parse_args()
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-live-", ignore_cleanup_errors=True) as folder:
        transport = usb_transport()
        return 1 if run(transport, host.Files(asked.hx_edit, Path(folder)), FloorFacts(transport)) else 0


if __name__ == "__main__":
    sys.exit(main())
