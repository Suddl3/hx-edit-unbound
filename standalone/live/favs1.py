"""Favourites, a setlist's name and an IR's name on the real Floor, and everything put back.

    python favs1.py OUT_FOLDER --go

WRITES STORAGE. It adds "ZZ Test" favourites at the END of the list only, renames, moves, uses and deletes those, and
compares the other favourites byte for byte with what it read first (kept in OUT_FOLDER). The setlist TEMPLATES is renamed
to TEMPLATEZ and back, the IR in slot 1 to a name with a Z and back. Refuses an edited preset and a list that already has
a "ZZ Test" entry; it stops at the first thing that is not as expected.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost import wire                                     # noqa: E402
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.protocol import K                               # noqa: E402
from hxhost.session import _content                         # noqa: E402

MARK = "ZZ Test"
SETLIST, SETLIST_NEW = "TEMPLATES", "TEMPLATEZ"


class Failed(Exception):
    pass


def ok(what, true, stop=True):
    print(("ok   " if true else "FAIL ") + what, flush=True)
    if stop and not true:
        raise Failed(what)


def names(client):
    return [entry.name for entry in client.favourites()]


def every(client):
    """The list and every favourite, as the Floor's bytes."""
    listed = client.favourites()
    return [wire.pack(entry.raw) for entry in listed], [wire.pack(client.read_favourite(entry.index)) for entry in listed]


def values(client, number):
    held = client.read_favourite(number)[K.FAVOURITE_MODEL]
    return {key: value for key, value in held.items() if key != K.PARAM}


def favourites(client, block, other):
    """Every command of the favourites, on entries of ours at the end."""
    own = names(client)
    count = len(own)
    client.save_favourite(block, count, MARK + " A", True)
    ok("saved from the block, at the end", names(client) == own + [MARK + " A"])
    held = client.read_favourite(count)
    client.write_favourite(count, MARK + " B", held, True)                  # (the shape HX Edit's paste has)
    ok("written before another (0x72)", names(client) == own + [MARK + " B", MARK + " A"])
    ok("its values are the same", values(client, count) == values(client, count + 1))
    client.save_favourite(block, count, MARK + " E", False)
    ok("saved from the block, in place of another (0x77, 1f False)", names(client) == own + [MARK + " E", MARK + " A"])
    client.save_favourite(block, count + 1, MARK + " F", True)
    ok("saved from the block, before another (0x77)", names(client) == own + [MARK + " E", MARK + " F", MARK + " A"])
    client.delete_favourite(count + 1)
    client.delete_favourite(count)
    ok("deleted", names(client) == own + [MARK + " A"])
    client.write_favourite(count + 1, MARK + " B", held, True)
    ok("written at the END (0x72 at the count)", names(client) == own + [MARK + " A", MARK + " B"])
    client.rename_favourite(count + 1, MARK + " C")
    ok("renamed", names(client) == own + [MARK + " A", MARK + " C"])

    client.write_favourite(count, MARK + " C", client.read_favourite(count + 1), True)
    ok("move up: the copy is in", names(client) == own + [MARK + " C", MARK + " A", MARK + " C"])
    client.delete_favourite(count + 2)
    ok("move up: the old one gone", names(client) == own + [MARK + " C", MARK + " A"])
    client.write_favourite(count + 2, MARK + " C", client.read_favourite(count), True)
    ok("move down: the copy is at the end", names(client) == own + [MARK + " C", MARK + " A", MARK + " C"])
    client.delete_favourite(count)
    ok("move down: the old one gone", names(client) == own + [MARK + " A", MARK + " C"])

    client.write_favourite(count + 1, MARK + " D", client.read_favourite(count), False)
    ok("written in place of another", names(client) == own + [MARK + " A", MARK + " D"])

    before = client.read_edit_buffer()
    now = client.current()
    try:
        client.use_favourite(other, count)
        model = values(client, count)[K.BODY][K.ENTRY][K.MODEL]
        ok("used on a block", Preset.decode(client.read_edit_buffer()).block(other).model == model)
        ok("the preset is edited now", client.current().edited)
    finally:
        client.load_preset(now.setlist, now.preset)
    end, same = time.monotonic() + 5, False                 # (a load takes the Floor about a second)
    while not same and time.monotonic() < end:
        time.sleep(0.3)
        same = not client.current().edited and _content(Preset.decode(client.read_edit_buffer())) == _content(Preset.decode(before))
    ok("the preset loaded again, as it was", same)


def remove_ours(client, count):
    """Only entries named MARK after the owner's, the last first. True when none is left and the count is as it was."""
    for number, name in reversed(list(enumerate(names(client)))):
        if number >= count and name.startswith(MARK):
            client.delete_favourite(number)
    left = names(client)
    gone = len(left) == count and not any(name.startswith(MARK) for name in left)
    ok("no entry of ours is left", gone, stop=False)
    return gone


def setlist_name(client):
    found = [entry.index for entry in client.setlists()]
    listed = [entry.name for entry in client.setlists()]
    ok(f"one setlist is named {SETLIST}", listed.count(SETLIST) == 1 and SETLIST_NEW not in listed)
    number = found[listed.index(SETLIST)]
    try:
        client.rename_setlist(number, SETLIST_NEW)
        ok("setlist renamed", client.setlists()[number].name == SETLIST_NEW)
    finally:
        client.rename_setlist(number, SETLIST)
        ok("setlist name back", [e.name for e in client.setlists()] == listed, stop=False)


def ir_name(client):
    old = next((entry.name for entry in client.irs() if entry.index == 0), None)
    ok("IR slot 1 holds an IR", bool(old))
    new = old[:-1] + ("Y" if old.endswith("Z") else "Z")
    listed = [(e.index, e.name) for e in client.irs()]
    try:
        client.rename_ir(0, new)
        ok("IR renamed", client.irs()[0].name == new)
    finally:
        client.rename_ir(0, old)
        ok("IR name back", [(e.index, e.name) for e in client.irs()] == listed, stop=False)


def run(transport, out: Path) -> None:
    client = FloorClient(transport)
    client.connect()
    try:
        client.hello_librarian()
        now = client.current()
        ok("the preset is not edited", not now.edited)
        first = every(client)
        out.mkdir(parents=True, exist_ok=True)
        kept = out / f"favourites-{time.strftime('%Y%m%d-%H%M%S')}.msgpack"
        kept.write_bytes(wire.pack(list(first)))
        own = names(client)
        ok(f"{len(own)} favourites read and kept in {kept.name}", not any(name.startswith(MARK) for name in own))
        blocks = Preset.decode(client.read_edit_buffer()).blocks()
        ok("the preset has a block", bool(blocks))
        try:
            other = next((b for b in blocks if b.model != blocks[0].model), blocks[0])
            favourites(client, blocks[0].grid, other.grid)
        finally:
            gone = remove_ours(client, len(own))
            same = every(client) == first
            ok("the other favourites are byte for byte as before", same, stop=False)
        if not (gone and same):                             # (nothing more is written)
            raise Failed(f"the favourites are not as before; what they were is in {kept}")
        setlist_name(client)
        ir_name(client)
    finally:
        client.close()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] != "--go":
        sys.exit(__doc__)
    from hxhost.floorusb import usb_transport
    try:
        run(usb_transport(), Path(sys.argv[1]))
    except Failed as error:
        sys.exit(f"stopped: {error}")
