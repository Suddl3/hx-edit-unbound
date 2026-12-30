"""Save and rename on FakeFloor: they store the right thing at the right place, or nothing."""
import pytest
from fakefloor.floor import StoredPreset
from hxhost.area_save import SaveArea
from hxhost.preset import Preset
from hxhost.protocol import Ed, Lib
from made_up import floor
from test_pages import App
from test_session import Rig


@pytest.fixture
def rig():
    rig = Rig(floor())
    yield rig
    rig.session.close()


def seen(rig):
    v = rig.view
    return v.place.setlist, v.place.number, v.undo.loads


def test_save_stores_the_buffer_under_the_same_name(rig):
    others = {k: v for k, v in rig.fake.presets.items() if k != (0, 0)}
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    rig.do('save', seen(rig))
    rig.until(lambda v: v.undo.saves == 1)
    rig.rest()
    undo, stored = rig.view.undo, rig.fake.presets[0, 0]
    assert stored == StoredPreset('First', rig.fake.buffer) and Preset.decode(stored.blob).block(1).values[1] == 0.75
    assert (undo.saved_key, undo.saved_at, undo.at, undo.saves) == ('0:0', 1, 1, 1) and not rig.view.changed and undo.can_undo
    assert {k: v for k, v in rig.fake.presets.items() if k != (0, 0)} == others and not rig.said
    rig.do('undo')
    rig.rest()
    assert rig.value(1, 1) == 0.5 and rig.view.changed and rig.view.undo.at == 0


def test_a_foot_on_another_preset_before_the_save_is_known(rig):
    before = dict(rig.fake.presets)
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    at = seen(rig)

    def job():                                          # the notice is behind this job in the queue
        rig.fake.foot_preset(0, 1)
        rig.session.save(at)
    rig.session.ask(job)
    rig.until(lambda v: v.place.number == 1)
    rig.rest()
    assert rig.fake.presets == before and not rig.sent(Ed.STORE_BUFFER) and 'Not saved' in rig.said[-1]


def test_a_save_asked_on_the_preset_before(rig):
    before, at = dict(rig.fake.presets), seen(rig)
    rig.do('load', 0, 1)
    rig.do('save', at)
    rig.rest()
    assert rig.view.place.number == 1 and rig.fake.presets == before and 'Not saved' in rig.said[-1]


def test_the_floor_changing_at_the_very_moment_of_the_store(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    real = rig.client._editor

    def late(cmd, params=None):                         # (the last look has seen the first preset)
        if cmd == Ed.STORE_BUFFER:
            rig.fake.foot_preset(0, 1)
        return real(cmd, params)
    rig.client._editor = late
    rig.do('save', seen(rig))
    rig.until(lambda v: rig.said)
    rig.rest()
    rig.client._editor = real
    assert 'Undo brings that back' in rig.said[-1] and rig.view.undo.saves == 0
    rig.do('undo')
    rig.rest()
    rig.do('save', seen(rig))
    rig.until(lambda v: v.undo.saves == 1)
    assert Preset.decode(rig.fake.presets[0, 0].blob).block(1).values[1] == 0.75


@pytest.mark.parametrize('grid, half', [(1, 0), (5, 1)])   # a small command; a value that only a whole buffer changes
def test_a_save_in_a_drag_and_the_mark_after_it(rig, grid, half):
    def value(blob):
        block = Preset.decode(blob).block(grid)
        return (block.cab_values if half else block.values)[1]
    rig.do('set_value', grid, 1, 0.625, 'begin', half)
    rig.do('set_value', grid, 1, 0.75, 'move', half)
    rig.do('save', seen(rig))
    rig.do('set_value', grid, 1, 0.875, 'end', half)
    rig.until(lambda v: v.undo.saves == 1)
    rig.rest()
    assert value(rig.fake.presets[0, 0].blob) == (0.75 if grid == 1 else 0.5) and value(rig.fake.buffer) == 0.875
    assert rig.view.undo.at == rig.view.undo.saved_at + 1 and rig.view.changed


def test_a_save_after_a_written_buffer_has_the_floors_labels(rig):
    rig.do('set_value', 5, 1, 0.25, 'single', 1)
    rig.do('save', seen(rig))
    rig.until(lambda v: v.undo.saves == 1)
    rig.rest()
    assert rig.fake.presets[0, 0].blob == rig.fake.buffer and b'Gear 10' in rig.fake.buffer


@pytest.mark.parametrize('how', ['refuse', 'never_answer'])
def test_a_store_that_fails_is_not_called_saved(rig, how):
    if how == 'never_answer':
        rig.fake.serve(6, Ed.STORE_BUFFER, lambda p: None)
    getattr(rig.fake, how)(Ed.STORE_BUFFER)
    before = dict(rig.fake.presets)
    rig.do('set_value', 1, 1, 0.75)
    rig.do('save', seen(rig))
    rig.until(lambda v: rig.said, 8)
    rig.rest()
    assert rig.view.undo.saves == 0 and rig.view.changed and rig.fake.presets == before


def test_a_save_at_the_unit_still_counts(rig):
    rig.do('save', seen(rig))
    rig.until(lambda v: v.undo.saves == 1)
    rig.rest()
    rig.fake._reply = None
    rig.fake._store({0x6B: 0, 0x6C: 0, 0x6D: b'First\0'})
    rig.until(lambda v: v.undo.saves == 2)


@pytest.fixture
def app(monkeypatch):
    from hxhost import main
    real = main.serve
    monkeypatch.setattr(main, 'serve', lambda *a: real(*a, areas=[SaveArea()]))
    app = App()
    app.tell(type='ready', page='workbench')
    app.until(lambda s: s['preset'])
    yield app
    app.end()


def rename(name='New Name', number=0):
    return {'what': 'preset', 'setlist': 0, 'number': number, 'name': name}


def test_the_page_saves_and_renames(app):
    app.ask('set', {'dsp': 0, 'id': 'block0', 'key': 'p1', 'value': 0.75, 'phase': 'single'})
    app.ask('save')
    app.until(lambda s: s['presetRenameReady'] and s['undoAt'] == 1)
    app.ask('rename', rename())
    s = app.until(lambda s: s['presetRename'] and s['presetRename']['state'] == 'ok')
    assert s['preset']['name'] == s['presets'][0] == 'New Name'
    assert app.fake.presets[0, 0] == StoredPreset('New Name', app.fake.buffer)


def test_a_rename_that_fails_reaches_the_page(app):
    app.fake.refuse(Lib.RENAME_PRESET)
    app.ask('rename', rename())
    s = app.until(lambda s: s['presetRename'] and s['presetRename']['state'] == 'failed')
    assert s['preset']['name'] == 'First' and app.fake.presets[0, 0].name == 'First'


def test_only_the_loaded_preset_is_renamed(app):
    app.ask('rename', rename(number=1))
    app.ask('rename', rename('A name that is too long'))
    app.ask('rename', {'what': 'snapshot', 'index': 0, 'name': 'X'})
    app.ask('snapshot', 1)
    app.until(lambda s: s['snapshot'] == 1)
    assert Lib.RENAME_PRESET not in {c for s, c, _ in app.fake.requests if s == 2}


def test_a_typed_name_counts_as_unsaved_and_goes_with_the_next_save(app):
    stored = dict(app.fake.presets)
    app.ask('presetName', rename())
    s = app.until(lambda s: s['pendingName'] == 'New Name' and s.get('unsaved') is True)
    assert s['preset']['name'] == 'First' and app.fake.presets == stored
    app.ask('save', page='focus')                       # (from any page)
    s = app.until(lambda s: s['pendingName'] is None and not s.get('unsaved'))
    assert s['preset']['name'] == s['presets'][0] == 'New Name' == app.fake.presets[0, 0].name
    assert {k: v for k, v in app.fake.presets.items() if k != (0, 0)} == {k: v for k, v in stored.items() if k != (0, 0)}


def test_the_stored_name_typed_again_takes_the_new_one_back(app):
    for name, waits in (('New Name', 'New Name'), ('First', None)):
        app.ask('presetName', rename(name))
        app.until(lambda s: s['pendingName'] == waits and bool(s.get('unsaved')) is bool(waits))


def test_a_save_and_a_load_asked_on_the_preset_before_do_nothing(app):
    stored, loads = dict(app.fake.presets), app.until(lambda s: s['preset'])['loads']
    told = lambda words: app.until(lambda s: app.posts('notice')[-1:] == [{'type': 'notice', 'text': words}])    # noqa: E731
    app.fake.foot_preset(0, 1)
    app.until(lambda s: s['preset']['number'] == 1)
    app.fake.foot_value(1, 1, 0.75)
    now = app.until(lambda s: s['unsaved'])['loads']
    app.ask('save', {'loads': loads})                   # (the page had not heard of the other preset yet)
    told('Not saved: another preset was loaded meanwhile.')
    app.ask('preset', {'to': 'next', 'loads': loads})
    told('The preset was not loaded: another one was loaded on the Floor meanwhile.')
    assert app.fake.presets == stored and app.fake.preset == 1 and app.fake.edited
    app.ask('save', {'loads': now})
    app.until(lambda s: not s['unsaved'])
    app.ask('preset', {'to': 'previous', 'loads': now})
    app.until(lambda s: s['preset']['number'] == 0)
    assert [k for k in stored if app.fake.presets[k] != stored[k]] == [(0, 1)]


def test_a_name_given_at_the_unit_is_newer_than_the_typed_one(app):
    app.ask('presetName', rename())
    app.until(lambda s: s['pendingName'])
    app.fake._reply = None
    app.fake._store({0x6B: 0, 0x6C: 0, 0x6D: b'First\0'})
    app.until(lambda s: s['saves'] == 1)
    assert app.posts('state')[-1]['state']['pendingName'] == 'New Name'       # (the preset was saved, the name not yet)
    app.fake._store({0x6B: 0, 0x6C: 0, 0x6D: b'By Foot\0'})
    app.until(lambda s: s['pendingName'] is None and s['preset']['name'] == 'By Foot')


def test_a_typed_name_is_told_while_the_floor_is_away(app):
    app.ask('presetName', rename())
    app.until(lambda s: s['pendingName'])
    app.fake.lose_link(away=0.3)
    app.until(lambda s: s['preset'] is None and s['pendingName'] == 'New Name')
    app.until(lambda s: s['preset'] and s['pendingName'] == 'New Name')


def test_a_save_that_was_stored_but_never_answered_has_the_typed_name(app):
    app.ask('presetName', rename())
    app.until(lambda s: s['pendingName'])
    app.fake.never_answer(Ed.STORE_BUFFER)
    app.ask('save')
    app.until(lambda s: s['pendingName'] is None and not s['unsaved'], 12)
    assert app.fake.presets[0, 0].name == 'New Name'


def test_a_typed_name_goes_with_its_preset(app):
    app.ask('presetName', rename(number=1))             # (not the loaded one)
    app.ask('presetName', rename())
    assert app.until(lambda s: s['pendingName'])['pendingName'] == 'New Name'
    for number in (1, 0):
        app.ask('preset', number)
        app.until(lambda s: s['preset'] and s['preset']['number'] == number and s['pendingName'] is None and not s.get('unsaved'))
    assert app.fake.presets[0, 0].name == 'First'
