"""A block's values back to the model's own, from the page's request to the Floor and back by one undo."""
import pytest
from hxhost.area_clip import NO_BLOCK
from hxhost.area_defaults import NOT_KNOWN, NOTHING, DefaultsArea, reset
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed
from hxhost.userdefaults import UserDefaults
from test_area_edit import START, Desk
import real_data


class NoChoices:
    settings: dict = {}


class Defaults(Desk):
    def __init__(self):
        super().__init__()
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, DefaultsArea(self.area, UserDefaults(NoChoices()))])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def reset(self, id, dsp=0):
        self.ask('resetBlock', {'dsp': dsp, 'id': id})

    def model(self, grid):
        return self.area.shown.models[self.preset.block(grid).model]


@pytest.fixture
def desk():
    desk = Defaults()
    yield desk
    desk.session.close()


def test_all_values_go_back_in_one_step(desk):
    desk.session.ask(lambda: desk.session.set_value(1, 0, 0.875))
    desk.ask('set', {'dsp': 0, 'id': 'block0', 'key': '@enabled', 'value': False, 'phase': 'single'})
    before, steps = desk.preset, desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.reset('block0')
    assert not desk.said() and tuple(desk.preset.block(1).values) == desk.model(1).defaults
    assert set(desk.sent()) == {Ed.SET_VALUE}
    assert not desk.preset.block(1).enabled and desk.chain() == START
    assert [b.values for b in desk.preset.blocks() if b.grid != 1] == [b.values for b in before.blocks() if b.grid != 1]
    assert desk.session.view.undo.at == steps + 1
    desk.ask('undo')
    assert desk.preset.block(1).values == before.block(1).values and desk.session.view.undo.at == steps
    desk.ask('redo')
    assert tuple(desk.preset.block(1).values) == desk.model(1).defaults


def test_a_second_time_there_is_nothing_to_do(desk):
    desk.reset('block0')
    steps = desk.session.view.undo.at
    desk.fake.requests.clear()
    desk.reset('block0')
    assert desk.said() == [NOTHING] and not desk.sent() and desk.session.view.undo.at == steps


def test_the_cab_of_an_amp_goes_back_too(desk):
    desk.ask('model', {'dsp': 0, 'id': 'block0', 'symbol': 'Amp', 'cab': True})
    desk.session.ask(lambda: desk.session.set_value(1, 1, 0.875, half=1))
    desk.ask('select', {'dsp': 0, 'id': 'block0'})
    assert desk.preset.block(1).cab_values[1] == 0.875
    desk.reset('block0')
    assert tuple(desk.preset.block(1).cab_values) == desk.area.shown.models[60].defaults
    assert tuple(desk.preset.block(1).values) == desk.model(1).defaults


def test_a_capture_stays_the_one_it_is(desk):
    desk.ask('capture', {'dsp': 0, 'id': 'block0', 'slot': 7})
    desk.session.ask(lambda: desk.session.set_value(1, 1, 0.875))
    desk.reset('block0')
    assert list(desk.preset.block(1).values) == [7, 0.5, 0.5]


def test_assignments_stay(desk):
    grid = next(c.grid for c in desk.preset.controllers() if c.param is not None and desk.preset.block(c.grid))
    before = desk.preset.controllers()
    desk.reset(desk.session.view.ids.name_at(grid), grid // 20)
    assert desk.preset.controllers() == before


def test_what_is_no_block_is_refused(desk):
    for value in (None, {'dsp': 0, 'id': 'block9'}, {'dsp': 0, 'id': 'inputA'}, {'dsp': 0}):
        desk.ask('resetBlock', value)
    assert not desk.sent() and set(desk.said()) == {NO_BLOCK}


def test_a_model_that_is_not_known_is_left_alone(desk):
    del desk.area.shown.models.models[10]
    desk.reset('block0')
    assert desk.said() == [NOT_KNOWN] and not desk.sent()


def test_the_pages_are_told_that_it_can_be_asked(desk):
    assert desk.posts('state')[-1]['state']['canReset'] is True


def test_every_block_of_real_presets_can_be_reset():
    from hxhost import catalog
    from page_host import firmware
    models = catalog.load(real_data.path_of('HX_EDIT_DIR'), firmware())
    seen = 0
    for file in real_data.preset_files()[::7]:
        preset = Preset.decode(file.read_bytes())
        for block in preset.blocks():
            makes = reset(preset, block.grid, models)
            if makes is None:
                continue
            after = preset
            for make in makes:
                after = make(after).do(after)
            now, model = after.block(block.grid), models[block.model]
            for name, value, old, default in zip(model.value_ids, now.values, block.values, model.defaults):
                assert value == (old if name.startswith('Index') else pytest.approx(default)), (file.name, model.symbol, name)
            assert type(now.values) is type(block.values) and len(now.values) == len(block.values)
            assert reset(after, block.grid, models) == [], (file.name, model.symbol)
            seen += 1
    assert seen > 100
