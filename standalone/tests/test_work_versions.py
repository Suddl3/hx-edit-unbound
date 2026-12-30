"""A close while another version of a capture is being made, or the training tools are on their way (stand-ins for the processes)."""
import time

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import versionjob
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import versions as others
from test_area_levels import Job, make, nam_tools, rigs, versions  # noqa: F401
from test_work import closing, heard


def cancelled(job, times=1):
    """This job is told to stop, so often."""
    stops = []
    job.cancel = lambda: stops.append(1)
    return lambda: len(stops) >= times


def test_a_version_that_is_being_made_is_asked_about_and_leaves_nothing(versions):  # noqa: F811
    lines, job = heard(versions.area._work), make(versions)
    versions.until(lambda: lines and lines[-1]['text'])
    assert (lines[-1]['text'], lines[-1]['detail'], lines[-1]['stops']) == (*others.MAKING, True)
    told = cancelled(job, 2)
    end = closing(versions.area._work)
    versions.until(told)                                # (once is not enough for a job between two of its processes)
    assert end.is_alive()
    job.tell({'error': 'Cancelled.', 'cancelled': True})
    end.join(10)
    assert not end.is_alive() and lines[-1]['text'] == '' and not job.given[2].parent.exists()
    assert not versions.library.entries()[versions.one].get('versions')


def test_a_version_that_is_done_as_the_window_closes_is_kept_whole(versions, monkeypatch):  # noqa: F811
    job, keep = make(versions), versions.library.add_version

    def slow(*given, **more):
        time.sleep(0.5)
        return keep(*given, **more)
    monkeypatch.setattr(versions.library, 'add_version', slow)
    job.tell({'done': True, 'after': 0.001})
    closing(versions.area._work).join(10)
    assert list(versions.library.entries()[versions.one]['versions']) == ['light16']


def test_the_training_tools_on_their_way_are_asked_about_and_nothing_follows_them(versions, monkeypatch):  # noqa: F811
    lines = heard(versions.area._work)
    monkeypatch.setattr(nam_tools, 'view', lambda converter: {'ready': False, 'removable': False})
    versions.ask('optimize', versions.one, key='light16')
    versions.ask('toolsDownload')
    versions.until(lambda: Job.made and lines)
    assert (lines[-1]['text'], lines[-1]['detail'], lines[-1]['stops']) == (*others.GETTING, True)
    told = cancelled(Job.made[0])
    end = closing(versions.area._work)
    versions.until(told)
    monkeypatch.setattr(nam_tools, 'view', lambda converter: {'ready': True, 'removable': False})
    Job.made[0].tell({'done': True})                    # (it was at its end)
    end.join(10)
    versions.area._line.submit(lambda: None).result(5)
    assert not end.is_alive() and len(Job.made) == 1 and lines[-1]['text'] == ''


def test_borrowed_training_tools_that_do_not_start_are_used_no_more(monkeypatch, tmp_path):
    python = tmp_path / 'python.exe'
    python.write_bytes(b'')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'ours'))
    monkeypatch.setenv('HX_EDIT_NAM_TRAIN_PYTHON', str(python))
    monkeypatch.setattr(others, 'borrowed', str(python), raising=False)
    failed = {'error': 'no Python', 'reason': versionjob.NO_PYTHON}
    for _ in range(2):                                  # (told to the maker and to the page)
        assert others.plain(failed)['error'] == others.THEIRS
    assert versionjob.training_python(tmp_path / 'x.py') != str(python) and nam_tools.own_python() is None
    assert 'HX Edit Unbound downloaded' in others.THEIRS and 'there and restart' not in others.THEIRS


def test_a_developers_own_python_stays(monkeypatch, tmp_path):
    own = tmp_path / 'python.exe'
    own.write_bytes(b'')
    monkeypatch.setenv('HX_EDIT_NAM_TRAIN_PYTHON', str(own))
    monkeypatch.setattr(others, 'borrowed', str(tmp_path / 'another.exe'), raising=False)
    assert others.plain({'error': 'x', 'reason': versionjob.NO_PYTHON})['error'] == others.BROKEN
    assert nam_tools.own_python() == str(own)


def test_after_git_is_installed_the_program_is_started_again():
    said = others.plain({'error': 'Git was not found on this PC.'})['error']
    assert 'start it again' in said and len(said) <= 200
