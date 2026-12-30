"""Small known differences for restore1.py: WRITES STORAGE on the real Floor. Only after a backup that restore1.py has shown to be as the Floor is.

    python differ1.py SETTING VALUE --go

TEMPLATES 32A and 32B and USER 5 32C and 32D (those that hold a preset) get the preset of 01A as "Differs"; the last IR gets another
name; the setting gets the value. restore1.py puts all of it back.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hxhost.client import FloorClient                       # noqa: E402
from hxhost.floorusb import usb_transport                   # noqa: E402

SPOTS = ((7, 124), (7, 125), (6, 126), (6, 127))
if sys.argv[-1] != "--go":
    sys.exit(__doc__)
number, value = int(sys.argv[1]), eval(sys.argv[2], {})     # (a number, True or False, as given by hand)
client = FloorClient(usb_transport())
client.connect()
try:
    client.hello_librarian()
    here = client.current()
    assert not here.edited and (here.setlist, here.preset) not in SPOTS
    source = client.read_stored_preset(0, 0)
    was = client.setting(number)
    assert type(was) is type(value) and was != value, f"it is {was!r}"
    for setlist, preset in SPOTS:
        if client.read_stored_preset(setlist, preset) is None:
            print("empty, left:", setlist, preset)
            continue
        client.write_stored_preset(setlist, preset, "Differs", source)
        print("written:", setlist, preset)
    last = max(client.irs(), key=lambda entry: entry.index)
    client.rename_ir(last.index, "Differs")
    print("IR renamed: slot", last.index + 1)
    client.write_setting(number, value)
    time.sleep(0.3)
    print("setting", number, was, "->", client.setting(number))
finally:
    client.close()
