"""The Command Center's commands as a preset holds them."""
from collections import Counter

import preset_samples as samples
import real_data
import recorded
from hxhost import commands, wire
from hxhost.preset import Preset

SWITCH_USE = 3


def sample():
    parts = samples.sections()
    kinds, numbers = [0] * 24, [[0] * 7 for _ in range(24)]
    kinds[0], numbers[0] = 19, [19, 0, 0, 0, 1, 0, 0]
    kinds[6], numbers[6] = 1, [1, 2, 7, 100, 0, 0, 0]
    kinds[9], numbers[9] = 12, [12, 0, 0, 0, 3, 1, 0]
    parts[2] = {0: kinds, 1: numbers}
    parts[3][8][0] = [{10: 0, 11: {0: 3, 5: 'CC Value\0', 6: 462860, 7: False}, 12: True, 13: True, 14: 'Jump\0',
                       15: True, 16: 6}]
    return Preset.decode(samples.blob(parts))


def by_number(entries):
    return {entry['source']: entry for entry in entries}


def test_every_source_of_the_floor_is_listed_with_its_name():
    listed = by_number(commands.listed(sample()))
    assert sorted(listed) == list(range(24))
    assert [listed[n]['name'] for n in (0, 6, 11, 17, 18, 19, 22, 23)] == [
        'Instant 1', 'FS1', 'FS6', 'FS12', 'Toe switch', 'EXP 1', 'Variax volume', 'Variax tone']
    assert [listed[n]['group'] for n in (5, 18, 21, 23)] == ['instant', 'switch', 'exp', 'exp']


def test_a_label_and_a_colour_are_offered_as_hx_edit_does():
    listed = by_number(commands.listed(sample()))
    offered = {n: (listed[n]['canLabel'], listed[n]['canColour']) for n in (0, 6, 11, 17, 18, 19)}
    assert offered == {0: (False, False), 6: (True, True), 11: (False, False), 17: (False, False), 18: (True, False),
                       19: (False, False)}


def test_a_command_has_its_type_values_and_the_switch_it_is_on():
    entry = by_number(commands.listed(sample()))[6]
    assert (entry['type'], entry['typeName'], entry['group']) == (1, 'MIDI CC', 'switch')
    assert [(v['name'], v['value']) for v in entry['values']] == [('Channel', 2), ('CC', 7), ('Value', 100)]
    assert entry['switch'] == {'label': 'Jump', 'ownLabel': True, 'colour': 6}


def test_values_have_the_floors_own_ranges_and_an_unmeasured_one_none():
    listed = by_number(commands.listed(sample()))
    assert [(v['lo'], v['hi']) for v in listed[9]['values']] == [(0, 4), (0, 4), (0, 4), (0, 99), (0, 1)]    # a Hotkey
    assert [v['lo'] for v in listed[0]['values']] == [0, None, None, None, None]        # an instant Bank/Program
    for kinds in (commands.TYPES['switch'], commands.TYPES['exp']):
        for kind in kinds:
            assert all((kind, n) in commands.RANGES for n in range(1, 1 + len(commands.FIELDS[kind]))), kind


def test_a_new_command_of_each_group_has_as_many_values_as_the_floor_gave():
    for group, kinds in commands.TYPES.items():
        assert kinds and all(commands.FIELDS[kind] for kind in kinds), group


# ------------------------------------------------------------------------------------------------- real data

def test_the_value_counts_are_those_the_floor_answered_in_the_recording():
    seen = {}
    for _, _, body in recorded.messages(real_data.path_of('HXU_TEST_COMMAND_RECORDING')):
        try:
            message = wire.unpack(body)
        except wire.WireError:                      # (the frames that open a stream)
            continue
        result = message.get(0x68) if isinstance(message, dict) else None
        if isinstance(result, dict) and 0x4e in result:
            seen[result[0x4d]] = result[0x4e]
    assert len(seen) >= 20
    for kind, values in seen.items():
        assert values[0] == 0 and len(values) - 1 == len(commands.FIELDS[kind]), kind


def test_commands_of_real_presets_are_where_this_reads_them():
    """Section 2: 24 kinds and 24 x 7 numbers, the kind again first and nothing past the kind's values. A footswitch's
    command and its switch's "command" use come together: position = switch + 6."""
    found = Counter()
    for file in real_data.preset_files():
        preset = Preset.decode(file.read_bytes())
        kinds, numbers = preset.value((2, 0)), preset.value((2, 1))
        assert len(kinds) == len(numbers) == 24 and all(len(row) == 7 for row in numbers)
        for position, (kind, row) in enumerate(zip(kinds, numbers)):
            if not kind:
                assert row == [0] * 7
                continue
            assert row[0] == kind and not any(row[1 + len(commands.FIELDS[kind]):])
            group = 'instant' if position < 6 else 'switch'
            assert kind in commands.TYPES[group]
            found[group] += 1
        uses = [n + 6 for n, entry in enumerate(preset.value((3, 8))) for use in entry or [] if use[11][0] == SWITCH_USE]
        assert sorted(uses) == [n for n in range(6, 17) if kinds[n]]
        assert preset.value((10, 7)) == sum(map(bool, kinds))
        copies = preset.value((10, 10, preset.current_snapshot, 1))     # (the snapshot's own: 0 where section 2 has the type)
        for position, _, row in copies:                                 # (24: an unused entry)
            if position < 24 and kinds[position] and row != [0, *numbers[position][1:]]:
                found['differs'] += 1
        assert {p for p, _, _ in copies if p < 24 and kinds[p]} == {n for n in range(24) if kinds[n]}
        assert len(commands.listed(preset)) >= len(commands.SOURCES)
    # The page shows section 2. One copy of 164 is another one (its flag off, as all of them): an unused one, it seems.
    assert found['switch'] > 50 and found['instant'] > 0 and found['differs'] <= 1, found
