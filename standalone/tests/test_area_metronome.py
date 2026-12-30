"""The metronome tile and the tempo through the host."""
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from floor_metronome import code, values
from hxhost.preset import Preset
from hxhost.protocol import Ed
from settings_rig import Unbound


@pytest.fixture
def host(tmp_path):
    host = Unbound(tmp_path)
    host.until(lambda: (host.last('metronome') or {}).get('state') == 'read')
    yield host
    host.end()


def change(host, to):
    host.ask('metronome', {'epoch': host.last('metronome')['epoch'], 'to': to})
    host.until(lambda: host.last('metronome')['own'] == values(to) and not host.last('metronome')['busy'])


def test_the_loaded_presets_own_values(host):
    assert host.last('metronome')['own'] == values(12) and host.writes() == []
    host.tell(type='ready', page='focus')
    host.until(lambda: host.last('metronome', page='focus'))


def test_a_change_reaches_the_preset_and_marks_it_until_a_save(host):
    before = [c for _, c, _ in host.fake.requests].count(Ed.READ_BUFFER)
    change(host, code(5, True))
    host.until(lambda: host.state().get('metronomeUnsaved') and host.state()['changed'])
    assert host.settings.words() == [code(5, True)]
    host.until(lambda: [c for _, c, _ in host.fake.requests].count(Ed.READ_BUFFER) > before)       # (it holds the change)
    assert host.state()['undoAt'] == 0
    host.areas[1].session.ask(lambda: host.areas[1].session._client.store_edit_buffer(0, 0, 'First'))
    host.until(lambda: not host.state().get('metronomeUnsaved'))


def test_another_preset_has_its_own_and_no_mark(host):
    change(host, 4)
    host.until(lambda: host.state().get('metronomeUnsaved'))
    host.ask('preset', 'next')
    host.until(lambda: host.state()['preset']['number'] == 1 and not host.state().get('metronomeUnsaved'))
    host.until(lambda: host.last('metronome')['state'] == 'read' and host.last('metronome')['own'] is None)
    old = host.last('metronome')['epoch'] - 1
    host.ask('metronome', {'epoch': old, 'to': 9})
    change(host, 3)
    assert [word & 0xff for word in host.settings.words()] == [4, 3]


def test_a_whole_buffer_written_does_not_take_the_tile_away(host):
    session = host.areas[1].session
    session.ask(lambda: session._client.write_edit_buffer(session._client.read_edit_buffer()))
    host.until(lambda: any(c == Ed.WRITE_BUFFER for _, c, _ in host.fake.requests))
    host.settings.count += 1                                # (the Floor counts it as a load)
    epoch = host.last('metronome')['epoch']
    host.ask('metronomeView', {'do': 'open'})
    host.until(lambda: host.last('metronome')['epoch'] > epoch and host.last('metronome')['state'] == 'read')
    change(host, 6)


def test_a_new_connection_has_a_new_tile(host):
    told = len(host.posts('metronome'))
    host.fake.lose_link()
    host.until(lambda: any(post['metronome'] is None for post in host.posts('metronome')[told:]))     # (the old tile is gone)
    host.until(lambda: (host.last('metronome') or {}).get('state') == 'read' and host.areas[1].session.view.connected)
    change(host, 8)


def test_the_tempo_goes_to_the_preset_not_to_the_settings(host):
    host.until(lambda: host.state().get('canSetTempo') is True)
    host.ask('tempo', 101.5)
    host.until(lambda: Preset.decode(host.fake.buffer).tempo == 101.5 and host.state()['undoAt'] == 1)
    host.ask('undo')
    host.until(lambda: Preset.decode(host.fake.buffer).tempo == 120.0)
    assert '"16"' not in (host.choices.folder / 'floor-settings.json').read_text(encoding='utf-8')
    host.ask('tempo', 'fast')
    host.until(host.notices)
    assert [s for s, _ in host.writes()] == [16, 16]


def test_where_the_tempo_is_kept_is_asked_then_written_and_read_back(host):
    host.until(lambda: host.state().get('tempoSelect') == 1)
    asks = lambda: [line for line in host.out.lines if line['type'] == 'ask']
    host.ask('tempoSelect', 1)                                          # (it is that already)
    host.ask('tempoSelect', 7)
    host.ask('tempoSelect', 0)
    asked = host.until(asks)
    assert len(asked) == 1 and asked[0]['id'] == 'tempoSelect:0' and host.writes() == []
    host.ask('chosen', {'kind': 'answer', 'id': 'tempoSelect:0', 'button': 1})
    host.ask('chosen', {'kind': 'answer', 'id': 'tempoSelect:0', 'button': 0})
    host.until(lambda: host.state()['tempoSelect'] == 0)
    assert host.writes() == [(14, 0)] and host.state()['undoAt'] == 0 and host.state()['canSetTempo'] is True


def test_one_tempo_for_every_preset_is_shown_and_not_set_here(tmp_path):
    host = Unbound(tmp_path, values={14: 2, 15: 87.0})
    try:
        host.until(lambda: host.state().get('tempoSelect') == 2)
        assert host.state()['tempo'] == 87.0 and host.state()['canSetTempo'] is False
        host.ask('tempo', 101.5)
        host.until(host.notices)
        assert host.writes() == [] and 'Global' in host.notices()[-1]
    finally:
        host.end()
