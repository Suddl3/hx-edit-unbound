"""What runs when the window closes: it is told to the app, stops in its own way or is waited for, and nothing new begins."""
import io
import json
import threading
import time

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_live_doubles as doubles
import floor_send
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import work as works
from hxhost.artpacks import ArtPacks
from hxhost.work import JobBusy, Work
from test_area_files import hlx
from test_area_files import rig as files  # noqa: F401
from test_area_levels import rigs as levels  # noqa: F401
from test_area_library import rigs, wav  # noqa: F401
from test_floor_store_queue import add
from test_floorlooks import rig as looks  # noqa: F401


def heard(work):
    lines = []
    work.send = lines.append
    return lines


def closing(work):
    """The window closes, on a thread as at the end of the app's lines."""
    thread = threading.Thread(target=work.close)
    thread.start()
    doubles.until(lambda: work.closing)
    return thread


def held(link, name):
    """This export waits; (it has begun, let it go)."""
    begun, go, do = threading.Event(), threading.Event(), link._exports[name]

    def slow(*given):
        begun.set()
        go.wait(5)
        return do(*given)
    link._exports[name] = slow
    return begun, go


def test_the_app_is_told_what_runs_and_that_it_is_over():
    work = Work()
    lines = heard(work)
    with work.doing('One.', 'So.', lambda: None):
        with work.doing('Two.'):
            pass
    assert [(line['text'], line['detail'], line['stops']) for line in lines] == [
        ('One.', 'So.', True), ('One. Two.', 'So.', False), ('One.', 'So.', True), ('', '', True)]
    with pytest.raises(OSError), work.doing('Bad.'):
        raise OSError
    assert lines[-1]['text'] == ''


def test_the_end_stops_what_runs_waits_for_it_and_lets_nothing_begin():
    work, stopped, running = Work(), threading.Event(), threading.Event()
    lines = heard(work)

    def job():
        with work.doing('It runs.', stop=stopped.set):
            running.set()
            stopped.wait(5)
            time.sleep(0.1)                             # (the piece in hand)
            lines.append('whole')
    threading.Thread(target=job).start()
    running.wait(5)
    work.close()
    assert lines[1] == {'type': 'closing', 'seconds': works.SETTLE + works.LONGEST} and lines[2] == 'whole'
    with pytest.raises(JobBusy), work.doing('Late.'):
        raise AssertionError('it began')


def test_a_job_that_hangs_is_not_waited_for_for_ever(monkeypatch):
    monkeypatch.setattr(works, 'LONGEST', 0.1)
    work, go = Work(), threading.Event()
    work.follow(lambda: not go.is_set(), 'It hangs.')
    begun = time.monotonic()
    work.close()
    assert time.monotonic() - begun < 2
    go.set()


def test_nothing_is_said_of_an_end_with_nothing_to_do():
    work = Work()
    lines = heard(work)
    work.close()
    assert lines == []
    late = Work()
    lines = heard(late)
    late.unfinished.append(lambda: True)
    late.close()
    assert lines == [{'type': 'closing', 'seconds': works.SETTLE}]


def test_the_host_waits_for_it_before_it_lets_the_floor_go():
    from hxhost.main import serve
    from made_up import floor
    from test_pages import StandIn
    fake, work, seen, out = floor(), Work(), [], io.StringIO()
    transport = fake.transport()

    def lines():
        doubles.until(lambda: transport.connected, 5)
        begun, stop = threading.Event(), threading.Event()

        def job():
            with work.doing('It runs.', stop=stop.set):
                begun.set()
                stop.wait(5)
                time.sleep(0.2)
                seen.append(transport.connected)
        threading.Thread(target=job).start()
        begun.wait(5)
        yield ''
    serve(transport, StandIn(), lines(), out, work=work)
    assert seen == [True] and [json.loads(line)['type'] for line in out.getvalue().splitlines()].count('closing') == 1


# ------------------------------------------------------------------------------------------------- the jobs themselves

def test_a_send_of_pictures_stops_after_its_piece(looks):  # noqa: F811
    work = Work()
    lines, art = heard(work), ArtPacks(looks.looks, looks.states.append, looks.words.append, care=work)
    looks.last = {'event': 'cancelled'}
    looks.hold.clear()
    art.ask('send', None)
    doubles.until(lambda: any('25 %' in s['said']['text'] for s in looks.states))
    assert lines[-1]['text'] == 'Pictures are being sent to your Floor.' and lines[-1]['stops']
    end = closing(work)
    doubles.until(lambda: (looks.looks.library.folder / 'floor-sent.json.cancel').is_file())
    assert end.is_alive()
    looks.hold.set()
    end.join(5)
    assert not end.is_alive() and any('goes on where it stopped' in w for w in looks.words)
    art.ask('send', None)
    doubles.until(lambda: art._work is None)
    assert looks.runs.count('send') == 1 and floor_send.SHARED_WINDOW is None


def test_a_capture_on_its_way_arrives_whole_and_the_next_is_not_begun(rigs):  # noqa: F811
    rig = rigs()
    first, second = add(rig.library, 1), add(rig.library, 2)
    rig.listed()
    lines = heard(rig.jobs.work)
    begun, go = held(rig.jobs.tools, 'floor_store_request')
    rig.ask('library', {'do': 'storeSend', 'id': first})
    assert begun.wait(5)
    rig.ask('library', {'do': 'storeSend', 'id': second})
    doubles.until(lambda: [item['id'] for item in rig.library.floor_queue()] == [first, second])
    assert 'captures' in lines[-1]['text']
    end = closing(rig.jobs.work)
    go.set()
    end.join(15)
    assert not end.is_alive() and len(rig.store.files) == 1 and rig.store.armed == 0


def test_irs_stop_between_two(rigs, tmp_path):  # noqa: F811
    rig = rigs()
    rig.listed()
    for n in range(3):
        (tmp_path / f'{n}.wav').write_bytes(wav([1000 + n, 5]))
    lines, work = heard(rig.jobs.work), rig.jobs.work
    from hxhost import area_library
    put, ends = area_library.IrLibrary.write, []

    def one(self, *given):
        ends.append(closing(work))
        return put(self, *given)
    area_library.IrLibrary.write = one
    try:
        rig.ask('chosen', {'kind': 'irs', 'paths': [str(tmp_path / f'{n}.wav') for n in range(3)]})
        rig.until(lambda: ends)
        ends[0].join(10)
    finally:
        area_library.IrLibrary.write = put
    assert len(ends) == 1 and not ends[0].is_alive() and any(line.get('text', '').startswith('The IRs') for line in lines)
    assert [name for name, _ in rig.fake.irs.values()][1:] == ['0']


def test_reading_in_the_background_is_no_reason_to_ask(rigs):  # noqa: F811
    from hxhost.floorjobs import FloorJobs
    told, before = [], FloorJobs.__init__

    def listening(self, transport):
        before(self, transport)
        self.work.send = told.append
    FloorJobs.__init__ = listening
    try:
        rigs().known()
    finally:
        FloorJobs.__init__ = before
    assert told == []


def test_a_scan_is_cancelled_and_the_routing_put_back(levels):  # noqa: F811
    rig = levels()
    lines = heard(rig.area._work)
    rig.open()
    ends = []
    rig.meter.on_measure = lambda: ends or ends.append(closing(rig.area._work))
    rig.scan()
    rig.until(lambda: ends)
    ends[0].join(10)
    assert not ends[0].is_alive() and lines[0]['text'] == 'Presets are being measured.'
    assert rig.preset.routing() == rig.start.routing() and not rig.flow['restore_file'].exists()


def test_an_import_stops_between_two_presets(files):  # noqa: F811
    work, ends = files.jobs.work, []
    lines, write = heard(work), files.files._store.write

    def one(*given):
        ends.append(closing(work))
        return write(*given)
    files.files._store.write = one
    paths = [hlx(files, name, value) for name, value in (('A', 0.4), ('B', 0.6))]
    files.ask('chosen', {'kind': 'importPresets', 'id': None, 'paths': [str(path) for path in paths]})
    [question] = files.until(lambda: [line for line in list(files.out.lines) if line['type'] == 'ask'])
    files.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    files.until(lambda: ends)
    ends[0].join(10)
    assert not ends[0].is_alive() and len(ends) == 1 and len(files.written()) == 1
    assert any(line.get('text') == 'Presets are being put on your Floor.' and line['stops'] for line in lines)
