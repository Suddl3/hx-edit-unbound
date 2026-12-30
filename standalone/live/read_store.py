"""What the Floor's store, settings and metronome answer over our link. Reads only; about 20 seconds.

    python read_store.py [--tools <hx-unbound-floor checkout>] [--seconds 5]

Close HX Edit first. A guard under our own requests lets out only those of READS, so they can change nothing. No names
are printed. --tools: hx_ctl.py, in a process of its own, also reads the current preset through a pipe that only this run
knows the name of. The pipe has no such guard: nothing else can find it, and that process asks for nothing else.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]

from hxhost.errors import FloorError                                                        # noqa: E402
from hxhost.protocol import Ed, Lib, Service                                                # noqa: E402
from hxhost.toollink import IDENTIFY, READ, STORE, ToolLink, preset_lists, read_floor       # noqa: E402

ALL_SETTINGS = 85
READS = {(Service.EDITOR, IDENTIFY), (Service.EDITOR, ALL_SETTINGS), (Service.EDITOR, READ), (Service.EDITOR, Ed.CURRENT),
         (Service.LIBRARIAN, Lib.PRESET_NAMES), (Service.LIBRARIAN, STORE)}
OP = 1                          # the store request's key for what to do
STORE_READS = {0, 1, 7, 0x0A}   # INFO, LIST, READ, SUMMARY
METRONOME = 238
RATE = 60


class NotARead(FloorError):
    pass


class ReadOnly:
    """A transport that sends reads and refuses the rest."""

    def __init__(self, transport):
        self._transport, self.between_loads = transport, transport.between_loads

    @property
    def connected(self) -> bool:
        return self._transport.connected

    def request(self, service, cmd, params=None, timeout=None, turn=None):
        store = service == Service.LIBRARIAN and cmd == STORE
        if (service, cmd) not in READS or store and (not isinstance(params, dict) or params.get(OP) not in STORE_READS):
            raise NotARead(f"service {service} command {cmd} is not a read")
        return self._transport.request(service, cmd, params, timeout, turn)


def beside(link: ReadOnly, seconds: float, work: Callable[[], object] | None) -> str:
    """Asks for the current preset 60 times a second, in place of a knob, while work() runs over and over."""
    stop, rounds, trouble = threading.Event(), [], []

    def run():
        try:
            while work and not stop.is_set():
                began = time.perf_counter()
                work()
                rounds.append(time.perf_counter() - began)
        except Exception as error:
            trouble.append(repr(error))
    other = threading.Thread(target=run)
    other.start()
    late, start = [], time.perf_counter() + 0.02
    try:
        for n in range(int(seconds * RATE)):
            time.sleep(max(0.0, start + n / RATE - time.perf_counter()))
            link.request(Service.EDITOR, Ed.CURRENT, {})
            late.append((time.perf_counter() - start - n / RATE) * 1000)
    finally:
        stop.set()
        other.join(15)
    late.sort()
    return (f"middle {late[len(late) // 2]:.1f} ms, 98 % {late[int(len(late) * .98)]:.1f}, last {late[-1]:.1f}; "
            f"{len(rounds)} rounds beside it{'; TROUBLE ' + trouble[0] if trouble else ''}")


def run(transport, say: Callable[[str], None], seconds: float = 5.0) -> bool:
    """All the reads over an open transport. True when every step gave what it should."""
    import floor_metronome
    import floor_settings
    from floor_store_live import LiveStore
    link, good = ReadOnly(transport), []

    def step(name: str, ok: bool, more: object = "") -> None:
        good.append(ok)
        say(f"{'ok  ' if ok else 'FAIL'} {name}: {more}")

    reading = floor_settings.Reading()
    began = time.perf_counter()
    firmware = read_floor(link, reading)
    step("the firmware says what it is", firmware is not None, f"{(time.perf_counter() - began) * 1000:.0f} ms")
    if firmware is None:
        return False
    step("all settings", reading.state == "read", f"{len(reading.values or {})} values, Unbound's: {reading.table_state}")
    tools = ToolLink(link)
    one = tools("floor_setting_request", READ, 1, None)
    step("one setting", one.get("rc") == 0 and not one.get("nil"), one)
    if floor_metronome.supported(reading):
        answer = tools("floor_setting_request", READ, METRONOME, None)
        step("the preset's metronome", answer.get("rc") == 0 and not answer.get("nil"), answer)
    lists = preset_lists(link)(range(8))
    step("preset lists", len(lists) == 8, [len(x) for x in lists.values()])
    say(f"     60 reads a second alone: {beside(link, seconds, None)}")
    if firmware.store is None:
        say("     this firmware has no capture store")
        return all(good)

    live = LiveStore(tools)
    live.note({"type": "floorStoreLive", "event": "ready"})
    info, why = live.run_job(firmware, lambda c: c.info(), writes=False)
    step("the store's INFO", bool(info and info.ok), why or getattr(info, "status", None))
    began = time.perf_counter()
    listed, why = live.run_job(firmware, lambda c: c.list(), writes=False)
    entries = listed.data if listed and listed.ok else []
    step("the store's LIST", bool(listed and listed.ok), why or f"{len(entries)} files, {(time.perf_counter() - began) * 1000:.0f} ms")
    whole = [e for e in entries if e.state == "ok" and not e.place and e.length]
    if whole:
        smallest = min(whole, key=lambda e: e.length)

        def read_one():
            got, _ = live.run_job(firmware, lambda c: c.read(smallest.idx), writes=False)
            assert got and got.ok and len(got.data) == smallest.length, getattr(got, "status", None)
        began = time.perf_counter()
        read_one()
        step("one file, its CRC right", True, f"{smallest.length} bytes, {(time.perf_counter() - began) * 1000:.0f} ms")
        text = beside(link, seconds, read_one)
        step("60 reads a second beside the store", "TROUBLE" not in text, text)
    if reading.table is not None:
        text = beside(link, seconds, lambda: tools("floor_setting_request", READ, METRONOME, None))
        step("60 reads a second beside settings reads", "TROUBLE" not in text, text)
    return all(good)


def through_the_pipe(transport, tools: Path, say: Callable[[str], None]) -> bool:
    """The Floor tools in a process of their own: the current preset 200 times, on the second editor port."""
    from hxhost.toolpipe import ToolPipe
    name = r"\\.\pipe\hxu-read-" + uuid.uuid4().hex
    folder = tools / "helix-floor" / "floor" / "auto" / "hx"
    code = ("import time, hx_ctl\nwith hx_ctl.HxCtl(link='pipe') as h:\n    t = time.perf_counter()\n"
            "    for _ in range(200): h.current()\n    print('200 reads,', round((time.perf_counter() - t) * 5, 1), 'ms each')")
    pipe = ToolPipe(transport, name)
    pipe.start()
    try:
        done = []
        env = {**os.environ, "HX_LINK": "pipe", "HXU_LINK_PIPE": name, "PYTHONPATH": str(folder)}
        ran = threading.Thread(target=lambda: done.append(subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)))
        ran.start()
        text = beside(ReadOnly(transport), 3.0, None)
        ran.join(35)
    finally:
        pipe.stop()
    ok = bool(done) and done[0].returncode == 0
    say(f"{'ok  ' if ok else 'FAIL'} the Floor tools through the pipe: "
        f"{(done[0].stdout if ok else done[0].stderr[-400:] if done else 'no end').strip()}; ours meanwhile: {text}")
    return ok


def main() -> int:
    asked = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    asked.add_argument("--tools", type=Path)
    asked.add_argument("--seconds", type=float, default=5.0)
    args = asked.parse_args()
    from hxhost.floorusb import usb_transport
    transport, lost = usb_transport(), []
    transport.on_lost = lost.append
    transport.connect()
    try:
        ok = run(transport, lambda line: print(line, flush=True), args.seconds)
        if args.tools:
            ok = through_the_pipe(transport, args.tools, print) and ok
    finally:
        transport.close()
    print("the link was lost:" if lost else "the link held", *lost)
    return 0 if ok and not lost else 1


if __name__ == "__main__":
    sys.exit(main())
