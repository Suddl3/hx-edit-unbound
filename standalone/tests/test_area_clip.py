"""The clipboard's requests, from the menu to the Floor and back by one undo."""
import preset_samples as samples
import pytest
from hxhost import area_clip as A
from hxhost import edits_route as R
from hxhost.area_clip import ClipArea
from hxhost.area_edit import NO_PLACE, ONE_LOOPER
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed
from test_area_edit import START, Desk, at


class Clipped(Desk):
    def __init__(self):
        super().__init__()
        self.clip = ClipArea(self.area)
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, self.clip])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()

    def edit(self, what, grid=None):
        if grid is not None:
            self.session.ask(lambda: self.session.select(grid))
        self.ask('edit', {'what': what})


@pytest.fixture
def desk():
    desk = Clipped()
    yield desk
    desk.session.close()


def undone(desk, before, steps=1):
    """One undo brings all of it back."""
    assert desk.session.view.undo.at == steps
    desk.ask('undo')
    assert desk.session.view.undo.at == steps - 1
    assert [(b.grid, b.model, b.values, b.enabled) for b in desk.preset.blocks()] == \
        [(b.grid, b.model, b.values, b.enabled) for b in before.blocks()]
    assert desk.preset.controllers() == before.controllers()


def test_a_block_pasted_over_another_keeps_its_values(desk):
    before = desk.preset
    desk.edit('copy', 3)
    assert not desk.said() and desk.session.view.undo.at == 0
    desk.edit('paste', 1)
    assert desk.chain() == {**START, 1: 'Delay'}
    assert (desk.preset.block(1).values, desk.preset.block(1).enabled) == (before.block(3).values, before.block(3).enabled)
    undone(desk, before)
    desk.ask('redo')
    assert desk.chain() == {**START, 1: 'Delay'}


def test_the_copy_does_not_change_with_the_block_and_goes_into_another_preset(desk):
    held = desk.preset.block(3).values
    desk.edit('copy', 3)
    desk.session.ask(lambda: desk.session.set_value(3, 1, 0.875))
    desk.ask('preset', 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    desk.edit('paste', 1)
    assert desk.chain()[1] == 'Delay' and desk.preset.block(1).values == held


def test_a_copied_block_brings_its_assignments(desk):
    before = desk.preset
    held = [(c.source, c.param, c.low, c.high) for c in before.controllers() if c.grid == 1]
    desk.edit('copy', 1)
    desk.edit('pasteAfter')
    assert desk.chain()[2] == 'One' and held == [(c.source, c.param, c.low, c.high) for c in desk.preset.controllers() if c.grid == 2] != []
    undone(desk, before)
    desk.edit('cut', 1)
    desk.edit('paste', 3)
    assert held == [(c.source, c.param, c.low, c.high) for c in desk.preset.controllers() if c.grid == 3] and not desk.said()


def test_assignments_without_room_are_told(desk, monkeypatch):
    real = A.edits_clip.paste
    monkeypatch.setattr(A.edits_clip, 'paste', lambda *a: (real(*a)[0], 2))
    desk.edit('copy', 1)
    desk.edit('pasteAfter')
    assert desk.chain()[2] == 'One' and desk.said() == [A.NO_ROOM_FOR.format(2)]


def test_before_and_after(desk):
    before = desk.preset
    desk.edit('copy', 1)
    desk.edit('pasteBefore', 3)
    assert desk.chain() == {1: 'One', 3: 'One', 4: 'Delay', 5: 'Amp', 22: 'Two', 33: 'Three'}
    undone(desk, before)
    desk.edit('pasteAfter', 3)
    assert desk.chain() == {**START, 4: 'One'}
    undone(desk, before)


def test_after_the_last_place_the_others_go_left_and_a_full_lane_is_told(desk):
    desk.ask('move', {'dsp': 0, 'id': 'block2', 'lane': 0, 'place': 7})
    desk.edit('copy', 1)
    desk.edit('pasteAfter', 8)
    assert (desk.chain()[7], desk.chain()[8]) == ('Amp', 'One')
    for _ in range(4):
        desk.edit('pasteAfter', 8)
    assert len([g for g in desk.chain() if g < 9]) == 8 and not desk.said()
    desk.edit('pasteBefore', 1)
    assert desk.said() == [NO_PLACE] and desk.session.view.undo.at == 6


@pytest.mark.parametrize('what', ['paste', 'pasteBefore', 'pasteAfter'])
def test_at_the_input_and_the_output(desk, what):
    desk.edit('copy', 5)
    desk.edit(what, 0)
    assert (desk.chain()[1], desk.chain()[2]) == ('Amp', 'One')
    desk.ask('undo')
    desk.edit(what, 9)
    assert desk.chain() == {**START, 8: 'Amp'}


def test_a_cut_block_goes_and_comes_back_elsewhere(desk):
    before = desk.preset
    desk.edit('cut', 3)
    assert desk.chain() == {g: n for g, n in START.items() if g != 3}
    desk.edit('pasteAfter', 22)
    assert desk.chain()[23] == 'Delay' and desk.preset.block(23).values == before.block(3).values
    desk.ask('undo')
    undone(desk, before)


def test_all_blocks_go_in_one_step(desk):
    before = desk.preset
    desk.edit('clearAll')
    assert desk.chain() == {} and desk.sent() == [Ed.WRITE_BUFFER]
    undone(desk, before)
    desk.ask('redo')
    desk.edit('clearAll')
    assert desk.said() == [A.NO_BLOCKS]


@pytest.mark.parametrize('what, grid, words', [('paste', 1, A.NO_CLIP), ('copy', 2, A.NO_BLOCK), ('cut', 2, A.NO_BLOCK),
                                               ('pasteSnapshot', 1, A.NO_SNAPSHOT)])
def test_what_cannot_be_done_is_said_and_changes_nothing(desk, what, grid, words):
    desk.edit(what, grid)
    assert desk.said() == [words] and desk.sent() == [Ed.SELECT_BLOCK] and desk.chain() == START


def test_not_on_a_split(desk):
    desk.edit('copy', 1)
    desk.edit('paste', 30)
    assert desk.said() == [A.NOT_THERE] and desk.chain() == START


def test_no_room_on_the_dsp(desk):
    desk.edit('copy', 5)
    for _ in range(3):
        desk.edit('pasteAfter', 5)
    assert 'Not enough room on DSP 1' in desk.said()[-1] and list(desk.chain().values()).count('Amp') < 4


def test_one_looper(desk):
    desk.ask('add', at(1, symbol='HD2_Looper'))
    assert desk.chain()[2] == 'HD2_LooperMono', desk.said()
    desk.edit('copy', 2)
    desk.edit('paste', 3)
    assert desk.said() == [ONE_LOOPER]
    desk.edit('paste', 2)
    assert len(desk.said()) == 1


def test_the_nam_fulls_rules(desk):
    desk.ask('remove', {'dsp': 1, 'id': 'block0'})
    desk.edit('copy', 1)
    desk.session.ask(lambda: desk.area.change(desk.area._block(2, 'HD2_AmpNAMA2Full', False, '')))
    desk.edit('copy', 2)
    assert desk.said() == [A.NOT_FULL]
    had = desk.chain()
    desk.edit('pasteAfter', 20)
    assert 'nothing else goes on path 2' in desk.said()[-1] and desk.chain() == had


def test_a_snapshot_copied_and_pasted_is_one_step(desk):
    desk.ask('set', {'dsp': 0, 'id': 'block0', 'key': '@enabled', 'value': False, 'phase': 'single'})
    was = desk.preset
    desk.edit('copySnapshot')
    desk.ask('snapshot', 1)
    before = desk.preset
    held = was.snapshots()[0].bypass
    assert before.snapshots()[1].bypass != held
    desk.edit('pasteSnapshot')
    assert desk.preset.current_snapshot == 1 and desk.preset.snapshots()[1].bypass == held
    at_ = desk.session.view.undo.at
    desk.ask('undo')
    assert desk.session.view.undo.at == at_ - 1 and desk.preset.snapshots()[1].bypass == before.snapshots()[1].bypass
    assert Preset.decode(desk.fake.buffer).current_snapshot == 1


def test_a_snapshot_chosen_and_copied_or_pasted_at_once_is_that_one(desk):
    """As the menu of a snapshot that is not on asks: one after the other, no answer waited for."""
    desk.ask('set', {'dsp': 0, 'id': 'block0', 'key': '@enabled', 'value': False, 'phase': 'single'})
    off = desk.preset.snapshots()[0].bypass

    def together(index, what):
        for name, value in (('snapshot', index), ('edit', {'what': what})):
            desk.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})
        desk.session.ask(lambda: None)
        desk.until(lambda: desk.preset.current_snapshot == index)
    together(1, 'copySnapshot')
    on = desk.preset.snapshots()[1].bypass
    assert on != off
    together(2, 'pasteSnapshot')
    desk.until(lambda: desk.preset.snapshots()[2].bypass == on)
    together(0, 'pasteSnapshot')
    desk.until(lambda: desk.preset.snapshots()[0].bypass == on)
    assert not desk.said() and Preset.decode(desk.fake.buffer).snapshots()[0].bypass == on
    desk.ask('undo')
    assert desk.preset.snapshots()[0].bypass == off and desk.preset.current_snapshot == 0


def test_a_snapshot_of_another_preset_is_not_pasted(desk):
    desk.edit('copySnapshot')
    desk.ask('preset', 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    desk.edit('pasteSnapshot')
    assert desk.said() == [A.NO_SNAPSHOT] and Ed.PASTE_SNAPSHOT not in desk.sent()


def test_a_refused_snapshot_paste_leaves_no_step(desk):
    desk.edit('copySnapshot')
    desk.fake.refuse(Ed.PASTE_SNAPSHOT)
    desk.edit('pasteSnapshot')
    assert desk.said() and desk.session.view.undo.at == 0 and desk.chain() == START


@pytest.mark.parametrize('what', ['cut', 'clearAll'])
def test_a_change_is_never_shown_without_its_undo(desk, what):
    """Not even when an area has something of its own to show before the Floor's result is read."""
    shown, start, told = [], len(desk.preset.blocks()), desk.session._on_change
    desk.session._on_change = lambda view: (shown.append((len(view.preset.blocks()), view.undo.can_undo)), told(view))
    chain = desk.session.chain
    desk.session.chain = lambda steps: (chain(steps), desk.session._on_change(desk.session.view), desk.session.show_again())
    desk.edit(what, 3)
    after = [can for blocks, can in shown if blocks < start]
    assert after and all(after)


def picked(desk, what, place, lane=0, **more):
    desk.ask('edit', {'what': what, 'at': {'dsp': 0, 'lane': lane, 'place': place, **more}})


def test_a_paste_goes_to_the_empty_place_the_page_shows_picked(desk):
    before = desk.preset
    desk.edit('copy', 3)
    picked(desk, 'paste', 4)                              # (the selected block stays as it is)
    assert desk.chain() == {**START, 5: 'Delay'}
    undone(desk, before)


@pytest.mark.parametrize('what', ['paste', 'pasteBefore', 'pasteAfter'])
def test_a_paste_at_a_pick_between_two_blocks_makes_room(desk, what):
    before = desk.preset
    desk.edit('copy', 5)
    picked(desk, what, 2, insert=True)                    # before the Delay at place 2 of lane A
    assert desk.chain() == {**START, 3: 'Amp', 4: 'Delay'}
    undone(desk, before)


@pytest.mark.parametrize('at', [5, {'dsp': 2, 'lane': 0, 'place': 1}, {'dsp': 0, 'lane': 0, 'place': 8}, {'dsp': 0, 'lane': True, 'place': 1}, {}])
def test_a_pick_that_is_no_place_pastes_nothing(desk, at):
    desk.edit('copy', 3)
    desk.ask('edit', {'what': 'paste', 'at': at})
    assert desk.chain() == START and desk.said() == [A.NOT_THERE]


def pick(desk, dsp, id):
    desk.ask('select', {'dsp': dsp, 'id': id})


def ends(desk):
    return [(way.inputs, way.outputs, way.split, way.join) for way in desk.preset.routing()]


def test_an_inputs_settings_go_to_another_input_in_one_step(desk):
    was = desk.preset
    assert (was.routing()[0].inputs[0].source, was.routing()[1].inputs[0].source) == (1, 0)
    pick(desk, 0, 'inputA')
    desk.edit('copy')
    pick(desk, 1, 'inputA')
    desk.edit('paste')
    source, target = (way.inputs[0] for way in desk.preset.routing())
    assert (target.source, target.values) == (source.source, source.values) and not desk.said()
    assert desk.sent().count(Ed.WRITE_BUFFER) == 1 and Ed.SET_VALUE not in desk.sent()
    desk.edit('paste')
    assert desk.said() == [A.ALIKE]
    undone(desk, was)
    assert desk.preset.routing() == was.routing()


def test_a_mixers_and_a_splits_settings_are_theirs(desk):
    before = ends(desk)
    pick(desk, 1, 'join')
    desk.edit('copy')
    pick(desk, 1, 'outputA')
    desk.edit('paste')
    pick(desk, 1, 'split')
    desk.edit('paste')
    desk.edit('pasteAfter', 1)
    assert desk.said() == [A.NOT_ITS_KIND.format('a mixer')] * 3 and ends(desk) == before


def test_a_cut_of_an_end_is_refused(desk):
    before = ends(desk)
    pick(desk, 0, 'outputA')
    desk.edit('cut')
    assert desk.said() == [A.NOT_CUT] and ends(desk) == before


def test_path_2s_output_does_not_lead_to_path_2(desk):
    desk.session.ask(lambda: desk.session.edit(R.set_output(desk.preset, 9, 2)))
    pick(desk, 0, 'outputA')
    desk.edit('copy')
    before = desk.preset.routing()[1]
    pick(desk, 1, 'outputA')
    desk.edit('paste')
    assert desk.said() == [A.NOT_FROM_HERE] and desk.preset.routing()[1] == before


def test_a_block_copied_after_an_end_is_what_is_pasted(desk):
    pick(desk, 0, 'inputA')
    desk.edit('copy')
    desk.edit('copy', 3)
    desk.edit('paste', 1)
    assert desk.chain()[1] == 'Delay' and not desk.said()


def test_a_splits_type_and_values_go_to_another_split():
    parts = samples.sections()
    parts[0] = samples.chain({}, topology=1, split=2, join=6)
    parts[0][22][10][20][15].update({8: 20, 7: samples.values(0.25, 0.75)})
    preset = Preset.decode(samples.blob(parts))
    after = preset
    for edit in R.paste_end(preset, R.copy_end(preset, 10, 0), 30, 0):
        after = edit.do(after)
    source, target = (way.split for way in Preset.decode(after.encode()).routing())
    assert (target.model, target.values) == (source.model, source.values)
    assert target.place == preset.routing()[1].split.place


def test_the_values_go_too_where_the_type_is_the_same_already(desk):
    was = desk.preset
    level = was.routing()[0].outputs[0].values[1] - 7.5
    desk.session.ask(lambda: desk.session.set_value(9, 1, level))
    pick(desk, 0, 'outputA')
    desk.edit('copy')
    pick(desk, 1, 'outputA')
    desk.session.ask(lambda: desk.session.edit(R.set_output(desk.preset, 9 + 20, was.routing()[0].outputs[0].target)))
    desk.edit('paste')
    assert not desk.said() and desk.preset.routing()[1].outputs[0].values[1] == pytest.approx(level)


def test_an_end_that_leads_elsewhere_for_a_moment_is_not_copied(desk):
    desk.session.hooks.no_save.append(lambda: 'Not while measuring.')
    pick(desk, 0, 'inputA')
    desk.edit('copy')
    desk.edit('paste')
    assert desk.said() == ['Not while measuring.', A.NO_CLIP]
