"""TONE3000's key: ours before HX Edit Unbound's, only in the form of a Publishable Key. Every key here is made up."""
import pytest
from hxhost.tonekey import FILE, NAME, ToneKey

OURS, THEIRS = 't3k_pub_made-up-ours', 't3k_pub_made-up-theirs'


@pytest.fixture
def key(tmp_path, monkeypatch):
    monkeypatch.delenv(NAME, raising=False)
    (tmp_path / 'theirs').mkdir()
    (tmp_path / 'theirs' / FILE).write_text(THEIRS + '\n')
    return ToneKey(tmp_path / 'ours', tmp_path / 'theirs')


def test_ours_goes_first_and_theirs_counts_again(key, tmp_path, monkeypatch):
    assert (key.read(), key.view()) == (THEIRS, {'from': 'unbound', 'own': False})
    assert key.keep(f'  {OURS}\n') and (key.read(), key.view()) == (OURS, {'from': 'own', 'own': True})
    assert ToneKey(tmp_path / 'ours').read() == OURS and [p.name for p in (tmp_path / 'ours').iterdir()] == [FILE]
    monkeypatch.setenv(NAME, 't3k_pub_made-up-environment')
    assert (key.read(), key.view()) == ('t3k_pub_made-up-environment', {'from': 'environment', 'own': True})
    monkeypatch.setenv(NAME, 'none')
    key.forget()
    key.forget()
    assert key.read() == THEIRS and (tmp_path / 'theirs' / FILE).read_text() == THEIRS + '\n'
    assert (ToneKey(tmp_path / 'ours').read(), ToneKey(tmp_path / 'ours').view()) == ('', {'from': '', 'own': False})


@pytest.mark.parametrize('text', ['', 't3k_pub_', 't3k_sec_made-up', 't3k_pub_made up', 'x t3k_pub_made-up', 't3k_pub_a\nt3k_pub_b'])
def test_what_is_no_publishable_key_is_not_kept(key, tmp_path, text):
    assert key.keep(text) is False and not (tmp_path / 'ours').exists()
