"""On the real Floor's EDIT BUFFER, nothing is stored: what each command type's values take, and what a change does to the
preset. Needs a loaded preset without unsaved changes, FS1 and EXP 1 free best. Ends by loading the preset again.

    python command_ranges.py --go [--instant] [--looks]

Puts every type on FS1 and EXP 1, then tries each value upwards from 0 until the Floor refuses it or holds another one
(past TOP by doubling and halving, to MOST), and -1. Prints what changed in the preset (positions, switch uses, the
snapshots' copies) and rows for commands.RANGES.
THE TYPES INCLUDE CV AND EXT AMP, put on FS1 and EXP 1: unplug what must not get a signal; do not step on them.
--instant: the instant types too, on Instant 1. An instant command may be SENT at once: MIDI, CV, Ext Amp and Hotkey (a
key typed on a connected computer). --looks: also a footswitch's longer labels and colours past the known ones.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost import commands                                 # noqa: E402
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.errors import FloorError                        # noqa: E402
from hxhost.notices import BufferLoaded                     # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.protocol import K                               # noqa: E402
from hxhost.session import _content                         # noqa: E402

TOP = 130                       # one past every 7-bit range: up to here each value is tried
MOST = 65535
WAIT = 2.0                      # seconds before the preset loaded again is read once more
TRIED = {"switch": 6, "exp": 19, "instant": 0}


def ok(what, true):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    return true


def sections(client):
    preset = Preset.decode(client.read_edit_buffer())
    return {"commands": list(zip(preset.value((2, 0)), preset.value((2, 1)))),
            "switches": preset.value((3, 8)),
            "count": [preset.value((10, 7))],
            **{f"snapshot {n + 1} commands": preset.value((10, 10, n, 1)) for n in range(8)}}


def changed(before, after):
    for key in before:
        if len(before[key]) != len(after[key]):
            print(f"       {key}: {len(before[key])} entries -> {len(after[key])}")
        for n, (was, now) in enumerate(zip(before[key], after[key])):
            if was != now:
                print(f"       {key}[{n}]: {was} -> {now}")


def takes(client, source, kind, number, value) -> bool:
    try:
        client.set_command_value(source, kind, number, value)
        return client.read_command(source)[K.COMMAND_VALUES][number] == value
    except (FloorError, IndexError, KeyError):
        return False


def highest(client, source, kind, number):
    """The highest value taken, None without one. MOST: no limit seen."""
    last = None
    for value in range(TOP + 1):
        if not takes(client, source, kind, number, value):
            return last
        last = value
    while last < MOST:
        probe = min(last * 2, MOST)
        if takes(client, source, kind, number, probe):
            last = probe
            continue
        while probe - last > 1:
            middle = (last + probe) // 2
            if takes(client, source, kind, number, middle):
                last = middle
            else:
                probe = middle
        return last
    return last


def run(transport, instant: bool = False, looks: bool = False) -> None:
    client = FloorClient(transport)
    client.connect()
    try:
        now = client.current()
        if not ok("nothing unsaved", not now.edited):
            return
        start = client.read_edit_buffer()
        rows = {}
        try:
            for group, source in TRIED.items():
                if group == "instant" and not instant:
                    continue
                for kind, name in commands.TYPES[group].items():
                    before = sections(client)
                    try:
                        client.set_command_type(source, kind)
                    except FloorError as error:
                        ok(f"{name} ({kind}) on source {source}: refused {error}", False)
                        continue
                    answer = client.read_command(source)
                    ok(f"{name} ({kind}) on source {source}: {list(answer[K.COMMAND_VALUES])}",
                       answer[K.COMMAND_TYPE] == kind
                       and len(answer[K.COMMAND_VALUES]) == 1 + len(commands.FIELDS[kind]))
                    changed(before, sections(client))
                    for number, field in enumerate(commands.FIELDS[kind], 1):
                        low = -1 if takes(client, source, kind, number, -1) else 0
                        high = highest(client, source, kind, number)
                        if high is not None and high < MOST:
                            rows[kind, number] = (low, high)
                        print(f"     {name} {field}: {low} .. {high}", flush=True)
                client.set_command_type(source, 0)
            _looks(client, looks)
        finally:
            print("RANGES rows:")
            for key, value in rows.items():
                print(f"    {key}: {value},")
            loaded_again(client, now.setlist, now.preset, start)
    finally:
        client.close()


def loaded_again(client, setlist, preset, start) -> None:
    """Loads the preset and compares: at once, and again after a wait, so it shows whether the first read was early."""
    notices = []
    heard, client.on_notice = client.on_notice, notices.append
    client.load_preset(setlist, preset)
    told = any(isinstance(n, BufferLoaded) for n in notices)
    at_once = client.read_edit_buffer()
    time.sleep(WAIT)
    later = client.read_edit_buffer()
    client.on_notice = heard
    print(f"     'buffer loaded' (notice 21) before the first read: {told}")
    if at_once != start:
        print("     at once differs in:", differences(Preset.decode(start), Preset.decode(at_once)))
    same = _content(Preset.decode(later)) == _content(Preset.decode(start))
    print(f"     read at once: {'the same bytes' if at_once == start else 'other bytes'}; after {WAIT} s: "
          f"{'the same bytes' if later == start else 'other bytes'}")
    ok("loaded again, as it was (but for the selection and the Floor's own labels)", same and not client.current().edited)
    if later != start:
        print("     differs in:", differences(Preset.decode(start), Preset.decode(later)))
    if not same:
        stored = client.read_stored_preset(setlist, preset)
        ok("  what is loaded is what is stored",
           stored is not None and _content(Preset.decode(stored)) == _content(Preset.decode(later)))


def differences(one, other) -> list:
    """The paths, two or three keys deep, at which two presets differ."""
    found = []

    def walk(path, a, b):
        if a == b:
            return
        if len(path) < 3 and isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
            for key in a:
                walk(path + (key,), a[key], b[key])
        elif len(path) < 3 and isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for n, (x, y) in enumerate(zip(a, b)):
                walk(path + (n,), x, y)
        else:
            found.append(path)
    for section in (0, 1, 2, 3, 4, 5, 6, 7, 10, 12):
        walk((section,), one.value((section,)), other.value((section,)))
    return found[:30]


def _looks(client, more: bool) -> None:
    client.set_command_type(TRIED["switch"], 1)
    switch = TRIED["switch"] - commands.FIRST_SWITCH
    labels = ("x" * 16, "") + (("y" * 24,) if more else ())
    colours = (11, 0) + ((12,) if more else ())
    for what, set_it, asked in [("label", client.set_switch_label, t) for t in labels] + \
                               [("colour", client.set_switch_colour, n) for n in colours]:
        before = sections(client)
        try:
            set_it(switch, asked)
        except FloorError as error:
            print(f"     {what} {asked!r}: refused {error}")
            continue
        print(f"     {what} {asked!r}:")
        changed(before, sections(client))
    client.set_command_type(TRIED["switch"], 0)


if __name__ == "__main__":
    if not set(sys.argv[1:]) <= {"--go", "--instant", "--looks"} or "--go" not in sys.argv:
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    run(usb_transport(), "--instant" in sys.argv, "--looks" in sys.argv)
