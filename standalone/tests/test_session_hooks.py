"""What the session does for the settings, looks and metronome: tempo, its hooks, steps of this PC, the firmware."""
import pytest
from hxhost import edits
from hxhost.client import FloorClient
from hxhost.journal import OwnStep
from hxhost.preset import Preset
from hxhost.protocol import Ed, K
from hxhost.session import Session
from made_up import floor
from test_session import PACE, Rig, rig  # noqa: F401  (a fixture)


def tempos(rig):
    return [p[K.VALUE] for p in rig.sent(Ed.WRITE_SETTING) if p[K.SETTING] == 16]


def test_the_tempo_is_one_small_command_undone_and_redone(rig):
    rig.do('set_tempo', 97.5)
    rig.rest()
    assert rig.view.preset.tempo == 97.5 and rig.view.changed and rig.view.undo.at == 1
    rig.do('undo')
    rig.rest()
    assert rig.view.preset.tempo == 120.0 and rig.view.undo.at == 0
    rig.do('redo')
    rig.rest()
    assert tempos(rig) == [97.5, 120.0, 97.5] and not rig.sent(Ed.WRITE_BUFFER)
    assert Preset.decode(rig.fake.buffer).tempo == 97.5 and rig.said == []


@pytest.mark.parametrize('bad', [19.9, 240.1, float('nan'), True, '120', None])
def test_a_tempo_the_floor_has_not_is_refused(rig, bad):
    with pytest.raises(edits.EditError):
        edits.set_tempo(rig.view.preset, bad)


def test_a_tempo_tapped_at_the_unit_is_a_step(rig):
    rig.fake.foot_setting(16, 88.0)
    rig.until(lambda v: v.preset.tempo == 88.0 and v.undo.at == 1)


def test_the_hooks_tell_of_loads_saves_and_notices(rig):
    told, seen = [], []
    rig.session.hooks.loaded.append(lambda: told.append(('loaded', rig.session.view.place.number)))
    rig.session.hooks.saved.append(lambda before, after: told.append(('saved', before.number, after.number, after.name)))
    rig.session.hooks.notice.append(seen.append)
    rig.do('set_bypass', 1, False)
    rig.rest()
    rig.client.store_edit_buffer(0, 0, 'First')
    rig.until(lambda v: v.undo.saves == 1)
    rig.do('load', 0, 1)
    rig.until(lambda v: v.place.number == 1)
    rig.client.store_edit_buffer(0, 5, 'Copy')
    rig.until(lambda v: v.place.number == 5)
    assert told == [('saved', 0, 0, 'First'), ('loaded', 1), ('saved', 1, 5, 'Copy')] and seen


def test_a_hook_that_fails_holds_nothing_up(rig):
    rig.session.hooks.loaded.append(lambda: 1 / 0)
    rig.do('load', 0, 1)
    rig.until(lambda v: v.place.number == 1)
    rig.rest()


def test_a_step_of_this_pc(rig):
    done = []
    rig.do('add_step', OwnStep(lambda: done.append('back'), lambda: done.append('forth')))
    rig.until(lambda v: v.undo.at == 1 and v.undo.can_undo)
    rig.do('undo')
    rig.until(lambda v: v.undo.at == 0 and v.undo.can_redo)
    rig.do('redo')
    rig.until(lambda v: v.undo.at == 1)
    assert done == ['back', 'forth'] and not rig.sent(Ed.WRITE_BUFFER, Ed.SET_VALUE)


def test_reading_again_is_no_step(rig):
    rig.fake.buffer = edits.set_bypass(rig.view.preset, 1, False).do(rig.view.preset).encode()
    rig.do('read_again')
    rig.until(lambda v: not v.preset.block(1).enabled)
    assert rig.view.undo.at == 0


def test_the_firmware_is_asked_at_each_connection():
    fake, asked, views = floor(), [], []

    def ask():
        asked.append(fake.link)
        return f'firmware {len(asked)}'
    session = Session(FloorClient(fake.transport()), views.append, lambda _: None, PACE, ask_firmware=ask)
    session.start()
    try:
        rig = type('R', (), {'views': views, 'said': [], 'view': property(lambda s: views[-1])})()
        Rig.until(rig, lambda v: v.connected and v.firmware == 'firmware 1')
        fake.lose_link()
        Rig.until(rig, lambda v: v.connected and v.firmware == 'firmware 2')
    finally:
        session.close()


def test_the_preset_is_there_though_the_firmware_is_not_understood():
    views, said = [], []
    session = Session(FloorClient(floor().transport()), views.append, said.append, PACE, ask_firmware=lambda: 1 / 0)
    session.start()
    try:
        rig = type('R', (), {'views': views, 'said': said, 'view': property(lambda s: views[-1])})()
        Rig.until(rig, lambda v: v.connected and v.preset is not None and v.firmware is None)
        assert said == []
    finally:
        session.close()
