"""The place of a preset in words, as the presets are numbered here."""
import pytest

from hxhost import placeword
from hxhost.choices import Choices
from hxhost.presetstore import ranges, spoken, where


@pytest.fixture
def choices(tmp_path):
    yield Choices(tmp_path)
    placeword.follow({})


def test_the_choice_counts_at_once_and_from_the_next_start_on(choices, tmp_path):
    assert [placeword.place_word(n) for n in (0, 1, 127)] == ['000', '001', '127']
    choices.save({'presetNumbering': 'bank'})
    assert [placeword.place_word(n) for n in (0, 1, 127)] == ['01A', '01B', '32D']
    placeword.follow({})
    Choices(tmp_path)
    assert placeword.place_word(1) == '01B'
    choices.save({'presetNumbering': None})
    assert placeword.place_word(1) == '001'


def test_lists_of_places(choices):
    assert (spoken([(0, 95), (1, 0)], ('ONE',)), where((0, 5), ('ONE',)), ranges([3, 10, 11, 12])) == ('095 in ONE, 000 in setlist 2', 'ONE 005', '003, 010-012')
    choices.save({'presetNumbering': 'bank'})
    assert (spoken([(0, 95), (1, 0)], ('ONE',)), where((0, 5), ('ONE',)), ranges([3, 10, 11, 12])) == ('24D in ONE, 01A in setlist 2', 'ONE 02B', '01D, 03C-04A')


@pytest.mark.parametrize('told, bank', [
    ('Measuring 012 Loud 005, snapshot 2\u2026', 'Measuring 04A Loud 005, snapshot 2\u2026'), ('Preset 005 did not load.', 'Preset 02B did not load.'),
    ('Reading the output level of 000, snapshot 1\u2026', 'Reading the output level of 01A, snapshot 1\u2026'), ('Applying to 127 Preset 001\u2026', 'Applying to 32D Preset 001\u2026'),
    ('Undoing 003 X\u2026', 'Undoing 01D X\u2026'), ('The preset 006 "Y" is on.', 'The preset 02C "Y" is on.'),
    ('Preset 001 is not the one that was measured (preset 006 "Preset 009" now); stop.', 'Preset 01B is not the one that was measured (preset 02C "Preset 009" now); stop.'),
    ('Preset 001 is not the one Level changed (preset 006 now); stop.', 'Preset 01B is not the one Level changed (preset 02C now); stop.'), ('Set to 100 Hz in 012 steps.', 'Set to 100 Hz in 012 steps.')])
def test_the_words_of_the_shared_levels_flow(choices, told, bank):
    assert placeword.renumbered(told) == told
    choices.save({'presetNumbering': 'bank'})
    assert placeword.renumbered(told) == bank
