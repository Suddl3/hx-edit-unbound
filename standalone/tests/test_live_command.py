"""The command page's scripts of live/, on FakeFloor."""
import pytest
from fakefloor import FAST
from fakefloor.command import with_command_center
from fakefloor.floor import StoredPreset
from hxhost.client import FloorClient
from hxhost.preset import Preset, node_of
from made_models import blobs
from made_up import floor
from test_live_edits import script

SAFE = ('ok ', 'FAIL')


def fake():
    made = with_command_center(floor(blobs()))
    made.relabel_after = 0.02
    return made


def test_the_read_script_writes_nothing(capsys):
    made = fake()
    before = made.buffer
    script('command_read').run(made.transport(FAST))
    out = capsys.readouterr().out
    assert 'source 40: refused' in out and 'Global EQ: on' in out and 'FAIL' not in out, out
    assert made.buffer == before and not made.edited


def test_the_ranges_script_leaves_the_preset_as_it_was(capsys):
    made = fake()
    before, stored = made.buffer, dict(made.presets)
    ranges = script('command_ranges')
    ranges.TOP, ranges.MOST, ranges.WAIT = 3, 20, 0.2                                     # (the real ones take half a minute here)
    ranges.run(made.transport(FAST))
    out = capsys.readouterr().out
    assert 'loaded again, as it was' in out and 'FAIL loaded' not in out
    assert 'RANGES rows:' in out and 'MIDI CC CC: -1 .. 20' in out       # (the made-up Floor takes anything: no row)
    assert made.buffer == before and made.presets == stored


def test_a_preset_that_loads_as_another_is_told_with_where_and_what_is_stored(capsys):
    made = fake()
    ranges = script('command_ranges')
    ranges.WAIT = 0.05
    client = FloorClient(made.transport(FAST))
    client.connect()
    try:
        other = with_command_center(floor(blobs())).presets[0, 1].blob
        ranges.loaded_again(client, 0, 0, other)
    finally:
        client.close()
    out = capsys.readouterr().out
    assert 'FAIL loaded again' in out and 'differs in: [(' in out and 'ok   ' in out and 'is what is stored' in out


def test_the_edits_script_is_all_ok_and_puts_everything_back(capsys):
    made = fake()
    free = Preset.decode(made.buffer).replace((3, 8), node_of([None] * 13)).encode()            # (every switch free)
    made.buffer = free
    made.presets[0, 0] = StoredPreset(made.presets[0, 0].name, free)
    stored, settings = dict(made.presets), dict(made.settings)
    edits = script('command_edits')
    edits.PAUSE, edits.RELOAD = 0.03, 0.2
    edits.run(made.transport(FAST), geq=True)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') >= 15, out
    assert made.presets == stored and made.settings == pytest.approx(settings) and not made.edited
    assert out.count('ok   setting ') == 13 and 'ok   Global EQ as it was' in out


def test_the_eq_is_put_back_after_a_failure(capsys):
    made = fake()
    client = FloorClient(made.transport(FAST))
    client.connect()
    edits, settings, asked = script('command_edits'), dict(made.settings), []

    def ask(name, value):
        asked.append(value)
        if value['what'] == 'set':
            client.write_setting(value['id'], value['value'])
            if value['id'] == 194:
                raise RuntimeError('cut')
    try:
        with pytest.raises(RuntimeError):
            edits._geq(client, ask, lambda: None)
    finally:
        client.close()
    assert len(asked) == 6 and made.settings == pytest.approx(settings)
    assert 'ok   Global EQ as it was' in capsys.readouterr().out
