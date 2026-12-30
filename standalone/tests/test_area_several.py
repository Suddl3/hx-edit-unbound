"""Several blocks of the chain cleared at once, from the page's request to the Floor and back by one undo."""
import pytest
from hxhost import area_several as S
from hxhost.area_several import SeveralArea
from hxhost.pages import Pages
from hxhost.protocol import Ed
from test_area_edit import START, Desk


class Several(Desk):
    def __init__(self):
        super().__init__()
        self.several = SeveralArea(self.area)
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, self.several])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    @property
    def shown(self):
        return self.pages._state(self.session.view)[0]

    def picked(self, *grids):
        """The page's words for the blocks at these places."""
        ids = {b.grid: self.session.view.ids.name_at(b.grid) for b in self.preset.blocks()}
        models = {(b['dsp'], b['id']): b['model'] for b in self.shown['blocks']}
        return [{'dsp': g // 20, 'id': ids[g], 'model': models[g // 20, ids[g]]} for g in grids]

    def clear(self, *grids, **other):
        self.ask('remove', {'what': 'several', 'loads': self.shown['loads'], 'blocks': self.picked(*grids), **other})


@pytest.fixture
def desk():
    desk = Several()
    yield desk
    desk.session.close()


def rest(*gone):
    return {grid: name for grid, name in START.items() if grid not in gone}


def test_the_page_is_told_that_it_may(desk):
    assert desk.posts('state')[-1]['state']['canPickSeveral'] is True


# (3 has a controller; 33 is the only block of path 2's lane B)
@pytest.mark.parametrize('grids', [(1, 5), (5, 3, 1), (3, 22), (22, 33), (1, 33), tuple(START)])
def test_they_go_in_one_step_and_come_back_in_one(desk, grids):
    before = desk.preset
    desk.clear(*grids)
    assert desk.chain() == rest(*grids) and not desk.said()
    assert desk.sent() == [Ed.WRITE_BUFFER] and desk.session.view.undo.at == 1
    assert not any(c.grid in grids for c in desk.preset.controllers())
    desk.ask('undo')
    assert desk.session.view.undo.at == 0 and not desk.session.view.undo.can_undo
    assert [(b.grid, b.model, b.values, b.enabled) for b in desk.preset.blocks()] == \
        [(b.grid, b.model, b.values, b.enabled) for b in before.blocks()]
    assert desk.preset.controllers() == before.controllers() and desk.preset.routing() == before.routing()
    desk.ask('redo')
    assert desk.chain() == rest(*grids)


def test_one_block_goes_as_ever(desk):
    desk.ask('remove', {'dsp': 0, 'id': 'block0'})
    assert desk.chain() == rest(1) and desk.sent() == [Ed.CLEAR_BLOCK]


def test_a_block_that_is_no_longer_there_or_another_by_now_clears_nothing(desk):
    first, second = desk.picked(1, 5)
    for blocks in ([first, {**second, 'id': 'block9'}], [first, {**second, 'model': 'Delay'}], [first, {**second, 'id': 'inputA'}],
                   [first, first], [first], [], None, [first, 'block1'], [first, {**second, 'dsp': 7}]):
        desk.lines.clear()
        desk.clear(blocks=blocks)
        assert desk.said() == [S.CHANGED], blocks
    assert desk.chain() == START and desk.sent() == []


def test_a_preset_loaded_meanwhile_loses_nothing(desk):
    asked = {'what': 'several', 'loads': desk.shown['loads'], 'blocks': desk.picked(1, 5)}
    desk.ask('preset', 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    had = desk.chain()
    desk.ask('remove', asked)
    assert desk.said() == [S.CHANGED] and desk.chain() == had


def with_full(desk):
    """A NAM A2 Full at 2 and its engine at 21, alone on path 2."""
    for name in ('block0', 'block1'):
        desk.ask('remove', {'dsp': 1, 'id': name})
    new = desk.area._block
    desk.session.ask(lambda: desk.area.change(new(2, 'HD2_AmpNAMA2Full', False, '')))
    desk.session.ask(lambda: desk.session.chain([new(21, 'HD2_AmpNAMEngine', False, '')(desk.preset)]))
    desk.until(lambda: desk.chain().get(21) == 'HD2_AmpNAMEngine')
    desk.fake.requests.clear()


def test_a_nam_full_takes_its_engine_with_it_and_undo_brings_both(desk):
    with_full(desk)
    had = desk.chain()
    desk.clear(1, 2)
    assert desk.chain() == {3: 'Delay', 5: 'Amp'} and desk.sent() == [Ed.WRITE_BUFFER]
    desk.ask('undo')
    assert desk.chain() == had


def test_the_engine_stays_with_its_full(desk):
    with_full(desk)
    had = desk.chain()
    desk.clear(1, 21)
    assert desk.chain() == had and len(desk.said()) == 1
    desk.clear(1, 2, 21)
    assert desk.chain() == {3: 'Delay', 5: 'Amp'}
