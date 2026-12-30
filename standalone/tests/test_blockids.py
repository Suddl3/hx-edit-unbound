from hxhost import edits
from hxhost.blockids import BlockIds
from hxhost.preset import Preset
from preset_samples import blob, block, chain, sections


def made(places):
    parts = sections()
    parts.update({0: chain(places, topology=int(any(g > 10 for g in places))), 1: chain({1: block(9, 0.1)}), 3: {7: 2, 8: [None] * 13},
                  4: [None] * 20})
    return Preset.decode(blob(parts))


def names(ids):
    return {grid: ids.name_at(grid) for grid, _ in ids.numbers}


def test_a_loaded_preset_is_numbered_by_lane_and_place_on_each_path():
    ids = BlockIds.of(made({2: block(1, 0.1), 5: block(2, 0.2), 13: block(3, 0.3)}))
    assert names(ids) == {2: 'block0', 5: 'block1', 13: 'block2', 21: 'block0'}
    assert ids.grid_of(0, 'block2') == 13 and ids.grid_of(1, 'block0') == 21 and ids.grid_of(1, 'block1') is None


def test_a_moved_block_keeps_its_name_and_the_others_theirs():
    before = made({2: block(1, 0.1), 5: block(2, 0.2)})
    after = edits.move(before, 2, 7).do(before)
    ids = BlockIds.of(before).follow(before, after)
    assert names(ids) == {7: 'block0', 5: 'block1', 21: 'block0'}
    assert names(ids.follow(after, before)) == names(BlockIds.of(before))


def test_equal_blocks_are_not_mixed_up_when_one_moves():
    before = made({2: block(1, 0.1), 3: block(1, 0.1)})
    after = edits.move(before, 2, 7).do(before)
    assert names(BlockIds.of(before).follow(before, after)) == {7: 'block0', 3: 'block1', 21: 'block0'}


def test_blocks_that_changed_places_keep_their_names():
    before, after = made({2: block(1, 0.1), 3: block(2, 0.2)}), made({2: block(2, 0.2), 3: block(1, 0.1)})
    assert names(BlockIds.of(before).follow(before, after)) == {2: 'block1', 3: 'block0', 21: 'block0'}


def test_a_changed_block_keeps_its_name_a_new_one_takes_the_lowest_free():
    before = made({2: block(1, 0.1), 5: block(2, 0.2), 6: block(3, 0.2)})
    without = edits.clear(before, 2).do(before)
    ids = BlockIds.of(before).follow(before, without)
    assert names(ids) == {5: 'block1', 6: 'block2', 21: 'block0'}
    changed = made({5: block(8, 0.5), 6: block(3, 0.2), 8: block(4, 0.4)})
    assert names(ids.follow(without, changed)) == {5: 'block1', 6: 'block2', 8: 'block0', 21: 'block0'}
