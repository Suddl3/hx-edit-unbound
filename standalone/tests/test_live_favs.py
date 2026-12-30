"""live/favs1.py on the made-up Floor: it leaves everything as it was, also when the Floor surprises it."""
import pytest
from fakefloor import FAST
from fakefloor.favourites import made_favourite
from hxhost.protocol import Ed, Lib
from made_models import blobs
from made_up import floor
from test_live_edits import script


def made():
    fake = floor(blobs())
    fake.favourites = [("Own one", made_favourite(380)), ("Own two", made_favourite(13, 4))]
    fake.setlists[2] = "TEMPLATES"
    return fake


def left(fake):
    return list(fake.favourites), list(fake.setlists), dict(fake.irs)


def test_everything_is_put_back(tmp_path, capsys):
    fake = made()
    before = left(fake)
    script('favs1').run(fake.transport(FAST), tmp_path)
    out = capsys.readouterr().out
    assert 'FAIL' not in out and out.count('ok ') >= 18, out
    assert left(fake) == before and list(tmp_path.iterdir())


@pytest.mark.parametrize("command", [Lib.FAVOURITE_RENAME, Lib.RENAME_SETLIST, Lib.IR_RENAME])
def test_a_surprise_stops_it_with_the_owners_as_they_were(tmp_path, command):
    fake = made()
    before = left(fake)
    fake.serve(2, command, lambda p: None)          # (says yes and does nothing)
    live = script('favs1')
    with pytest.raises(live.Failed):
        live.run(fake.transport(FAST), tmp_path)
    assert left(fake) == before


def test_an_owners_entry_changed_meanwhile_stops_before_the_names(tmp_path):
    fake = made()
    use = fake.favourite_commands._use

    def surprise(p):
        fake.favourites[0] = ("Changed", fake.favourites[0][1])
        use(p)
    fake.serve(6, Ed.USE_FAVOURITE, surprise)
    live = script('favs1')
    with pytest.raises(live.Failed):
        live.run(fake.transport(FAST), tmp_path)
    assert not {Lib.RENAME_SETLIST, Lib.IR_RENAME} & {cmd for _, cmd, _ in fake.requests}


def test_it_refuses_a_list_that_has_its_names(tmp_path):
    fake = made()
    fake.favourites.append(("ZZ Test old", made_favourite(380)))
    before = left(fake)
    live = script('favs1')
    with pytest.raises(live.Failed):
        live.run(fake.transport(FAST), tmp_path)
    assert left(fake) == before
