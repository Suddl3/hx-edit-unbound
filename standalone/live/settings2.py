"""Tempo per snapshot, Tempo Select, one Global EQ value and settings that the settings page does not have, on the real Floor.

    python settings2.py HX_EDIT_FOLDER

Without unsaved changes. The tempo is the edit buffer's. WRITES STORAGE: Tempo Select, the Global EQ's Low Gain and the settings in
OTHERS, each to another value and back at once; at the end every setting is compared with the start, and the preset is loaded again.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from desk import Desk, Failed, ok                           # noqa: E402  (first: it finds hxhost)
from hxhost.area_edit import EditArea                       # noqa: E402
from hxhost.area_geq import GeqArea                         # noqa: E402
from hxhost.area_tempo import GLOBAL, TEMPO_SELECT, TempoArea  # noqa: E402
from hxhost.preset import Preset                            # noqa: E402

LOW_GAIN, WAIT = 192, 6                                     # WAIT: seconds the Floor saves its settings after a change
OTHERS = {22: 40, 24: 40, 30: 1, 86: 441.0, 87: True, 88: 1, 89: 1, 90: 1, 91: 1, 92: 1, 93: 1, 133: 1, 134: 1}
NAMES = {22: "main brightness", 24: "scribble contrast", 30: "guitar input impedance", 86: "tuner reference", 87: "tuner offsets",
         **{88 + n: f"tuner offset {n + 1}" for n in range(6)}, 133: "tuner trails", 134: "preset pad"}


def run(transport, files):
    desk = Desk(transport, files, [EditArea(), TempoArea(), GeqArea()])
    client, bad = desk.client, 0
    floor = lambda: Preset.decode(client.read_edit_buffer())
    try:
        desk.start()
        before, place = client.all_settings(), desk.session.view.place
        was = client.setting(TEMPO_SELECT)

        def select(to):
            desk.ask("tempoSelect", to)
            desk.ask("chosen", {"kind": "answer", "id": f"tempoSelect:{to}", "button": 0})
            return client.setting(TEMPO_SELECT) == to
        try:
            for to in [n for n in (0, 1, GLOBAL) if n != was] + [was]:
                bad += not ok(f"Tempo Select {to}", client.setting(TEMPO_SELECT) == to or select(to))
                if to == 0:
                    one = floor().tempo
                    client.select_snapshot(1)
                    time.sleep(1)
                    desk.rest()
                    desk.ask("tempo", one + 7)
                    two = floor().tempo
                    client.select_snapshot(0)
                    time.sleep(1)
                    desk.rest()
                    bad += not ok(f"per snapshot: {two} in the second, {floor().tempo} in the first", abs(two - one - 7) < .01 and abs(floor().tempo - one) < .01)
                if to == GLOBAL:
                    had = floor().tempo
                    desk.ask("tempo", had + 3)
                    bad += not ok("Global: the tempo is refused here", abs(floor().tempo - had) < .01)
        finally:
            if client.setting(TEMPO_SELECT) != was:
                client.write_setting(TEMPO_SELECT, was)
        desk.ask("geq", {"what": "read"})
        had = client.setting(LOW_GAIN)
        try:
            to = had + 1 if had < 11 else had - 1
            desk.ask("geq", {"what": "set", "id": LOW_GAIN, "value": to})
            bad += not ok(f"Global EQ, low gain {had} to {to}", abs(client.setting(LOW_GAIN) - to) < 1e-4)
        finally:
            client.write_setting(LOW_GAIN, had)
        for number, to in OTHERS.items():
            had = client.setting(number)
            try:
                to = to if to != had else type(had)(had - 1) if type(had) is not bool else not had
                client.write_setting(number, to)
                got = client.setting(number)
                bad += not ok(f"{NAMES[number]} ({number}): {had} to {to}, the Floor has {got}", got == to and type(got) is type(had))
            except Exception as error:
                bad += not ok(f"{NAMES[number]} ({number}): {error}", False)
            finally:
                if client.setting(number) != had:
                    client.write_setting(number, had)
        time.sleep(WAIT)
        for number in ((place.number + 1) % 128, place.number):
            desk.session.ask(lambda to=number: desk.session.load(place.setlist, to))
            time.sleep(WAIT)
            desk.rest()
        now = client.all_settings()
        differ = [(g, n, before[g][n], now[g].get(n)) for g in before for n in before[g] if now[g].get(n) != before[g][n]]
        bad += not ok(f"every setting as before {differ or ''}", not differ)
        bad += not ok("the preset is loaded, not edited", desk.session.view.place == place and not client.current().edited)
        print(f"{bad} FAILED" if bad else "all ok")
        return bad
    finally:
        desk.session.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    from hxhost.main import Files
    from hxhost.floorusb import usb_transport
    with tempfile.TemporaryDirectory(prefix="hxu-settings-", ignore_cleanup_errors=True) as data:
        try:
            sys.exit(1 if run(usb_transport(), Files(Path(sys.argv[1]), Path(data))) else 0)
        except Failed as error:
            sys.exit(f"stopped: {error}")
