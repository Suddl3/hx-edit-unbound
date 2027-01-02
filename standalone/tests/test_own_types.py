"""A NAM block plays its own type only on a Floor whose firmware has that rule (floor_firmware.own_types): who plays a store
number (hxhost/players.py), what the link's answer says, and what is kept of it. Every other Floor as before."""
import threading
from types import SimpleNamespace

import editor_doubles as e  # first: it keeps the editor's modules away from the user's folder
import preset_samples as samples
import pytest
from fakefloor import FAST, FakeFloor
from hxhost.editor import module
from hxhost.lastfloor import LastFloor
from hxhost.players import Players
from hxhost.preset import Preset
from hxhost.toollink import read_floor

LITE, LITE16, LITE14, PEDAL = 380, 516, 572, 768
TYPES = (0xF2, 63, 4, 1, 0x80, 0, 1, 0, 'Version Knob\nTypes', ('In Capture', 'All'))


def firmware(own):
    facts = module('floor_firmware')
    store = facts.FloorStore(fmt=2, n=128, lo=1, hi=128, layout=1, vmap=2, put_max=480, kinds=(1, 2, 3), versions=1)
    return facts.FloorFirmware(full=True, engine=True, source='floor', pedal=True, lite16=True, lite14=True, store=store, own_types=own)


def preset(**places):
    """places: p<grid place>=(model, number); the second path's begin at 20."""
    parts = samples.sections()
    for dsp in (0, 1):
        held = {int(at[1:]) % 20: samples.block(model, number, 0.5) for at, (model, number) in places.items() if int(at[1:]) // 20 == dsp}
        parts[dsp][22] = samples.chain(held)[22]
    parts[3][8], parts[4] = [None] * 13, [None] * 20
    for snapshot in parts[10][10]:
        snapshot[2] = [[False, 64, None]] * 64
    return samples.blob(parts)


def users(variant, own, loaded, *stored):
    """(in the loaded preset, the stored presets) that play `variant` at number 5."""
    view = SimpleNamespace(connected=True, preset=Preset.decode(loaded), place=SimpleNamespace(setlist=0, number=99), changed=False)
    presets = [SimpleNamespace(setlist=0, number=n, name=f'P{n}', blob=blob) for n, blob in enumerate(stored)]
    players = Players(lambda: view, lambda: firmware(own), SimpleNamespace(get=lambda _: None), lambda *_: presets, lambda: 0)
    players.read(None, threading.Event())
    found = players.users(5, variant)
    assert found['state'] == 'known'
    return found['beside'], [label.split()[-1] for label in found['presets']]


A2 = preset(p1=(LITE, 5))
NONE = preset(p1=(LITE, 9))


def test_a_heavier_block_is_no_player_of_a_lighter_version():
    l16 = preset(p1=(LITE16, 5))
    assert users('light16', True, A2, A2, l16) == (0, ['P1'])
    assert users('original', True, A2, A2, l16) == (1, ['P0'])
    assert users('light14', True, l16, A2, l16) == (0, [])
    assert users('light16', False, A2, A2, l16) == (1, ['P0', 'P1'])


@pytest.mark.parametrize('beside, plays', [((LITE14, 7), True), ((LITE16, 7), True), ((LITE, 7), False), ((PEDAL, 7), False)])
def test_several_lite_types_on_one_path_may_play_a_lighter_one(beside, plays):
    one_path, two_paths = preset(p1=(LITE, 5), p2=beside), preset(p1=(LITE, 5), p21=beside)
    assert users('light16', True, one_path, one_path, two_paths) == (int(plays), ['P0'] if plays else [])
    assert users('light16', True, two_paths) == (0, [])


def test_the_own_type_is_asked_about_whatever_is_beside_it():
    both = preset(p1=(LITE, 5), p2=(LITE14, 7))
    assert users('original', True, both, both, NONE) == (1, ['P0'])
    assert users('pedal', True, NONE, preset(p1=(PEDAL, 5))) == (0, ['P0'])


def test_presets_are_looked_through_again_for_another_rule():
    rule = [False]
    view = SimpleNamespace(connected=True, preset=Preset.decode(NONE), place=SimpleNamespace(setlist=0, number=99), changed=False)
    stored = [SimpleNamespace(setlist=0, number=0, name='P0', blob=A2)]
    players = Players(lambda: view, lambda: firmware(rule[0]), SimpleNamespace(get=lambda _: None), lambda *_: stored, lambda: 0)
    players.read(None, threading.Event())
    assert len(players.users(5, 'light16')['presets']) == 1
    rule[0] = True
    assert players.users(5, 'light16')['presets'] == []


@pytest.mark.parametrize('more, own', [((TYPES,), True), ((), False)])
def test_the_links_answer_says_the_rule(more, own):
    floor = FakeFloor()
    e.with_identity(floor, more=more)
    transport = floor.transport(FAST)
    transport.connect()
    try:
        assert read_floor(transport).own_types is own
    finally:
        transport.close()


def test_what_is_kept_of_the_last_floor_has_it(tmp_path):
    LastFloor(tmp_path).keep(firmware(True), None)
    assert LastFloor(tmp_path).read()[0].own_types is True
