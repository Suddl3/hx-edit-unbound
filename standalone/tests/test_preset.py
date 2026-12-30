import pytest

from hxhost import preset as P
import preset_samples as S
from proven import check_what_is_proven
import real_data

SHARDS = 8


def first_difference(a, b):
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def test_sample_goes_through_unchanged():
    data = S.blob()
    assert P.Preset.decode(data).encode() == data


def test_a_section_of_raw_bytes_and_unknown_sections_stay():
    parts = {**S.sections(), 13: S.METRONOME, 14: [1, {9: 'x'}]}
    data = S.blob(parts)
    preset = P.Preset.decode(data)
    assert preset.encode() == data
    assert preset.metronome[:4] == b'HXUM' and len(preset.metronome) == 24


def test_without_the_ir_section():
    parts = S.sections()
    del parts[12]
    data = S.blob(parts)
    assert P.Preset.decode(data).encode() == data


def test_an_odd_table_is_kept_until_something_changes():
    data = bytearray(S.blob())
    data[13 + 44] ^= 1
    preset = P.Preset.decode(bytes(data))
    assert preset.encode() == bytes(data)
    changed = preset.replace((5, 16), P.leaf(99.0))
    assert P.Preset.decode(changed.encode()).tempo == 99.0
    assert changed.encode()[13:61] != bytes(data[13:61])


@pytest.mark.parametrize('data', [b'', b'\xa9l6-helix\0', S.blob()[:-1], S.blob() + b'\0', b'\x01' + S.blob()])
def test_what_is_no_preset_is_refused(data):
    with pytest.raises(P.PresetError):
        P.Preset.decode(data)


def test_a_new_number_keeps_the_old_ones_form():
    assert P.leaf_like(P.leaf(0.5), 1).raw == b'\xca\x3f\x80\x00\x00'
    assert P.leaf_like(P.Leaf(0, b'\xd1\x00\x00'), 5).raw == b'\xd1\x00\x05'
    assert P.leaf_like(P.Leaf(0, b'\xcc\x00'), 300).raw == b'\xcd\x01\x2c'
    assert P.leaf_like(P.leaf(3), 4).raw == b'\x04'
    assert P.leaf_like(P.leaf(True), 0).raw == b'\xc2'
    with pytest.raises(P.PresetError):
        P.leaf_like(P.leaf(3), 0.5)


def test_replace_leaves_the_first_preset_alone():
    preset = P.Preset.decode(S.blob())
    other = preset.replace((0, 22, 1, 20, 10), P.leaf(False))
    assert preset.block(1).enabled and not other.block(1).enabled
    assert preset.encode() == S.blob()


def test_blocks():
    preset = P.Preset.decode(S.blob())
    assert [b.grid for b in preset.blocks()] == [1, 3, 5, 22, 33]
    b = preset.block(5)
    assert (b.dsp, b.lane, b.place, b.model, b.cab, b.kind) == (0, 0, 4, 41, 60, 18)
    assert b.values == [0.5, 0.75] and b.cab_values == [1, 0.5]
    b = preset.block(33)
    assert (b.dsp, b.lane, b.place, b.enabled) == (1, 1, 2, False)
    assert preset.element(0).type == 'input' and preset.element(9).type == 'output'
    assert preset.block(2) is None and preset.element(2).type == 'empty'


def test_routing():
    preset = P.Preset.decode(S.blob())
    assert [r.topology for r in preset.routing()] == [0, 1]
    r = preset.routing()[1]
    assert (r.split.place, r.join.place, r.split.used, r.join.used) == (3, 4, True, True)
    assert r.inputs[0].source == 0 and r.outputs[0].target == 1
    assert r.split.model == 257 and r.join.values == [0.0, 0.5, 0.0, 0.5, False, 0.0]


def test_switches_and_controllers():
    preset = P.Preset.decode(S.blob())
    s = preset.switches()
    assert [(x.switch, x.kind, x.grid, x.label, x.lit) for x in s] == [
        (1, 'bypass', 1, 'Alpha', True), (1, 'bypass', 3, 'Beta', False), (2, 'bypass', 33, 'My Own', False)]
    c = preset.controllers()
    assert [(x.number, x.source, x.grid, x.param, x.low, x.high) for x in c] == [
        (0, 1, 1, 0, 0.0, 1.0), (2, 1, 22, 0, 0.0, 1.0), (1, 19, 3, 1, 0.0, 1.0)]


def test_snapshots_commands_and_the_rest():
    preset = P.Preset.decode(S.blob())
    shots = preset.snapshots()
    assert [s.name for s in shots][:2] == ['SNAPSHOT 1', 'SNAPSHOT 2'] and [s.valid for s in shots][2:5] == [True, True, False]
    assert shots[0].bypass[3] is False and shots[0].values == {0: 0.25, 1: 0.25, 2: pytest.approx(0.1)}
    assert shots[0].tempo == 120.0 and shots[0].colour == 0
    assert preset.current_snapshot == 0 and preset.tempo == 120.0 and preset.selection == 1
    assert [(c.position, c.kind, c.numbers) for c in preset.commands()] == [(23, 12, [12, 0, 0, 0, 3, 1, 0])]
    assert preset.ir_hashes[0].startswith('0123')
    assert preset.metronome is None


# ------------------------------------------------------------------ the owner's own presets (HXU_TEST_PRESETS)

@pytest.mark.parametrize('shard', range(SHARDS))
def test_real_presets_go_through_unchanged(shard):
    for n, path in enumerate(real_data.preset_files()[shard::SHARDS]):
        data = path.read_bytes()
        preset = P.Preset.decode(data)
        # the tree itself, not the kept bytes: a preset that was touched is encoded from its nodes
        again = preset.replace((6,), preset.node((6,))).encode()
        assert again == data, f'file {shard + n * SHARDS}: byte {first_difference(again, data)}'
        check_what_is_proven(preset)
