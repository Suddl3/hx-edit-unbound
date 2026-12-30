"""READ ONLY, on the real Floor: what 0x30 answers for sources 0..40, beside the edit buffer's position of the same number.

    python command_read.py --go

It proves which source a position is only where a command is there: load a preset with commands on as many footswitches
(FS4 and up most of all), pedals and instants as there is, without unsaved changes. Also prints the Global EQ.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost import commands                                 # noqa: E402
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.errors import FloorError                        # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.protocol import K                               # noqa: E402


def ok(what, true):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    return true


def run(transport) -> None:
    client = FloorClient(transport)
    client.connect()
    try:
        preset = Preset.decode(client.read_edit_buffer())
        kinds, numbers = preset.value((2, 0)), preset.value((2, 1))
        print("     positions with a command:", {n: kind for n, kind in enumerate(kinds) if kind})
        copies = {p: row for p, _, row in preset.value((10, 10, preset.current_snapshot, 1)) or []}
        proven = []
        for source in range(41):
            try:
                answer = client.read_command(source)
            except FloorError as error:
                print(f"     source {source}: refused ({error})")
                continue
            kind, values = answer.get(K.COMMAND_TYPE), list(answer.get(K.COMMAND_VALUES) or [])
            print(f"     source {source}: type {kind}, values {values}")
            if source < len(kinds) and kinds[source]:
                row = numbers[source][1:1 + len(commands.FIELDS.get(kinds[source], ()))]
                if ok(f"source {source} is position {source}", kind == kinds[source] and values[1:] == row):
                    proven.append(source)
                if source in copies:                       # (a snapshot's copy: the first number is not compared)
                    ok("  and the current snapshot's copy of it", values[1:] == copies[source][1:len(values)])
            elif source < len(kinds):
                ok(f"source {source}: nothing there, as position {source}", not kind)
        print("     proven by a command that is there:", proven)
        held = client.global_eq()
        print(f"     Global EQ: on {held.on} (setting 203: {client.setting(203)}), values {list(held.values)}, "
              f"setting 198: {client.setting(198)}")
    finally:
        client.close()


if __name__ == "__main__":
    if sys.argv[1:] != ["--go"]:
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    run(usb_transport())
