"""The question to GitHub and what is made of any answer: a stand-in server on this PC."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from hxhost import releases
from hxhost.releases import FIRMWARE, NEWER, OLDER, SAME, UNKNOWN, NoRelease, compared, newest, page_of

TAGGED = FIRMWARE + '/tag/'


def entry(tag='v0.1.0', when='2026-12-02T05:13:09Z', **more):
    """As GitHub lists a release; of the fields that are not read, some."""
    return {'html_url': TAGGED + tag, 'id': 1, 'tag_name': tag, 'target_commitish': '89', 'name': f'Made up {tag}', 'draft': False, 'prerelease': False,
            'published_at': when, 'assets': [], 'body': 'What is new', 'author': {'login': 'x'}, **more}


@pytest.fixture
def server():
    class Answers(BaseHTTPRequestHandler):
        def do_GET(self):
            made.asked.append((self.path, dict(self.headers)))
            made.answer(self)

        def log_message(self, *args):
            pass

    def say(body, code=200, **headers):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()

        def answer(to):
            to.send_response(code)
            for name, value in {'Content-Length': str(len(body)), **headers}.items():
                to.send_header(name, value)
            to.end_headers()
            try:
                to.wfile.write(body)
            except OSError:                             # (it was too long to be read to its end)
                pass
        made.answer = answer
        return made
    made = ThreadingHTTPServer(('127.0.0.1', 0), Answers)
    made.asked, made.say, made.api = [], say, f'http://127.0.0.1:{made.server_port}'
    threading.Thread(target=made.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
    yield made
    made.shutdown()
    made.server_close()


def refused(server, words):
    with pytest.raises(NoRelease) as error:
        newest(FIRMWARE, server.api)
    assert words in str(error.value), str(error.value)
    return error.value


def test_the_newest_is_the_one_published_last_that_is_no_draft(server):
    server.say([entry('v0.4.0', '2026-12-20T00:00:00Z', draft=True), entry('v0.2.0'), entry('v0.3.0', '2026-12-05T10:00:00Z', prerelease=True), entry('v0.1.0')])
    found = newest(FIRMWARE, server.api)
    assert (found.tag, found.name, found.day, found.early, found.page) == ('v0.3.0', 'Made up v0.3.0', '5 December 2026', True, TAGGED + 'v0.3.0')


def test_the_question_says_nothing_of_the_user(server):
    server.say([entry()])
    newest(FIRMWARE, server.api)
    (path, headers), = server.asked
    assert path == '/repos/Suddl3/hx-unbound-floor/releases?per_page=5'
    assert headers.pop('Host') == server.api[7:] and headers == {'User-Agent': 'HX-Unbound', 'Accept': 'application/vnd.github+json',
                                                                'Accept-Encoding': 'identity', 'Connection': 'close'}


@pytest.mark.parametrize('code, words', [(404, 'no releases there'), (403, 'too many'), (429, 'too many'), (500, 'refused the question (500)'), (401, '(401)')])
def test_a_refusal_is_said(server, code, words):
    server.say({'message': 'no'}, code)
    assert refused(server, words).page


def test_no_internet_is_said(server):
    server.shutdown()
    server.server_close()
    assert not refused(server, 'could not be reached').page


@pytest.mark.parametrize('body', [b'', b'<html>', b'\xff\xfe', b'{}', b'null', b'[' * 100000, [1], [{}], [entry(draft='no')], [entry(tag_name=3)], [entry(tag_name='\n')],
                                  [entry(published_at=None)], [entry(published_at='yesterday')]])
def test_what_is_no_list_of_releases_is_not_believed(server, body):
    server.say(body)
    refused(server, 'cannot read')


@pytest.mark.parametrize('body', [[], [entry(draft=True)]])
def test_no_release_yet(server, body):
    server.say(body)
    refused(server, 'no release yet')


def test_an_answer_without_an_end_is_not_read_to_its_end(server, monkeypatch):
    monkeypatch.setattr(releases, 'MOST', 100000)
    server.say([entry(body='x' * 200000)])
    refused(server, 'cannot read')


def test_an_answer_that_takes_for_ever_is_given_up(server, monkeypatch):
    monkeypatch.setattr(releases, 'WHOLE', 0.2)

    def slowly(to):
        to.send_response(200)
        to.end_headers()
        try:
            for _ in range(40):
                to.wfile.write(b' ' * 70000)
                time.sleep(0.05)
        except OSError:
            pass
    server.answer = slowly
    refused(server, 'could not be reached')


def test_no_other_server_is_asked_in_its_place(server):
    server.say(b'', 302, Location=server.api.replace('127.0.0.1', 'localhost') + '/repos/x')
    refused(server, '(302)')
    assert len(server.asked) == 1


def test_a_name_is_one_line_of_what_can_be_seen(server):
    server.say([entry(name='New\n\u202escreens\x00 ' + 'x' * 5000)])
    found = newest(FIRMWARE, server.api)
    assert found.name.startswith('New screens xxx') and len(found.name) == 100
    server.say([entry(name=None)])
    assert newest(FIRMWARE, server.api).name == 'v0.1.0'


@pytest.mark.parametrize('url', ['http://github.com/Suddl3/hx-unbound-floor/releases/tag/v1', 'https://github.com.example.org/Suddl3/hx-unbound-floor/releases/tag/v1',
                                 'https://github.com@example.org/Suddl3/hx-unbound-floor/releases/tag/v1', 'https://github.com/Other/hx-unbound-floor/releases/tag/v1',
                                 TAGGED + '../../../x', TAGGED + '..', TAGGED + 'v1?x=1', TAGGED + 'v1\n', TAGGED, 'file:///c:/x', '', 7, None])
def test_only_a_page_of_the_project_is_opened(server, url):
    server.say([entry(html_url=url)])
    assert newest(FIRMWARE, server.api).page == FIRMWARE and (not isinstance(url, str) or not page_of(url, FIRMWARE))


@pytest.mark.parametrize('there, tag, said', [('v0.1.0', 'v0.1.0', SAME), ('0.1', 'v0.1.0', SAME), ('v0.9.0', 'v0.10.0', NEWER), ('v1.0', 'v0.9.9', OLDER),
                                              ('', 'v1.0', UNKNOWN), ('v1.0', 'nightly', UNKNOWN), ('nightly', 'nightly', SAME), ('v1.0-rc1', 'v1.0', UNKNOWN)])
def test_versions_are_compared_by_their_numbers(there, tag, said):
    assert compared(there, tag) == said
