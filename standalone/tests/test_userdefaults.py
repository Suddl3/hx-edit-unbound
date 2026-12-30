"""The player's own defaults of models: made from a block, used for the blocks made after it, kept on this PC."""
import json
import math
from types import SimpleNamespace

import pytest
from fakefloor.favourites import made_favourite
from hxhost.area_clip import NO_BLOCK, ClipArea
from hxhost.area_defaults import GONE, KEPT, NO_DEFAULT, NOT_ON_DISK, NOTHING, DefaultsArea
from hxhost.area_drag import DragArea
from hxhost.area_favourites import FavouritesArea
from hxhost.choices import Choices
from hxhost.floorjobs import FloorJobs
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed, K
from hxhost.userdefaults import KEY, UserDefaults, checked, name_of, record_of, start_of
from hxhost.wire import from_name
from made_models import blobs, models
from made_up import floor
from test_area_edit import Desk, at
import real_data

BLOCK = {'dsp': 0, 'id': 'block0'}


class Own(Desk):
    def __init__(self, folder, fake=None, more=lambda edit: []):
        super().__init__(fake)
        self.choices = Choices(folder)
        self.defaults = UserDefaults(self.choices)
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, DefaultsArea(self.area, self.defaults), *more(self.area)])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def turn(self, grid, param, value, half=0):
        self.session.ask(lambda: self.session.set_value(grid, param, value, half=half))
        self.ask('select', {'dsp': grid // 20, 'id': self.session.view.ids.name_at(grid)})

    def id(self, grid):
        return {'dsp': grid // 20, 'id': self.session.view.ids.name_at(grid)}

    def block(self, grid):
        """What the Floor has, not what is only thought here."""
        return Preset.decode(self.fake.buffer).block(grid)


@pytest.fixture
def desk(tmp_path):
    desk = Own(tmp_path)
    yield desk
    desk.session.close()


def test_a_new_block_starts_with_it(desk):
    desk.turn(1, 1, 0.875)
    steps = desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.ask('userDefault', BLOCK)
    assert desk.said() == [KEPT.format('One')] and not desk.sent() and desk.session.view.undo.at == steps
    values = list(desk.block(1).values)
    desk.ask('add', at(1, symbol='One'))
    assert desk.block(2).values == values and desk.session.view.undo.at == steps + 1
    assert Ed.ADD_BLOCK in desk.sent() and Ed.WRITE_BUFFER not in desk.sent()
    desk.ask('undo')
    assert desk.block(2) is None and desk.session.view.undo.at == steps


def test_a_changed_model_starts_with_it_and_keeps_its_bypass(desk):
    desk.turn(1, 1, 0.875)
    desk.ask('set', {**BLOCK, 'key': '@enabled', 'value': False, 'phase': 'single'})
    desk.ask('userDefault', BLOCK)
    values = list(desk.block(1).values)
    desk.ask('model', {**desk.id(5), 'symbol': 'One'})
    assert desk.block(5).values == values and desk.block(5).enabled


def test_its_values_are_sent_where_the_floor_gives_other_ones(desk):
    """The Floor's first value of a new block is 0.125 here; the default has the catalog's own, 0.5."""
    desk.ask('resetBlock', BLOCK)
    desk.ask('userDefault', BLOCK)
    desk.ask('add', at(1, symbol='One'))
    assert desk.block(2).values == [0.5, 0.5, 3]


def test_without_one_the_floor_says_what_a_block_starts_with(desk):
    desk.ask('add', at(1, symbol='One'))
    assert desk.block(2).values[0] == 0.125 and desk.sent() == [Ed.ADD_BLOCK]


def test_its_bypass_is_in_every_snapshot(desk):
    desk.ask('set', {**BLOCK, 'key': '@enabled', 'value': False, 'phase': 'single'})
    desk.ask('userDefault', BLOCK)
    desk.ask('add', at(1, symbol='One'))
    now = Preset.decode(desk.fake.buffer)
    assert desk.sent()[-1] == Ed.WRITE_BUFFER                         # (what an "add" that is off does was never seen)
    assert not now.block(2).enabled
    assert not any(now.value((10, 10, n, 3, 2, 1)) for n in range(len(now.snapshots())))


def test_a_cab_and_its_values_go_with_an_amp_and_the_amp_alone_has_its_own(desk):
    desk.ask('model', {**BLOCK, 'symbol': 'Amp', 'cab': True})
    desk.turn(1, 1, 0.875)
    desk.turn(1, 1, 0.625, half=1)
    desk.ask('userDefault', BLOCK)
    amp, cab = list(desk.block(1).values), list(desk.block(1).cab_values)
    desk.ask('add', at(1, symbol='Amp', cab=True))
    assert (desk.block(2).values, desk.block(2).cab_values, desk.block(2).cab) == (amp, cab, 60)
    desk.ask('add', at(3, dsp=1, symbol='Amp'))
    assert desk.block(24).values == [0.125, 0.5, 3] and desk.block(24).cab == -1
    desk.ask('model', {**desk.id(24), 'symbol': 'Amp', 'cab': True, 'form': 'legacy'})
    assert desk.block(24).cab == 61 and desk.block(24).values[1] == 0.5


def test_a_block_that_is_off_changed_to_an_amp_with_its_cab(desk):
    amp = desk.area.shown.models.find('Amp')
    desk.defaults.put(name_of(amp, 33), {'model': 'Amp', 'on': True, 'values': {'p1': 0.875}, 'cab': 'Cab', 'cabValues': {'p1': 0.625}})
    desk.ask('set', {**BLOCK, 'key': '@enabled', 'value': False, 'phase': 'single'})
    before, steps = desk.preset, desk.session.view.undo.at
    desk.ask('model', {**BLOCK, 'symbol': 'Amp', 'cab': True})
    now = desk.block(1)
    assert (now.values[1], now.cab_values[1], now.cab, now.enabled) == (0.875, 0.625, 60, False)
    assert desk.session.view.undo.at == steps + 1
    desk.ask('undo')
    assert desk.preset.blocks() == before.blocks() and desk.preset.controllers() == before.controllers()


@pytest.fixture
def full_desk(tmp_path):
    """With every other way to a new block. The default of One has 0.875 where every other One here has something else."""
    fake = floor(blobs())
    fake.favourites = [('Fav', made_favourite(10))]

    def more(edit):
        clip = ClipArea(edit)
        return [clip, DragArea(edit, clip), FavouritesArea(FloorJobs(None), edit_models, clip, SimpleNamespace(settings={}, put=lambda values: None))]
    edit_models = models()
    desk = Own(tmp_path, fake, more)
    desk.defaults.put('One/', {'model': 'One', 'on': False, 'values': {'p0': 0.875, 'p1': 0.875, 'p2': 9}})
    yield desk
    desk.session.close()


def test_a_paste_and_a_copy_by_dragging_keep_the_values_that_were_copied(full_desk):
    desk = full_desk
    copied = list(desk.block(1).values)
    desk.ask('select', BLOCK)
    desk.ask('edit', {'what': 'copy'})
    desk.ask('select', desk.id(3))
    desk.ask('edit', {'what': 'paste'})
    desk.ask('move', {'what': 'copy', **BLOCK, 'lane': 0, 'place': 1})
    assert [desk.chain()[n] for n in (2, 3)] == ['One', 'One'] and not desk.said()
    assert desk.block(2).values == desk.block(3).values == copied and desk.block(2).enabled and 0.875 not in copied


def test_a_favourite_keeps_its_own_values_on_a_block_and_in_an_empty_place(full_desk):
    desk = full_desk
    desk.ask('fav', {'what': 'read'})
    desk.ask('select', desk.id(5))
    desk.fake.requests.clear()
    desk.ask('fav', {'what': 'use', 'number': 0, 'name': 'Fav'})
    assert Ed.USE_FAVOURITE in desk.sent() and not {Ed.SET_VALUE, Ed.WRITE_BUFFER, Ed.SET_MODEL} & set(desk.sent())     # (its values are the Floor's to give)
    desk.ask('fav', {'what': 'add', 'number': 0, 'name': 'Fav', 'at': at(1)})
    assert [desk.chain()[n] for n in (2, 5)] == ['One', 'One'] and not desk.said()
    assert desk.block(2).values == [0.25] * 3 and desk.block(2).enabled and 0.875 not in desk.block(5).values


def test_a_capture_put_on_a_block_brings_the_default_only_where_the_block_was_no_nam_block(desk):
    """The drag of a capture and the library page's Use go the same way; Use is for a NAM block only, so it changes the number."""
    lite = desk.area.shown.models.find('HD2_AmpNAMLite')
    desk.defaults.put(name_of(lite, 17), {'model': lite.symbol, 'on': True, 'values': {'Drive': 0.875}})
    desk.ask('capture', {**BLOCK, 'slot': 7})
    assert desk.block(1).model == lite.id and desk.block(1).values == [7, 0.875, 0.5]
    desk.turn(1, 1, 0.25)
    desk.turn(1, 0, 3)
    desk.ask('capture', {**BLOCK, 'slot': 7, 'engine': lite.symbol})      # (what captureput.py sends)
    assert desk.block(1).values == [7, 0.25, 0.5]


def test_mono_and_stereo_have_their_own(desk):
    desk.ask('add', at(1, symbol='Echo', form='stereo'))
    desk.turn(2, 1, 0.875)
    desk.ask('userDefault', desk.id(2))
    desk.ask('add', at(3, symbol='Echo', form='mono'))
    assert desk.block(4).values[1] == 0.5
    desk.ask('model', {**desk.id(4), 'symbol': 'Echo', 'form': 'stereo'})
    assert desk.block(4).values[1] == 0.875


def test_a_capture_is_the_one_asked_for_with_the_knobs_of_the_default(desk):
    desk.ask('capture', {**BLOCK, 'slot': 7})
    desk.turn(1, 1, 0.875)
    desk.ask('userDefault', BLOCK)
    assert 'Index' not in desk.defaults.all()['HD2_AmpNAMLite/']['values']
    desk.ask('add', at(3, dsp=1, slot=7, engine='HD2_AmpNAMLite'))
    assert desk.block(24).values == [7, 0.875, 0.5]


def test_another_version_of_a_capture_keeps_the_knobs_it_has(desk):
    """To a Full: the only way between versions that goes by a new block."""
    full = desk.area.shown.models.find('HD2_AmpNAMA2Full')
    desk.defaults.put(name_of(full, 17), {'model': full.symbol, 'on': True, 'values': {'Drive': 0.875, 'Bass': 0.875}})
    made = []
    desk.ask('capture', {**BLOCK, 'slot': 7, 'engine': 'HD2_AmpNAMLite'})
    desk.turn(1, 1, 0.25)
    desk.area._change = lambda *makes: made.extend(makes)
    desk.area.rules.checked_version = lambda value: value
    desk.ask('version', {**BLOCK, 'slot': 7, 'engine': 'HD2_AmpNAMA2Full'})
    now = desk.preset
    for make in made:
        now = make(now).do(now)
    assert now.block(1).values == [7, 0.25, 0.5] and len(made) == 4     # (the model and the three it had: nothing of the default)


def test_a_looper(desk):
    desk.ask('add', at(1, symbol='HD2_Looper'))
    desk.turn(2, 0, 0.75)
    desk.ask('userDefault', desk.id(2))
    desk.ask('remove', desk.id(2))
    desk.ask('add', at(3, symbol='HD2_Looper'))
    assert desk.block(4).type == 'looper' and desk.block(4).values[0] == 0.75


def test_a_looper_only_the_floor_can_make_has_none(desk):
    desk.ask('add', at(1, symbol='HD2_LooperOne'))
    desk.ask('userDefault', desk.id(2))
    assert desk.said() == [NO_DEFAULT] and not desk.defaults.all()


def test_factory_default_takes_it_away_and_resets_the_block(desk):
    desk.turn(1, 1, 0.875)
    desk.ask('userDefault', BLOCK)
    desk.ask('factoryDefault', BLOCK)
    assert desk.said()[-1] == GONE.format('One') and desk.block(1).values == [0.5, 0.5, 3] and not desk.defaults.all()
    desk.ask('add', at(1, symbol='One'))
    assert desk.block(2).values == [0.125, 0.5, 3]
    desk.ask('factoryDefault', BLOCK)
    assert desk.said()[-1] == NOTHING


def test_what_is_no_block_is_refused(desk):
    for name in ('userDefault', 'factoryDefault'):
        for value in (None, {'dsp': 0, 'id': 'block9'}, {'dsp': 0, 'id': 'inputA'}):
            desk.ask(name, value)
    assert set(desk.said()) == {NO_BLOCK} and not desk.defaults.all() and not desk.sent()


def test_what_a_block_plays_for_a_moment_only_is_no_default(desk):
    desk.session.hooks.no_save.append(lambda: 'Not now.')
    desk.ask('userDefault', BLOCK)
    assert desk.said() == ['Not now.'] and not desk.defaults.all()


def test_it_is_there_at_the_next_start_and_a_full_disk_is_told(desk, tmp_path, monkeypatch):
    desk.ask('userDefault', BLOCK)
    assert UserDefaults(Choices(tmp_path)).all() == desk.defaults.all() != {}

    def full(changed):
        raise OSError('no room')
    monkeypatch.setattr(desk.choices, 'save', full)
    desk.turn(1, 1, 0.875)
    desk.ask('userDefault', BLOCK)
    assert desk.said()[-1] == NOT_ON_DISK


def test_an_ir_is_found_again_in_another_slot():
    known, ir = models(), models()[320]

    class Entry:
        def __init__(self, index, text):
            self.index, self.raw = index, {K.HASH: text.encode() + b'\0'}
    held = from_name(Entry(0, 'abc').raw[K.HASH])
    record = {'model': ir.symbol, 'on': True, 'values': {'Level': -3.0, 'Index': 9}, 'ir': held}
    start = start_of(record, ir, 19, known, [Entry(0, 'xyz'), Entry(5, 'abc')])
    assert start.slot == 6 and start.values == ((1, -3.0, 0),)
    assert start_of(record, ir, 19, known, [Entry(0, 'xyz')]).slot is None


def test_an_ir_block_starts_with_the_ir_of_the_default_or_the_one_asked_for(tmp_path):
    fake = floor(blobs())
    fake.irs = {0: ('Room', 'a' * 32), 4: ('Hall', 'b' * 32)}
    desk = Own(tmp_path, fake)
    entry = desk.session.view.irs[-1]
    ir = desk.area.shown.models[320]
    desk.defaults.put(name_of(ir, 19), {'model': ir.symbol, 'on': True, 'values': {'Level': -3.0}, 'ir': from_name(entry.raw[K.HASH])})
    desk.ask('model', {**BLOCK, 'symbol': ir.symbol})
    assert desk.block(1).values == [5, -3.0]
    desk.ask('add', at(1, symbol=ir.symbol, slot=1))
    assert desk.block(2).values == [1, -3.0]
    desk.ask('remove', desk.id(2))
    desk.defaults.put(name_of(ir, 19), {**desk.defaults.all()[name_of(ir, 19)], 'on': False})      # (so written in one piece)
    desk.ask('add', at(1, symbol=ir.symbol, slot=1))
    assert desk.block(2).values == [1, -3.0] and desk.block(2).ir_hash == 'a' * 32
    desk.session.close()


def test_what_does_not_fit_the_model_is_left_out():
    known = models()
    record = {'model': 'One', 'values': {'p0': math.inf, 'p1': '1', 'p2': 2.5, 'gone': 1.0}, 'cab': 'Nothing', 'cabValues': 5}
    assert start_of(record, known[10], 1, known, ()).values == ()
    assert start_of({'model': 'One', 'values': {'p0': 1, 'p2': 7}}, known[10], 1, known, ()).values == ((0, 1.0, 0), (2, 7, 0))
    for found in (None, [], {'a': 5}, {'a': {'model': 'One'}}, {'a': {'model': 5, 'values': {}}},
                  {'a': {'model': 'One', 'values': {'p0': math.nan}}}):
        assert checked(found) == {}


def test_settings_that_are_no_defaults_do_no_harm(desk):
    desk.choices.settings[KEY] = [1, 2]
    desk.ask('add', at(1, symbol='One'))
    assert desk.block(2).values[0] == 0.125 and not desk.said()


def test_a_restore_leaves_one_that_was_changed_since(desk):
    old, new, other = ({'model': 'One', 'on': True, 'values': {'p1': n}} for n in (0.1, 0.2, 0.3))
    desk.defaults.put('One/', other)
    assert 'changed' in desk.defaults.restore('One/', new, old) and desk.defaults.all()['One/'] == other
    assert desk.defaults.restore('One/', new, other) == '' == desk.defaults.restore('One/', new, other)
    assert desk.defaults.all()['One/'] == new


def test_every_block_of_real_presets_as_a_default_and_back():
    from hxhost import catalog
    from page_host import firmware
    known, seen = catalog.load(real_data.path_of('HX_EDIT_DIR'), firmware()), 0
    for file in real_data.preset_files()[::7]:
        for block in Preset.decode(file.read_bytes()).blocks():
            record = record_of(block, known)
            if record is None:
                continue
            assert json.loads(json.dumps(record)) == record
            model = known[block.model]
            start = start_of(record, model, block.kind, known, ())
            assert start.on == block.enabled and start.cab == (block.cab if block.cab >= 0 else None), (file.name, model.symbol)
            for half, values, ids in ((0, block.values, model.value_ids), (1, block.cab_values, known[block.cab].value_ids if block.cab >= 0 else ())):
                got = {n: value for n, value, of in start.values if of == half}
                assert got == {n: value for n, (value, name) in enumerate(zip(values, ids)) if not name.startswith('Index')}, (file.name, model.symbol)
            seen += 1
    assert seen > 100
