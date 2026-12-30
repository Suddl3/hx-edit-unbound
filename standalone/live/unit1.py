"""What changes at the Floor and not by this program is followed: a block picked, a global setting. Nobody is at the Floor: the command
goes out past all that the editor keeps of its own doings, so that the Floor's notice (39, 22) is news to it, as one from the unit is.

    python unit1.py HX_EDIT_FOLDER [SETTING NAME]     (without a name: lists the settings with two or more choices)

WRITES one global setting (another choice of it, and back). Nothing unsaved on the Floor.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from loads1 import until                                    # noqa: E402


def run(transport, shown, name) -> None:
    from hxhost.area_settings import SettingsArea
    from hxhost.floorfacts import FloorFacts
    from hxhost.floorjobs import FloorJobs
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    desk = Desk(transport, shown, [SettingsArea(facts, shown.choices)], facts.learn)
    session, client = desk.session, desk.client

    def rows():
        page = desk.posts("options")[-1]["options"].get("floorSettings") or {}
        return [row for group in page.get("categories", []) for part in group["pages"] for row in part["rows"]]
    try:
        desk.start()
        ok("the settings are read", until(lambda: desk.posts("options") and rows(), 20), stop=True)
        if not name:
            for row in rows():
                print(row["id"], row["name"], row["value"], row["changed"])
            return
        first = session.view.selected
        others = [b.grid for b in session.view.preset.blocks() if b.grid != first and b.grid not in (0, 9)][:2]
        for grid in (*others, first):
            session.ask(lambda grid=grid: client.select_block(grid))
            ok(f"block {grid} picked there: the window's selection goes with it", until(lambda: session.view.selected == grid))
        row = next(r for r in rows() if r.get("name") == name)
        number, was = row["id"], client.setting(row["id"])
        now = next(v for v in (0, 1) if v != was)
        value = type(was)(now)

        def shown_value():
            return next(r for r in rows() if r["id"] == number)["value"]
        before = shown_value()
        try:
            session.ask(lambda: client.write_setting(number, value))
            shown_now = until(lambda: shown_value() != before)
            ok(f"{name} changed there: the page shows it ({before} -> {shown_value()})", shown_now)
        finally:
            session.ask(lambda: client.write_setting(number, was))
            ok("and back", until(lambda: shown_value() == before) and client.setting(number) == was)
        ok("nothing unsaved by it", not client.current().edited)
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory() as data:
        try:
            run(usb_transport(), Files(Path(sys.argv[1]), Path(data)), sys.argv[2] if len(sys.argv) == 3 else "")
        except Failed as error:
            sys.exit(f"stopped: {error}")
