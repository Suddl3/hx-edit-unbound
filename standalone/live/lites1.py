"""Two captures of a check's own library in IR slots of the real Floor, as from before it had a store: for rows1.js --only=S4-08.

    python lites1.py LIBRARY put|clear --go

WRITES STORAGE: put writes them into IR slots 121 and 122 and refuses when one is not empty, or when the store's number 121 or 122
is taken. clear empties those slots, only where they hold exactly these captures.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.editor import module                            # noqa: E402
from hxhost.floorusb import usb_transport                   # noqa: E402

SLOTS = {121: "Made Clean", 122: "Made Crunch"}             # (as the pages count, from 1)


def main(library: Path, do: str) -> int:
    convert, entries = module("floor_lite_store"), json.loads((library / "catalog.json").read_text(encoding="utf-8"))
    made = {}
    for slot, name in SLOTS.items():
        identity = next(key for key, entry in entries.items() if entry["name"] == name)
        made[slot] = convert.payload_from_file(library / f"{identity}.nam", "original")
    client = FloorClient(usb_transport())
    client.connect()
    try:
        client.hello_librarian()
        there = {entry.index + 1: entry.name for entry in client.irs()}
        if do == "put":
            if taken := [slot for slot in SLOTS if slot in there]:
                print(f"slots {taken} are not empty: nothing was written")
                return 1
            for slot, name in SLOTS.items():
                client.write_ir(slot - 1, name, made[slot])
        for slot, name in SLOTS.items() if do == "clear" else ():
            if slot in there and there[slot] == name and client.read_ir(slot - 1) == made[slot]:
                client.clear_ir(slot - 1)
        now = client.irs()
        print(f"{len(now)} IR slots used;", {e.index + 1: e.name for e in now if e.index + 1 in SLOTS},
              "marked:", [e.index + 1 for e in now if e.raw.get(0x7C) or e.raw.get(0x7D)])
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]) if sys.argv[3:] == ["--go"] and sys.argv[2] in ("put", "clear") else __doc__)
