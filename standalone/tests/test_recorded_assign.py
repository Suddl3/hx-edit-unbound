"""HX Edit's assignments and routing on a Floor, from a recording: our edits, made from its own commands, give the buffer the
Floor sent next. That recording and one that begins with the same preset unedited must be among HXU_TEST_RECORDING's files or beside them."""
import pytest
import real_data
from hxhost import edits as E
from hxhost import edits_assign as A
from hxhost import edits_route as R
from hxhost.client import FloorClient
from hxhost.preset import Preset
from hxhost.protocol import PLACES_PER_DSP as DSP
from hxhost.protocol import Ed, K
from hxhost.wire import WireError, from_name
from recorded import blobs, conversation, differences

LEFT_ROW = 24                                                         # what the Floor leaves behind, see edits_assign


def whole(path):
    """Its conversation; empty if the recorder did not get every transfer whole."""
    try:
        return conversation(path)
    except WireError:
        return []


@pytest.fixture(scope='module')
def recording():
    """(the unedited preset, the conversation)"""
    paths = real_data.recordings(beside=True)
    talk = next((t for t in map(whole, paths) if any(cmd == Ed.ASSIGN_SWITCH for cmd, _, _ in t)), None)
    if talk is None:
        pytest.skip('no recording of assignments')
    first = Preset.decode(next(result for cmd, _, result in talk if cmd == Ed.READ_BUFFER))
    for path in paths:
        start = next((Preset.decode(blob) for _, way, blob in blobs(path) if way == 'in'), None)
        if start and start != first and start.value((0, 22, 1)) == first.value((0, 22, 1)):
            return start, talk
    pytest.skip('no recording that begins with the same preset')


def _controller(preset, p, result):
    at = p[K.BLOCK], p.get(K.PARAM)
    if K.BYPASS_OF in p:
        return A.set_bypass_cc(preset, p[K.BLOCK], p[K.CONTROLLER_NUMBER])
    if not p[K.CONTROLLER_SOURCE]:
        return A.remove_controller(preset, *at)
    return A.set_controller(preset, *at, p[K.CONTROLLER_SOURCE], result[2], result[3], p[K.CONTROLLER_NUMBER])


def _lead(preset, p):
    if K.INPUT_SOURCE in p:
        return R.set_input(preset, p[K.BLOCK], p[K.INPUT_SOURCE])
    return R.set_output(preset, p[K.BLOCK], p[K.OUTPUT_TARGET])


def _split(preset, block):
    dsp, place = divmod(block, DSP)
    return R.own_input(preset, dsp) if place == 10 else R.place_split(preset, dsp, place)


def _join(preset, block):
    dsp, place = divmod(block, DSP)
    if place == 19:
        return R.own_output(preset, dsp)
    return R.back_to_join(preset, dsp) if preset.routing()[dsp].topology in (2, 4) else R.place_join(preset, dsp, place)


def _model(preset, p, result):
    new = result[K.ENTRY][K.BODY][15]
    return R.set_split_type(preset, p[K.BLOCK] // DSP, new[8], new[7][4])


# The edit that is each command. (preset, parameters, the Floor's answer)
EDITS = {
    Ed.SWITCH_COLOUR: lambda s, p, r: A.colour_switch(s, p[K.SWITCH], p[K.COLOUR]),
    Ed.SWITCH_LABEL: lambda s, p, r: A.label_switch(s, p[K.SWITCH], from_name(p[K.NAME])),
    Ed.SWITCH_MOMENTARY: lambda s, p, r: A.set_momentary(s, p[K.SWITCH], p[K.MOMENTARY]),
    Ed.SET_CONTROLLER: _controller,
    Ed.CONTROLLER_LOW: lambda s, p, r: A.set_low(s, p[K.BLOCK], p[K.PARAM], p[K.VALUE]),
    Ed.CONTROLLER_HIGH: lambda s, p, r: A.set_high(s, p[K.BLOCK], p[K.PARAM], p[K.VALUE]),
    Ed.CONTROLLER_CC: lambda s, p, r: A.set_cc(s, p[K.BLOCK], p[K.PARAM], p[K.CONTROLLER_NUMBER]),
    Ed.NAME_SNAPSHOT: lambda s, p, r: A.name_snapshot(s, p[K.SNAPSHOT], from_name(p[K.NAME])),
    Ed.SNAPSHOT_COLOUR: lambda s, p, r: A.colour_snapshot(s, p[K.SNAPSHOT], p[K.COLOUR]),
    Ed.MOVE_BLOCK: lambda s, p, r: E.move(s, p[K.MOVE_FROM], p[K.MOVE_TO]),
    Ed.SET_VALUE: lambda s, p, r: E.set_value(s, p[K.BLOCK], p[K.PARAM], p[K.VALUE]),
    Ed.SET_MODEL: _model,
    Ed.PLACE_SPLIT: lambda s, p, r: _split(s, p[K.BLOCK]),
    Ed.PLACE_JOIN: lambda s, p, r: _join(s, p[K.BLOCK]),
    Ed.SET_ENDPOINT: lambda s, p, r: _lead(s, p),
}


class Asked:
    """A transport that keeps what is asked and answers with what the Floor did."""

    def __init__(self, result):
        self.result, self.made = result, None

    def request(self, service, cmd, params=None, timeout=None):
        self.made = (cmd, params)
        return self.result


def replay(recording):
    """[(the preset by our edits, the Floor's buffer)] at each read, and the last preset."""
    preset, talk = recording
    pairs, made = [], 0
    for n, (cmd, p, result) in enumerate(talk):
        if cmd == Ed.WRITE_BUFFER:
            return pairs, preset, Preset.decode(p[K.BLOB])
        if cmd == Ed.READ_BUFFER:
            pairs.append((preset, Preset.decode(result)))
            continue
        if cmd == Ed.ASSIGN_SWITCH:                                   # the label and the lamp: from the answer to 0x21 after it
            use = next(r for c, _, r in talk[n:] if c == Ed.READ_SWITCH)[K.USES][0]
            edit = A.assign_switch(preset, p[K.BLOCK], p[K.SWITCH], from_name(use[0x45][K.NAME]), use[K.COLOUR])
        elif cmd in EDITS:
            edit = EDITS[cmd](preset, p, result)
        else:
            continue
        before, preset = preset, edit.do(preset)
        assert edit.undo(preset) == before
        asked = Asked(result)
        getattr(FloorClient(asked), edit.do_command.name)(**edit.do_command.args)
        assert asked.made == (cmd, p)
        made += 1
    assert made > 20
    return pairs, preset, None


def left(ours, floors):
    """The paths that differ, without those edits_assign.py names and the selection."""
    for path, one, other in differences(ours.value(()), floors.value(())):
        order = path[:2] == (3, 8) and path[4:] == (10,)
        row = path[:2] == (10, 10) and path[3:4] == (2,) and floors.value(path[:5] + (1,)) == LEFT_ROW
        if path[0] != 6 and not order and not row:
            yield path, one, other


def test_each_edit_sends_the_recorded_command_and_gives_the_floors_buffer(recording):
    pairs, _, _ = replay(recording)
    assert len(pairs) == 4
    for ours, floors in pairs:
        assert list(left(ours, floors)) == []


def test_new_entries_have_the_floors_bytes(recording):
    ours, floors = replay(recording)[0][0]
    from hxhost.preset import raw_of
    for path in ((4, 18), (4, 19), (10, 10, 1, 4), (0, 22, 10), (0, 22, 19), (3, 8, 2, 0, 11), (10, 10, 0, 2, 3)):
        assert raw_of(ours.node(path)) == raw_of(floors.node(path))


def test_an_inputs_and_an_outputs_choice_is_what_hx_edit_writes(recording):
    _, ours, hx_edits = replay(recording)
    for grid, key in ((0, 5), (9, 6)):
        mine, its = (p.value(Preset.path_of(grid) + (20,)) for p in (ours, hx_edits))
        assert mine[key] == its[key] == 2 and mine[7][4] == pytest.approx(its[7][4])
