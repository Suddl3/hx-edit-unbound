"""A cab's value that snapshots hold, on a real Floor, in the edit buffer only: nothing is stored, and the preset is loaded again.

    python cab1.py HX_EDIT_FOLDER [--fake BACKUP_FOLDER]

A cab's value of the loaded preset (it must have an amp with a cab, and nothing unsaved) gets the snapshots as its controller and
is changed in the first one. After the second snapshot and back it must be the changed one."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost import edits, edits_assign                      # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.protocol import Source                          # noqa: E402


def run(transport, shown) -> None:
    desk = Desk(transport, shown, [])
    desk.start()
    session, client = desk.session, desk.client
    ok("the first snapshot is chosen", session.view.preset.current_snapshot == 0, stop=True)
    home, before = session.view.place, client.read_edit_buffer()

    def held():
        return Preset.decode(client.read_edit_buffer()).block(grid).cab_values[param]

    def do(what):
        session.ask(what)
        desk.rest()
    try:
        preset = session.view.preset
        grid, param = next(((b.grid, n) for b in preset.blocks() for n, v in enumerate(b.cab_values or ())
                            if isinstance(v, float) and 0.0 <= v <= 1.0), (None, None))
        ok("a cab with such a value", grid is not None, stop=True)
        old = held()
        new = 0.75 if old < 0.5 else 0.25
        do(lambda: session.edit(edits_assign.set_controller(session.view.preset, grid, param, Source.SNAPSHOTS, 0.0, 1.0, half=1)))
        ok("the snapshots hold it", any((c.grid, c.param, c.half) == (grid, param, 1) for c in Preset.decode(client.read_edit_buffer()).controllers()), stop=True)
        do(lambda: session.edit(edits.set_value(session.view.preset, grid, param, new, half=1)))
        ok("changed on the Floor", abs(held() - new) < 1e-6)
        desk.ask("snapshot", 1)
        ok(f"the second snapshot has the old one ({held():.3f})", abs(held() - old) < 1e-6)
        desk.ask("snapshot", 0)
        ok(f"the first has the changed one ({held():.3f})", abs(held() - new) < 1e-6)
    finally:
        desk.load(home)
        desk.rest()
        after = Preset.decode(client.read_edit_buffer())
        ok("the preset is as before, nothing unsaved", after == Preset.decode(before) and not client.current().edited)


def main() -> None:
    from hxhost.main import Files, _transport
    folder = Path(tempfile.mkdtemp(prefix="hxu-cab-"))
    fake = Path(sys.argv[3]) if sys.argv[2:3] == ["--fake"] else None
    transport = _transport(fake)
    try:
        run(transport, Files(Path(sys.argv[1]), folder))
    finally:
        transport.close()


if __name__ == "__main__":
    try:
        main()
    except Failed:
        sys.exit(1)
