"""One rule for the names that come in from files."""
import pytest
from hxhost.area_files import _floor_name
from hxhost.favfile import name_of
from hxhost.floornames import floor_name
from hxhost.irfile import ir_name


@pytest.mark.parametrize('given, there', [('Gr\u00f6\u00dfe', 'Grosse'), ('Gro\u0308\u00dfe', 'Grosse'), ('Caf\u00e9 \u0141\u00f8ud', 'Cafe Loud'), ('Set\u2122', 'Set'), ('Bob\u2019s', "Bob's"),
                                          ('Lead \u65e5\u672c', 'Lead ??'), ('Plain ~1', 'Plain ~1'), ('a\tb', 'a?b')])
def test_a_letter_loses_only_its_accent_everywhere_alike(given, there):
    assert floor_name(given) == there
    assert _floor_name(given) == ir_name(f'C:/in/{given}.wav') == name_of({'meta': {'name': given}}) == there[:16].strip()
