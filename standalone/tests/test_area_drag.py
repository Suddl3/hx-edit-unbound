"""Blocks dragged between others and copied by dragging, from the page's request to the Floor and back by one undo."""
import pytest
from hxhost import area_clip as C
from hxhost import edits
from hxhost.area_drag import NOT_THERE, DragArea
from hxhost.area_edit import NO_PLACE, ONE_LOOPER
from hxhost.pages import Pages
from hxhost.protocol import Ed
from test_area_clip import Clipped, undone
from test_area_edit import START, at


class Dragged(Clipped):
    def __init__(self):
        super().__init__()
        self.drag = DragArea(self.area, self.clip)
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, self.clip, self.drag])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def id(self, grid):
        return self.session.view.ids.name_at(grid)

    def go(self, what, grid, place, **more):
        dsp = grid // 20
        self.ask('move', {'what': what, 'dsp': dsp, 'id': self.id(grid), 'lane': 0, 'place': place, **more})

    def fill(self):
        """Lane A of path 1 full."""
        for place, symbol in ((1, 'Two'), (3, 'Three'), (5, 'Four'), (6, 'One'), (7, 'Two')):
            self.ask('add', at(place, symbol=symbol))
        self.fake.requests.clear()
        assert len([g for g in self.chain() if g < 9]) == 8 and not self.said()


@pytest.fixture
def desk():
    desk = Dragged()
    assert desk.chain() == START
    yield desk
    desk.session.close()


def owned(preset):
    """What each assignment moves, by the model of its block: the same after a move."""
    return sorted((preset.block(c.grid).model, str(c.param)) for c in preset.controllers() if preset.block(c.grid))


@pytest.mark.parametrize('grid, place, chain, commands', [
    (1, 4, {3: 'Delay', 4: 'One', 5: 'Amp'}, 1),                  # before the amp: the place there is free
    (5, 2, {1: 'One', 3: 'Amp', 4: 'Delay'}, 2),                  # before the delay, which goes one on
    (1, 5, {3: 'Delay', 4: 'Amp', 5: 'One'}, 2)])                 # behind the amp, which goes one back
def test_within_a_lane_the_blocks_between_close_up(desk, grid, place, chain, commands):
    before = desk.preset
    desk.go('insert', grid, place)
    assert desk.chain() == {**chain, 22: 'Two', 33: 'Three'} and not desk.said()
    assert desk.sent() == [Ed.MOVE_BLOCK] * commands + [Ed.SELECT_BLOCK] and owned(desk.preset) == owned(before)
    after = desk.chain()
    undone(desk, before)
    desk.ask('redo')
    assert desk.chain() == after


@pytest.mark.parametrize('grid, place, order', [(1, 3, 'Two Delay One Three Amp Four One Two'), (8, 0, 'Two One Two Delay Three Amp Four One'),
                                                (1, 8, 'Two Delay Three Amp Four One Two One')])
def test_in_a_full_lane_they_change_places_in_one_write(desk, grid, place, order):
    desk.fill()
    before = desk.preset
    at_ = desk.session.view.undo.at
    desk.go('insert', grid, place)
    assert [desk.chain()[g] for g in range(1, 9)] == order.split() and desk.sent() == [Ed.WRITE_BUFFER, Ed.SELECT_BLOCK]
    assert owned(desk.preset) == owned(before)
    undone(desk, before, at_ + 1)


@pytest.mark.parametrize('grid, place', [(3, 2), (3, 3), (1, 0)])
def test_beside_itself_nothing_happens(desk, grid, place):
    desk.go('insert', grid, place)
    assert desk.chain() == START and not desk.sent() and not desk.said() and not desk.session.view.undo.at


def test_into_the_other_path_the_others_there_make_room(desk):
    before = desk.preset
    desk.go('insert', 3, 1, to=1)
    assert desk.chain() == {1: 'One', 5: 'Amp', 22: 'Delay', 23: 'Two', 33: 'Three'} and not desk.said()
    undone(desk, before)


def test_a_full_lane_of_the_other_path_is_told(desk):
    desk.fill()
    had, at_ = desk.chain(), desk.session.view.undo.at
    desk.go('insert', 22, 3, to=0)
    assert desk.said() == [NO_PLACE] and desk.chain() == had and desk.session.view.undo.at == at_
    desk.go('copy', 1, 3)
    assert desk.said() == [NO_PLACE] * 2 and desk.chain() == had


def test_a_copy_to_an_empty_place_and_between_two(desk):
    before = desk.preset
    desk.go('copy', 3, 6)
    assert desk.chain() == {**START, 7: 'Delay'} and desk.preset.block(7).values == before.block(3).values
    assert desk.session.view.selected == 7
    undone(desk, before)
    desk.go('copy', 1, 2)
    assert desk.chain() == {1: 'One', 3: 'One', 4: 'Delay', 5: 'Amp', 22: 'Two', 33: 'Three'}
    undone(desk, before)
    desk.go('copy', 1, 1, to=1)
    assert desk.chain() == {**START, 22: 'One', 23: 'Two'}


def test_a_copy_by_dragging_takes_the_assignments_along(desk):
    held = lambda grid: [(c.source, c.param, c.low, c.high) for c in desk.preset.controllers() if c.grid == grid]
    before, wanted = desk.preset, held(1)
    desk.go('copy', 1, 6)
    assert held(7) == held(1) == wanted != [] and not desk.said()
    undone(desk, before)


def test_a_copy_by_dragging_leaves_what_edit_copy_keeps(desk):
    desk.edit('copy', 3)
    desk.go('copy', 1, 6)
    desk.edit('paste', 22)
    assert desk.chain() == {**START, 7: 'One', 22: 'Delay'}


def test_the_rules_of_paste_hold_for_a_copy(desk):
    desk.ask('add', at(1, symbol='HD2_Looper'))
    desk.go('copy', 2, 6)
    assert desk.said() == [ONE_LOOPER]
    desk.go('insert', 2, 5)                               # (the one there is may move)
    assert 'HD2_LooperMono' in desk.chain().values() and len(desk.said()) == 1
    for _ in range(3):
        desk.go('copy', next(g for g, n in desk.chain().items() if n == 'Amp'), 8)
    assert 'Not enough room on DSP 1' in desk.said()[-1] and list(desk.chain().values()).count('Amp') < 4


def test_a_block_does_not_move_to_a_path_without_room(desk):
    desk.go('copy', 5, 3, to=1)
    for _ in range(3):
        desk.go('copy', next(g for g, n in desk.chain().items() if n == 'Amp' and g > 20), 8, to=1)
    had, at_ = desk.chain(), desk.session.view.undo.at
    assert 'Not enough room on DSP 2' in desk.said()[-1]
    desk.go('insert', 5, 0, to=1)
    assert 'Not enough room on DSP 2' in desk.said()[-1] and desk.chain() == had and desk.session.view.undo.at == at_


def test_the_nam_fulls_rules(desk):
    desk.ask('remove', {'dsp': 1, 'id': 'block0'})
    desk.session.ask(lambda: desk.area.change(desk.area._block(2, 'HD2_AmpNAMA2Full', False, "")))
    desk.until(lambda: 2 in desk.chain())
    desk.go('copy', 2, 6)
    assert desk.said() == [C.NOT_FULL]
    had = desk.chain()
    for what in ('copy', 'insert'):
        desk.go(what, 1, 3, to=1)
        assert 'nothing else goes on path 2' in desk.said()[-1] and desk.chain() == had


@pytest.mark.parametrize('value', [{'place': 9}, {'place': True}, {'lane': 2}, {'to': 2}, {'id': 'inputA'}, {'id': 'block77'}, {'place': None}])
def test_what_is_no_place_or_no_block_changes_nothing(desk, value):
    for what in ('insert', 'copy'):
        desk.ask('move', {'what': what, 'dsp': 0, 'id': 'block0', 'lane': 0, 'place': 3, **value})
    assert desk.said() == [NOT_THERE] * 2 and desk.chain() == START and not desk.sent()


def test_two_that_change_places_keep_what_moves_them(desk):
    before = desk.preset
    edit = edits.swap(before, 1, 3)
    after = edit.do(before)
    assert (after.block(1), after.block(3)) != (before.block(1), before.block(3)) and owned(after) == owned(before)
    assert [(s.bypass[1], s.bypass[3]) for s in after.snapshots()] == [(s.bypass[3], s.bypass[1]) for s in before.snapshots()]
    assert edits.swap(after, 3, 1).do(after) == before == edit.undo(after)
