"""live/settings1.py against the FakeFloor: every step runs, and everything is as before."""
import importlib.util
from pathlib import Path

from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST
from hxhost.catalog import Catalog
from hxhost.choices import Choices
from hxhost.floorfacts import FloorFacts
from made_up import floor
from settings_rig import LookStandIn, unbound

spec = importlib.util.spec_from_file_location('settings1', Path(__file__).parents[1] / 'live' / 'settings1.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class Shown(LookStandIn):
    def __init__(self, folder):
        self.choices = Choices(folder)
        super().__init__(self.choices)
        self.models = Catalog({}, [], {})                       # (it knows no block: no load to show)

    def state(self, view):
        more = {'tempo': view.preset.tempo, 'loads': view.undo.loads, 'changed': view.changed} if view.connected else {}
        return {**super().state(view), **more}


def test_every_step_runs_and_all_is_put_back(tmp_path):
    fake, said = floor(), []
    settings = unbound(fake)
    before, transport = dict(settings.values), fake.transport(FAST)
    assert script.run(transport, Shown(tmp_path), FloorFacts(transport), said.append) == 0, said
    assert said[-1] == 'all ok' and not any('SKIPPED' in line for line in said)
    assert {n: v for n, v in settings.values.items() if n != 238} == {n: v for n, v in before.items() if n != 238}


def test_unsaved_changes_are_left_alone(tmp_path):
    fake, said = floor(), []
    settings = unbound(fake)
    fake.foot_setting(16, 99.0)
    transport = fake.transport(FAST)
    assert script.run(transport, Shown(tmp_path), FloorFacts(transport), said.append) == 1
    assert 'unsaved changes' in said[0] and settings.words() == [] and all(c != 25 for c, _, _ in settings.sent)
