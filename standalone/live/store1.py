"""One preset of a backup file written to TEMPLATES 32A and what was there put back: the write a restore does, on the real Floor.

    python store1.py BACKUP.hxb SETLIST PRESET      (numbers from 0; WRITES 7_124 twice)
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from hxhost import catalog, hxbackup                     # noqa: E402
from hxhost.client import FloorClient                    # noqa: E402
from hxhost.floorjobs import FloorJobs                   # noqa: E402
from hxhost.presetstore import Held, PresetStore         # noqa: E402
from hxhost.floorusb import usb_transport                # noqa: E402

SPOT = (7, 124)
known = catalog.load(Path("C:/Program Files (x86)/Line6/HX Edit"))
preset = hxbackup.read(Path(sys.argv[1]).read_bytes()).setlists[int(sys.argv[2])].presets[int(sys.argv[3])]
made, notes = preset.preset(known)
transport = usb_transport()
client = FloorClient(transport)
client.connect()
try:
    client.hello_librarian()
    store = PresetStore(lambda: client, FloorJobs(transport), known)
    was = store.read_all([SPOT])[SPOT]
    assert was, "32A is empty: it could not be made empty again"
    new = Held(preset.name, made.encode())
    try:
        store.write(SPOT, new, was)                      # (NotStored if the Floor then holds anything else)
        print("ok   written and read back:", preset.name, notes)
    finally:
        now = store.read_all([SPOT])[SPOT]
        if now.blob != was.blob or now.name != was.name:
            client.write_stored_preset(*SPOT, was.name, was.blob)
        again = store.read_all([SPOT])[SPOT]
        print("put back byte for byte:", again.name == was.name and again.blob == was.blob)
finally:
    client.close()
