from collections import Counter
from dataclasses import replace
import json
import re

import pytest

from hxhost import catalog as C, edits, pagestate
from hxhost import edits_assign as assign
from hxhost import edits_route as route
from hxhost.blockids import BlockIds
from hxhost.catalog import Catalog, Model, Param
from hxhost.client import ListEntry
from hxhost.preset import Preset
from hxhost.view import Looking, Place, SessionView, Undo
import hx_export
from preset_samples import blob, block, chain, sections
import real_data


def model(id, base, *ids, sync=None, defaults=None):
    hidden = (sync['switch'], sync['note']) if sync else ()
    params = tuple(Param(n, key, key, 0, 1, 0.5, 'ten', 'knob', sync=sync if sync and n == 0 else None)
                   for n, key in enumerate(ids) if n not in hidden)
    return Model(id=id, symbol=base, base=base, name=base, category='', load=1.0, stereo=None, kind=1, value_ids=ids,
                 defaults=defaults or (0.5,) * len(ids), params=params)


@pytest.fixture
def catalog():
    models = [model(10, 'SYN_Tape', 'Time', 'Sync', 'Note', sync={'switch': 1, 'note': 2, 'min': 1}), model(11, 'HD2_AmpNAMLite', 'Drive', 'Index'),
              model(12, 'SYN_Boost', 'Gain'), model(20, 'SYN_Echo', 'Time', 'Mix', '@trails'), model(41, 'SYN_Amp', 'Drive', 'Bass'),
              model(60, 'SYN_Cab', 'Mic', 'Level'), model(70, 'HD2_ImpulseResponse2048', 'Index'), model(71, 'HD2_AmpNAMA2Full', 'Index'),
              model(151, 'SYN_Join', 'A Level', 'A Pan', 'B Level', 'B Pan', 'B Polarity', 'Level'),
              model(257, 'SYN_Split', 'BalanceA', 'BalanceB', 'bypass'),
              model(147, 'HD2_AppDSPFlow1Input', 'noiseGate', 'threshold', 'decay', defaults=(False, -48.0, 0.5)),
              model(148, 'HD2_AppDSPFlow2Input', 'noiseGate', 'threshold', 'decay', defaults=(False, -48.0, 0.5)),
              model(181, 'HD2_AppDSPFlowOutput', 'pan', 'gain', defaults=(0.5, 0.0))]
    return Catalog({m.id: m for m in models}, [], {})


def view(parts=None, **more):
    return SessionView(**{'connected': True, 'place': Place(2, 7, 'Made Up'), 'preset': Preset.decode(blob(parts)), 'selected': 1, **more})


def at(state, dsp, id):
    return next(b for b in state['blocks'] if (b['dsp'], b['id']) == (dsp, id))


@pytest.mark.parametrize('nothing', [SessionView(), SessionView(connected=True), view(connected=False)])
def test_with_nothing_open_the_state_is_the_empty_one(catalog, nothing):
    assert pagestate.state(nothing, catalog) == {'blocks': [], 'selected': None, 'values': {}, 'captures': [], 'preset': None, 'presets': None,
                                                 'snapshots': [], 'snapshotColors': [], 'snapshot': None, 'undo': None}


def test_every_field_of_the_contract_is_there_and_no_other(catalog):
    text = (real_data.Path(__file__).parents[1] / 'CONTRACT.md').read_text(encoding='utf-8')
    text = text[text.index('## 5. `state`'):text.index('## 6.')]
    named = {name for row in re.findall(r'^\| (`[^|]*) \|', text, re.M) for name in re.findall(r'`([A-Za-z0-9]+)(?=[`\[.])', row)}
    assert set(pagestate.state(view(), catalog)) == named


def test_a_block_is_told_with_the_form_of_its_model(catalog):
    """What takes its place has that form as well, and shows that form's load."""
    for stereo, both, told in ((None, False, []), (True, True, [('SYN_Echo', 'stereo')]), (False, True, []), (True, False, [])):
        catalog.models[20] = replace(catalog.models[20], stereo=stereo)
        catalog.forms = {'SYN_Echo': ('stereo',)} if both else {}
        assert [(b['model'], b['form']) for b in pagestate.state(view(), catalog)['blocks'] if 'form' in b] == [*told, ('SYN_Amp', 'legacy')]


def test_the_chain(catalog):
    state = pagestate.state(view(), catalog)
    assert [b['id'] for b in state['blocks'] if b['dsp'] == 0] == ['inputA', 'inputB', 'split', 'join', 'outputA', 'outputB', 'block0', 'block1', 'block2']
    assert at(state, 0, 'block1') == {'dsp': 0, 'id': 'block1', 'model': 'SYN_Echo', 'position': 2, 'path': 0, 'enabled': False, 'load': 1.0}
    assert at(state, 0, 'block2')['cab'] is True and at(state, 0, 'block2')['load'] == 2.0      # (its cab's with it)
    assert at(state, 1, 'block1')['path'] == 1 and at(state, 1, 'block1')['position'] == 2
    assert at(state, 1, 'block0')['slot'] == 5
    assert at(state, 0, 'inputA')['input'] == 1 and at(state, 0, 'outputA')['output'] == 1
    assert state['topology'] == ['A', 'SABJ']
    assert (at(state, 0, 'split')['position'], at(state, 0, 'join')['position']) == (0, 8)
    assert (at(state, 1, 'split')['position'], at(state, 1, 'join')['position']) == (2, 3)
    assert at(state, 1, 'split')['values'] == {'BalanceA': 0.5, 'BalanceB': 0.5, 'bypass': False}


@pytest.mark.parametrize('marks, shown', [({}, [False, False]), ({1: 4, 2: 1}, [True, True]), ({1: 1, 2: 4}, [False, False]), ({1: 4}, [True, False])])
def test_a_block_that_chooses_its_version_itself_says_so(catalog, marks, shown):
    """(a mark counts only while the block is the version it was marked as)"""
    parts = sections()
    parts[0] = chain({1: block(71, 4), 2: block(11, .5, 9)})
    body = b'HXUM\1\2\0\0' + sum(mark << 3 * (grid - 1) for grid, mark in marks.items()).to_bytes(12, 'little') + bytes(3)
    parts[13] = (body + bytes([sum(body) & 255])).decode('ascii')
    state = pagestate.state(view(parts), catalog)
    assert [at(state, 0, name).get('auto', False) for name in ('block0', 'block1')] == shown


def test_nam_full_and_ir_blocks_name_their_number(catalog):
    parts = sections()
    parts[0] = chain({1: block(71, 4), 2: block(70, 9)})
    state = pagestate.state(view(parts), catalog)
    assert at(state, 0, 'block0')['fullModel'] == 4 and 'slot' not in at(state, 0, 'block0')
    assert at(state, 0, 'block1')['slot'] == 9


def test_a_model_the_catalog_does_not_know_is_still_drawn(catalog):
    parts = sections()
    parts[0] = chain({1: block(999, 0.5)})
    state = pagestate.state(view(parts), catalog)
    assert at(state, 0, 'block0')['model'] == 'Model999' and state['values'] == {} and state['selected'] == {'dsp': 0, 'id': 'block0'}


def test_the_chosen_block(catalog):
    state = pagestate.state(view(), catalog)
    assert state['selected'] == {'dsp': 0, 'id': 'block0'} and state['values'] == {'Time': 0.25, 'Sync': 0.5, 'Note': 3}
    assert state['assign']['controls'] == {'Time': {'controller': 1, 'min': 0.0, 'max': 1.0}}
    assert state['assign']['footswitch'] == {'index': 2, 'ledColor': 0x84FF00, 'momentary': False, 'enabled': True}
    assert len(state['assign']['snapshots']) == 8 and state['assign']['snapshots'][0] == {'on': True, 'values': {'Time': 0.25}}
    gamma = pagestate.state(view(selected=33), catalog)['assign']
    assert gamma['footswitch']['label'] == 'My Own' and gamma['footswitch']['index'] == 3
    parts = sections()
    parts[4][3], parts[4][18] = [{0: 3, 1: {0: 3, 1: 0, 2: None, 3: None, 4: 2, 5: 5}}], [{0: 4, 1: {0: 18, 1: 20, 2: None, 3: None, 4: 2, 5: 5}}]
    assert pagestate.state(view(parts, selected=5), catalog)['assign']['footswitch'] == {'index': 16, 'cc': 20}
    parts[4][3][0][1].update({9: 7, 10: 250})
    assert pagestate.state(view(parts, selected=5), catalog)['assign']['footswitch'] == {'index': 16, 'position': 7, 'wait': 250, 'cc': 20}
    none = pagestate.state(view(selected=None), catalog)
    assert (none['selected'], none['values'], none['assign']) == (None, {}, None)


def test_an_input_set_to_none_shows_its_models_defaults(catalog):
    parts = sections()
    parts[1][22][0][20][7] = {2: 0, 3: 0, 4: []}
    values = pagestate.state(view(parts, selected=20), catalog)['values']
    assert values.pop('@input') == view(parts).preset.routing()[1].inputs[0].source and values == {'noiseGate': False, 'threshold': -48.0, 'decay': 0.5}


@pytest.mark.parametrize('topology, there', [(1, ('split', 'join')), (2, ('split', 'outputB')), (3, ('inputB', 'join')), (4, ('inputB', 'outputB'))])
def test_lane_bs_ends_share_a_place_and_the_shape_says_which(catalog, topology, there):
    parts = sections()
    parts[1] = chain({13: block(12, 1.0)}, topology=topology)
    for id, grid in zip(there, (30, 39)):
        seen = view(parts, selected=grid)
        assert pagestate.state(seen, catalog)['selected'] == {'dsp': 1, 'id': id}
        assert (pagestate.grid_of(seen, 1, id), pagestate.half_of(seen, 1, id)) == (grid, int(id.endswith('B')))
    for id in {'split', 'join', 'inputB', 'outputB'} - set(there):
        with pytest.raises(KeyError):
            pagestate.grid_of(view(parts), 1, id)


def test_page_requests_find_their_place(catalog):
    seen = view()
    for b in pagestate.state(seen, catalog)['blocks']:
        if b['id'].startswith('block'):
            grid = pagestate.grid_of(seen, b['dsp'], b['id'])
            assert grid == b['dsp'] * 20 + (11 if b['path'] else 1) + b['position'] and pagestate.half_of(seen, b['dsp'], b['id']) == 0
    assert pagestate.param_of(seen, catalog, 0, 'block0', 'Note') == 2
    for bad in ((0, 'block9'), (2, 'block0'), (0, 'nothing')):
        with pytest.raises(KeyError):
            pagestate.grid_of(seen, *bad)
    with pytest.raises(KeyError):
        pagestate.param_of(seen, catalog, 0, 'block0', 'Nothing')


def test_names_kept_by_the_session_are_used_when_they_fit(catalog, monkeypatch):
    before = view()
    after = replace(before, preset=edits.move(before.preset, 1, 8).do(before.preset), selected=8)
    ids = BlockIds.of(before.preset).follow(before.preset, after.preset)
    monkeypatch.setattr(pagestate, '_ids', lambda seen: ids)
    state = pagestate.state(after, catalog)
    assert state['selected'] == {'dsp': 0, 'id': 'block0'} and at(state, 0, 'block0')['position'] == 7
    assert pagestate.grid_of(after, 0, 'block0') == 8


def test_the_preset_and_the_lists(catalog):
    names = tuple(['Other'] * 7 + ['Made Up '] + ['Other'] * 120)
    state = pagestate.state(view(names=names, setlists=('One', 'Two', 'Three'), changed=True), catalog)
    assert state['preset'] == {'setlist': 2, 'number': 7, 'name': 'Made Up'} and state['presets'][7] == 'Made Up' and len(state['presets']) == 128
    assert state['setlists'] == {'names': ['One', 'Two', 'Three'], 'shown': 2} and state['looking'] is None
    assert (state['tempo'], state['snapshot'], state['changed']) == (120.0, 0, True)
    assert state['snapshots'][:2] == ['SNAPSHOT 1', 'SNAPSHOT 2'] and state['snapshotColors'] == [0] * 8
    assert pagestate.state(view(names=('Other',) * 128), catalog)['presets'] is None
    for step, names, shown in (('reading', None, 5), ('ok', ['x'], 5), ('failed', None, 2)):
        state = pagestate.state(view(setlists=('One',), looking=Looking(5, step, ('x',))), catalog)
        assert state['looking'] == {'setlist': 5, 'state': step, **({'names': names} if names else {})} and state['setlists']['shown'] == shown


def test_undo_and_saves(catalog):
    state = pagestate.state(view(undo=Undo(True, False, 4, 2, 3, '2:7', 4)), catalog)
    assert (state['undo'], state['redo'], state['undoAt'], state['undoSize'], state['loads']) == (True, False, 4, None, 2)
    assert state['saved'] == {'key': '2:7', 'at': 4, 'n': 3}
    assert pagestate.state(view(), catalog)['saved'] is None


def test_irs_are_numbered_from_1_without_the_captures_and_the_preview(catalog):
    irs = tuple(ListEntry(n, name, {}) for n, name in ((0, 'Room'), (4, 'A capture'), (9, ''), (127, 'Tried')))
    capture = {'slot': 5, 'name': 'A capture', 'icon': '', 'gear': ''}
    state = pagestate.state(view(irs=irs), catalog, captures=[capture])
    assert state['irs'] == [{'slot': 1, 'name': 'Room'}, {'slot': 10, 'name': 'IR 10'}]
    assert state['slot128'] == {'name': 'Tried'} and state['captures'] == [capture]


# --------------------------------------------------------------------------------- against HX Edit, on real presets

@pytest.fixture(scope='module')
def real():
    floor = replace(C._editor_modules()[2].FloorFirmware(), pedal=True, lite16=True, lite14=True, full=True, engine=True)
    return C.load(real_data.path_of('HX_EDIT_DIR'), floor)


def close(mine, his):
    return type(mine) is type(his) and (mine == his if isinstance(mine, (bool, str)) else abs(mine - his) <= 2e-3 * max(1, abs(mine)))


def test_every_real_preset_is_as_hx_edit_exports_it(real):
    wrong, checked = Counter(), Counter()

    def same(what, mine, his):
        checked[what] += 1
        wrong[what] += not (close(mine, his) if not isinstance(his, (list, dict, type(None))) else mine == his)

    for key, tone, preset in hx_export.pairs():
        first = SessionView(connected=True, preset=preset, place=Place(*key, 'x'))
        state = pagestate.state(first, real)
        json.dumps(state, allow_nan=False)
        assert set(b['model'] for b in state['blocks']) <= {m.base for m in real.models.values()}
        same('snapshots', state['snapshots'], [tone[f'snapshot{n}']['@name'] for n in range(8)])
        same('colours', state['snapshotColors'], [tone[f'snapshot{n}']['@ledcolor'] for n in range(8)])
        same('tempo', state['tempo'], tone['global']['@tempo'])
        same('snapshot', state['snapshot'], tone['global']['@current_snapshot'])
        same('topology', state['topology'], [tone['global']['@topology0'], tone['global']['@topology1']])
        for dsp in (0, 1):
            path = tone[f'dsp{dsp}']
            same('ids', [b['id'] for b in state['blocks'] if b['dsp'] == dsp and b['id'].startswith('block')],
                 sorted((k for k in path if k.startswith('block')), key=lambda k: int(k[5:])))
        for b in state['blocks']:
            his, nam = tone[f"dsp{b['dsp']}"][b['id']], 'AmpNAM' in b['model']   # (an export without the NAM blocks' names)
            if not nam:
                same('model', b['model'], his['@model'])
            same('position', b['position'], his.get('@position'))
            same('path', b['path'], his.get('@path', 0))
            same('enabled', b['enabled'], his.get('@enabled', True))
            same('cab', b.get('cab', False), his.get('@type') == 3)
            same('route', b.get('input', b.get('output')), his.get('@input', his.get('@output')))
            try:
                grid = pagestate.grid_of(first, b['dsp'], b['id'])
            except KeyError:
                continue
            chosen = pagestate.state(replace(first, selected=grid), real)
            assert chosen['selected'] == {'dsp': b['dsp'], 'id': b['id']}
            json.dumps(chosen, allow_nan=False)
            if nam:
                continue
            for name, value in chosen['values'].items():
                if name in his:
                    same('value', value, his[name])
            switch = tone.get('footswitch', {}).get(f"dsp{b['dsp']}", {}).get(b['id'], {})
            same('switch', chosen['assign']['footswitch'], {name: switch[key] for name, key in (
                ('index', '@fs_index'), ('ledColor', '@fs_ledcolor'), ('momentary', '@fs_momentary'), ('enabled', '@fs_enabled'),
                ('label', '@fs_customlabel'), ('color', '@fs_customcolor'), ('cc', '@cc')) if key in switch})
            control = tone.get('controller', {}).get(f"dsp{b['dsp']}", {}).get(b['id'], {})
            same('controls', sorted((k, c['controller']) for k, c in chosen['assign']['controls'].items()),
                 sorted((k, c['@controller']) for k, c in control.items()))
            for n, held in enumerate(chosen['assign']['snapshots']):
                shot = tone[f'snapshot{n}']
                same('snapshot on', held.get('on'), shot.get('blocks', {}).get(f"dsp{b['dsp']}", {}).get(b['id']))
                values = shot.get('controllers', {}).get(f"dsp{b['dsp']}", {}).get(b['id'], {})
                same('snapshot values', sorted(held['values']), sorted(values))
    assert checked['value'] > 1000 and checked['switch'] > 100
    # (the bundle is some hours older than the presets: three values of two outputs were changed in between; and it rounds
    # a looper's level)
    assert wrong.pop('value') <= 4
    assert {what: f'{n} of {checked[what]}' for what, n in wrong.items() if n} == {}


def test_every_control_the_pages_draw_is_known_here(real):
    with C.prepared(real_data.path_of('HX_EDIT_DIR')) as folder:
        drawn = C._editor_modules()[0].catalog(folder)['models']
    unknown = {}
    for model in real.models.values():
        block = pagestate._Node(0, 'block0', 1, model, list(model.defaults), model.base,
                                **{end: 1 for end in ('input', 'output') if re.search(f'AppDSPFlow[12]?{end}', model.base, re.I)})
        lacks = pagestate.lacks_of(model)
        names = [name for p in drawn.get(model.base, {'params': []})['params'] if p['id'] not in lacks
                 for name in (p['id'], *(p['sync'][key] for key in ('switch', 'note') if p.get('sync')))]
        if missing := set(names) - set(block.values()):
            unknown[model.symbol] = missing
    assert unknown == {}


def test_a_range_is_shown_as_places_on_the_controls_travel():
    """As the pages count it: 0..1, by ratio for times and frequencies; a slot's number and an on/off as they are."""
    def param(id='Gain', low=0.0, high=1.0, **more):
        return C.Param(0, id, id, low, high, more.pop('default', low), '', more.pop('kind', 'knob'), **more)
    level, freq, slot = param(low=-60.0, high=12.0), param(low=20.0, high=20000.0), param('Index', 1, 128, whole=True)
    assert (pagestate.end_shown(level, -24.0), pagestate.end_meant(level, 0.5)) == (0.5, -24.0)
    assert pagestate.end_meant(freq, pagestate.end_shown(freq, 1000.0)) == pytest.approx(1000.0) and pagestate.end_shown(freq, 20.0) == 0
    assert (pagestate.end_shown(slot, 7), pagestate.end_meant(slot, 7.0)) == (7, 7)
    assert pagestate.end_meant(param(low=0, high=8, kind='steps'), 0.5) == 4
    assert pagestate.end_meant(param(low=False, high=True, default=False, kind='switch'), 1.0) is True


def test_what_the_snapshots_leave_alone_is_told(catalog):
    parts = sections()
    parts[10][13][1] = False
    parts[4][1][0][1][13] = True
    state = pagestate.state(view(parts), catalog)
    assert at(state, 0, 'block0')['snapshotOff'] is True and 'snapshotOff' not in at(state, 0, 'block1')
    assert state['assign']['controls']['Time']['snapshotOff'] is True
    assert [(a['id'], a.get('snapshotOff')) for a in state['assignments'] if a.get('key') == 'Time'] == [('block0', True)]


def test_lane_bs_own_end_and_the_junction_at_its_place_have_each_their_own(catalog):
    preset = Preset.decode(blob())
    for make in (lambda p: assign.set_controller(p, 30, 0, 1, 0.0, 1.0), lambda p: route.set_input(p, 20, 1),
                 lambda p: route.own_input(p, 1),
                 lambda p: assign.set_controller(p, 30, 1, 19, 0.0, 1.0, half=1), lambda p: assign.value_in_snapshot(p, 2, 30, 1, -20.0, half=1)):
        preset = make(preset).do(preset)
    state = pagestate.state(SessionView(connected=True, place=Place(2, 7, 'Made Up'), preset=preset, selected=30), catalog)
    held = state['assign']
    assert (held['id'], {key: c['controller'] for key, c in held['controls'].items()}, held['footswitch']) == ('inputB', {'threshold': 19}, {})
    assert held['snapshots'][2] == {'values': {'threshold': -20.0}} and 'none' not in held
    assert {(a['id'], a['key']) for a in state['assignments'] if a['dsp'] == 1 and 'key' in a and a['id'] in ('inputB', 'split')} == \
        {('inputB', 'threshold'), ('split', 'BalanceA')}
