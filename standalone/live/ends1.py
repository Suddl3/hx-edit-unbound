"""What a preset holds at its inputs and outputs, set on the real Floor as a page asks for it. Edit buffer only: nothing is saved.

    python ends1.py HX_EDIT_FOLDER

On the loaded preset, without unsaved changes. Each control shown at input A and output A of path 1 gets another value (a switch the
other way, a number a step), the Floor's buffer is read, and Undo puts it back; then the input's settings are copied to path 2.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_clip import ClipArea                       # noqa: E402
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.area_ends import EndsArea                       # noqa: E402
from hxhost.preset import Preset                            # noqa: E402

MOST = 12                                                   # controls of a tab


def another(value, spec):
    low, high = spec.get("min"), spec.get("max")
    if type(value) is bool:
        return not value
    if low is None or high is None:
        return None
    if type(value) is int:
        return value + 1 if value < high else value - 1
    step = (high - low) / 4
    return value + step if value + step <= high else value - step


def run(transport, files):
    edit = EditArea()
    desk = Desk(transport, files, [edit, ClipArea(edit), EndsArea()])
    bad = 0
    try:
        desk.start()
        floor = lambda: Preset.decode(desk.client.read_edit_buffer())
        start = floor()
        state = lambda: desk.posts("state")[-1]["state"]
        for end in ("inputA", "outputA"):
            desk.ask("select", {"dsp": 0, "id": end})
            time.sleep(1.5)
            desk.rest()
            tabs = (state().get("endSettings") or {}).get("tabs") or []
            print(f"{end}: " + ("; ".join(f"{t['key']} ({len(t['params'])} controls{', ' + t['note'] if t.get('note') else ''})" for t in tabs) or "no settings"))
            for tab in tabs:
                for spec in tab["params"][:MOST]:
                    number, was = int(spec["id"][len("setting"):]), tab["values"][spec["id"]]
                    to = another(was, spec)
                    if to is None:
                        print(f"     {spec.get('name')}: no range, not tried")
                        continue
                    desk.ask("endSetting", {"dsp": 0, "id": end, "key": spec["id"], "value": to, "phase": "single"})
                    time.sleep(0.3)
                    now = floor()
                    others = {n for n in start.settings if now.settings.get(n) != start.settings[n]} - {number}
                    good = now.settings.get(number) is not None and abs(now.settings[number] - to) < 1e-4 and not others
                    desk.ask("undo")
                    time.sleep(0.3)
                    back = floor().settings == start.settings
                    bad += not ok(f"{tab['key']}, {spec.get('name')} ({number}): {was} to {to}, the Floor has {now.settings.get(number)}"
                                  + (f", others changed too: {sorted(others)}" if others else "") + ("" if back else ", NOT undone"), good and back)
        said = [m["text"] for m in desk.posts("notice")]
        if said:
            print("said:", said[-5:])
        ok("not one preset setting differs at the end", floor().settings == start.settings)
        place = desk.session.view.place
        desk.session.ask(lambda: desk.session.load(place.setlist, place.number))
        time.sleep(6)
        desk.rest()
        bad += not ok("loaded again, not edited", not desk.client.current().edited)
        print(f"{bad} FAILED" if bad else "all ok")
        return bad
    finally:
        desk.session.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-ends-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data))) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
