"""Tests for tonesite, written from tone3000-site.md. Nothing here leaves this PC."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import socket
import sys
import threading
import time
import types
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

try:
    import captureconvert  # noqa: F401
except ModuleNotFoundError:  # another writer's module; every test that converts replaces the function anyway
    sys.modules["captureconvert"] = types.SimpleNamespace(convert_batch=None)  # type: ignore[assignment]

import tonesite
from tonesite import ToneError


@pytest.fixture(autouse=True)
def private_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep the real program folder out of reach, and any system proxy away from the stand-in."""
    folder = tmp_path / "localappdata"
    folder.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setenv("no_proxy", "*")
    return folder


# ---------------------------------------------------------------- file names

@pytest.mark.parametrize(("name", "number", "stem"), [
    ("Plexi bright", 12, "Plexi bright 12"),
    ("  Caf\u00e9 \u2013 \u00dcber  ", 7, "Cafe Uber 7"),
    ("a/b\\c:d*e?f\"g<h>i|j", 1, "a b c d e f g h i j 1"),
    ("[Mid] {boost}", 3, "(Mid) (boost) 3"),
    ("line\r\nbreak\x00\x7f", 4, "line break 4"),
    ("\u65e5\u672c\u8a9e", 5, "Model 5"),
    ("... ", 5, "Model 5"),
    ("", 5, "Model 5"),
    (None, 5, "Model 5"),
    (99, 5, "Model 5"),
    ("con.x", 12, "_con.x 12"),
    ("NUL .x", 12, "_NUL .x 12"),
    ("lpt\u00b9.x", 12, "_lpt1.x 12"),
    ("../../evil", 9, "evil 9"),
    ("x" * 80, 123456, "x" * 24 + " 123456"),
    ("con." + "x" * 80, 123456, "_con." + "x" * 19 + " 123456"),
    ("name", int("1" * 29), "n " + "1" * 29),
    ("", int("1" * 29), "M " + "1" * 29),
])
def test_file_stem(name: object, number: int, stem: str) -> None:
    assert tonesite.file_stem(name, number) == stem
    assert len(stem) <= 31


def test_shortening_leaves_no_double_space() -> None:
    assert tonesite.file_stem("x" * 23 + " yyyy", 123456) == "x" * 23 + " 123456"


@pytest.mark.parametrize("number", [0, -1, True, 1.0, "7", None, int("1" * 30)])
def test_unusable_model_number(number: object) -> None:
    with pytest.raises(ToneError, match=re.escape(tonesite.BAD_MODEL_NUMBER)):
        tonesite.file_stem("x", number)


# ---------------------------------------------------------------- addresses and remembered links

@pytest.mark.parametrize("address", ["https://www.tone3000.com/tones/amp-5", "https://tone3000.com/tones/amp-5?token=abc"])
def test_tone_url_uses_the_given_address(address: str) -> None:
    assert tonesite.tone_url({"id": 5, "url": address}) == address


@pytest.mark.parametrize("address", [
    None, 5, "", "http://www.tone3000.com/tones/5", "https://tone3000.com.evil.test/5", "https://eviltone3000.com/5",
    "https://www.tone3000.com@evil.test/5", "https://me@www.tone3000.com/5", "https://www.tone3000.com:8443/5",
    "https://www.tone3000.com:x/5", "javascript:alert(1)", "https://[bad", "https://www.tone3000.com/a b",
    "https://www.tone3000.com/\n5", "https://www.tone3000.com\\@evil.test/",
])
def test_tone_url_falls_back_to_the_standard_page(address: object) -> None:
    assert tonesite.tone_url({"id": 5, "url": address}) == "https://www.tone3000.com/tones/5"


def test_tone_url_needs_a_number() -> None:
    with pytest.raises(ToneError):
        tonesite.tone_url({"id": "../x"})


PAGE = "https://www.tone3000.com/tones/5"


def links_file(folder: Path) -> Path:
    return folder / "HX Edit NAM" / "tone-links.json"


def test_links_are_added_to_the_ones_there(private_folder: Path) -> None:
    tonesite.remember_link(1, PAGE)
    tonesite.remember_link(2, PAGE + "0")
    assert json.loads(links_file(private_folder).read_text("utf-8")) == {"1": PAGE, "2": PAGE + "0"}
    assert [entry.name for entry in links_file(private_folder).parent.iterdir()] == ["tone-links.json"]


@pytest.mark.parametrize("extra", ["?token=s3cret", "?a=1&token=s3cret#top", "#s3cret", "?"])
def test_a_share_token_is_never_kept(private_folder: Path, capfd: pytest.CaptureFixture[str], extra: str) -> None:
    tonesite.remember_link(1, PAGE + extra)
    assert json.loads(links_file(private_folder).read_text("utf-8")) == {"1": PAGE}
    assert "".join(capfd.readouterr()) == ""


@pytest.mark.parametrize("content", [b"{broken", b"[1]", b"\xff\xfe", b"[" * 100_000])
def test_a_strange_links_file_is_left_alone(private_folder: Path, content: bytes) -> None:
    path = links_file(private_folder)
    path.parent.mkdir()
    path.write_bytes(content)
    tonesite.remember_link(1, PAGE)
    assert path.read_bytes() == content


def test_a_failed_link_write_is_silent_and_harmless(private_folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tonesite.remember_link(1, PAGE)

    def refuse(*_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(os, "replace", refuse)
    tonesite.remember_link(2, PAGE)
    assert json.loads(links_file(private_folder).read_text("utf-8")) == {"1": PAGE}
    assert len(list(links_file(private_folder).parent.iterdir())) == 1


def test_links_that_make_no_sense_are_not_kept(private_folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tonesite.remember_link(0, PAGE)
    tonesite.remember_link(1, "https://evil.test/")
    tonesite.remember_link(1, None)  # type: ignore[arg-type]
    monkeypatch.delenv("LOCALAPPDATA")
    tonesite.remember_link(1, PAGE)
    assert not links_file(private_folder).exists()


# ---------------------------------------------------------------- side panel

@pytest.mark.parametrize(("title", "name", "shown"), [
    ("Plexi", "Bright", "Plexi - Bright"),
    ("Plexi", None, "Plexi"),
    (" ", "Bright", "Bright"),
    (None, "", tonesite.UNNAMED_TEXT),
    ("a\n\tb\u202e", "c\x00d", "a b - c d"),
    ("<b>", "\u00fc", "<b> - \u00fc"),
])
def test_shown_name(title: object, name: object, shown: str) -> None:
    assert tonesite.shown_name({"title": title}, {"name": name}) == shown


def test_shown_name_without_fields() -> None:
    assert tonesite.shown_name({}, {}) == tonesite.UNNAMED_TEXT


def test_panel_texts_differ() -> None:
    assert len({tonesite.DOWNLOADING_TEXT, tonesite.CHOOSE_MODEL_TEXT, tonesite.CANCELLED_TEXT}) == 3


# ---------------------------------------------------------------- requests, against a stand-in on 127.0.0.1

class StandIn:
    """Plays every https host: tonesite._open is led here, after the rules have judged the real address."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str | None, bytes]] = []  # real address, Authorization, body
        self.answers: dict[str, Callable[[BaseHTTPRequestHandler], None]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                address = "https:/" + self.path
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.seen.append((address, self.headers.get("Authorization"), body))
                outer.answers[address](self)

            do_GET = do_POST = answer

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def gives(self, address: str, status: int = 200, body: bytes = b"", **headers: str) -> None:
        def send(handler: BaseHTTPRequestHandler) -> None:
            handler.send_response(status)
            for name, value in ({"Content_Length": str(len(body))} | headers).items():
                handler.send_header(name.replace("_", "-"), value)
            handler.end_headers()
            handler.wfile.write(body)
        self.answers[address] = send


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    stand_in = StandIn()
    real_open = tonesite._open

    def lead_home(request: urllib.request.Request) -> object:
        parts = urlsplit(request.full_url)
        assert parts.scheme == "https", "an insecure address got past the rules"
        local = f"http://127.0.0.1:{stand_in.server.server_port}/{parts.netloc}{parts.path}" + (f"?{parts.query}" if parts.query else "")
        return real_open(urllib.request.Request(local, data=request.data, headers=dict(request.header_items())))

    monkeypatch.setattr(tonesite, "_open", lead_home)
    yield stand_in
    stand_in.server.shutdown()
    stand_in.server.server_close()


FILE = "https://www.tone3000.com/api/v1/file.nam"
SECRET = "s3cret-token"


def refused(text: str, address: str = FILE, **options: object) -> ToneError:
    with pytest.raises(ToneError) as caught:
        tonesite.read_url(address, **options)  # type: ignore[arg-type]
    assert text in str(caught.value)
    assert SECRET not in str(caught.value) and address not in str(caught.value)
    return caught.value


def test_token_goes_in_the_header(site: StandIn) -> None:
    site.gives(FILE, body=b"data")
    assert tonesite.read_url(FILE, token=SECRET) == b"data"
    assert site.seen == [(FILE, f"Bearer {SECRET}", b"")]


def test_no_token_no_header(site: StandIn) -> None:
    site.gives(FILE)
    assert tonesite.read_url(FILE) == b""
    assert site.seen[0][1] is None


def test_form_is_posted(site: StandIn) -> None:
    site.gives(FILE, body=b"ok")
    tonesite.read_url(FILE, form={"a": "1 &", "b": "\u00fc"})
    assert site.seen[0][2] == b"a=1+%26&b=%C3%BC"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_token_stays_behind_on_a_foreign_redirect(site: StandIn, status: int) -> None:
    back = "https://tone3000.com/last"
    site.gives(FILE, status, Location="https://files.test/x")
    site.gives("https://files.test/x", 302, Location=back)
    site.gives(back, body=b"data")
    assert tonesite.read_url(FILE, token=SECRET) == b"data"
    assert [auth for _, auth, _ in site.seen] == [f"Bearer {SECRET}", None, None]


def test_token_follows_within_the_site(site: StandIn) -> None:
    site.gives(FILE, 302, Location="/other")
    site.gives("https://www.tone3000.com/other", 302, Location="https://tone3000.com/x")
    site.gives("https://tone3000.com/x", body=b"data")
    assert tonesite.read_url(FILE, token=SECRET) == b"data"
    assert {auth for _, auth, _ in site.seen} == {f"Bearer {SECRET}"}


@pytest.mark.parametrize("target", [
    "http://www.tone3000.com/x", "http://files.test/x", "//me@files.test/x", "file:///C:/x", "ftp://files.test/x", "https://[bad",
])
def test_bad_redirects_are_errors(site: StandIn, target: str) -> None:
    site.gives(FILE, 302, Location=target)
    refused(tonesite.BAD_ADDRESS, token=SECRET)
    assert len(site.seen) == 1


@pytest.mark.parametrize("host", ["a..b", "x" * 70 + ".test"])
def test_a_redirect_to_an_impossible_host(site: StandIn, monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    """The real _open is used for the second address; such a host fails before anything is sent."""
    led_home = tonesite._open
    real_open = urllib.request.build_opener().open
    monkeypatch.setattr(tonesite, "_open", lambda request: (led_home if request.host == "www.tone3000.com" else real_open)(request))
    site.gives(FILE, 302, Location=f"https://{host}/x")
    refused(tonesite.BAD_ADDRESS, token=SECRET)


def test_endless_redirects_are_an_error(site: StandIn) -> None:
    site.gives(FILE, 302, Location=FILE)
    refused(tonesite.BAD_ADDRESS)
    assert len(site.seen) == tonesite.MAX_REDIRECTS + 1


def test_a_posted_form_is_not_sent_on(site: StandIn) -> None:
    site.gives(FILE, 307, Location="https://www.tone3000.com/x")
    refused(tonesite.BAD_ADDRESS, form={"code": "x"})
    assert len(site.seen) == 1


@pytest.mark.parametrize("address", [
    "http://www.tone3000.com/x", "https://evil.test/x", "https://www.tone3000.com@evil.test/x", "file:///C:/x", "nonsense", "https://[bad",
    "https://www.tone3000.com:444/x", "https://www.tone3000.com/a\r\nX: y",
])
def test_first_address_must_be_the_site(site: StandIn, address: str) -> None:
    refused(tonesite.BAD_ADDRESS, address, token=SECRET)
    assert site.seen == []


def test_unusual_characters_in_addresses_are_encoded(site: StandIn) -> None:
    site.gives("https://www.tone3000.com/a%20%C3%BC%2F.nam", body=b"data")
    assert tonesite.read_url("https://www.tone3000.com/a \u00fc%2F.nam") == b"data"


@pytest.mark.parametrize(("status", "text"), [
    (401, tonesite.ACCESS_REFUSED), (403, tonesite.ACCESS_REFUSED), (429, tonesite.TOO_MANY_REQUESTS),
    (404, "404"), (500, "500"), (302, "302"),
])
def test_status_texts(site: StandIn, status: int, text: str) -> None:
    site.gives(FILE, status, body=SECRET.encode())
    refused(text)


def test_a_token_with_a_line_break_is_refused_quietly(site: StandIn) -> None:
    refused(tonesite.ACCESS_REFUSED, token=f"{SECRET}\r\nX: y")
    assert site.seen == []


def test_size_limit(site: StandIn) -> None:
    site.gives(FILE, body=b"x" * 100)
    assert len(tonesite.read_url(FILE, limit=100)) == 100
    refused(tonesite.TOO_LARGE, limit=99)
    assert tonesite.MAX_BYTES == 4 * 1024 * 1024


def test_size_limit_without_a_stated_length(site: StandIn) -> None:
    def pour(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.end_headers()
        with_errors_ignored(lambda: [handler.wfile.write(b"x" * 65536) for _ in range(1000)])

    site.answers[FILE] = pour
    refused(tonesite.TOO_LARGE)


def with_errors_ignored(action: Callable[[], object]) -> None:
    try:
        action()
    except OSError:
        pass


def test_a_cut_off_answer_is_not_taken_for_whole(site: StandIn) -> None:
    site.gives(FILE, body=b"half", Content_Length="8")
    refused(tonesite.NO_CONNECTION)


def test_a_whole_answer_does_not_wait_for_the_end_of_the_connection(site: StandIn) -> None:
    def linger(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Length", "4")
        handler.end_headers()
        handler.wfile.write(b"data")
        time.sleep(1.5)

    site.answers[FILE] = linger
    started = time.monotonic()
    assert tonesite.read_url(FILE) == b"data"
    assert time.monotonic() - started < 1


def test_a_silent_site_is_given_up(site: StandIn, monkeypatch: pytest.MonkeyPatch) -> None:
    assert tonesite.TIMEOUT == 15
    monkeypatch.setattr(tonesite, "TIMEOUT", 0.2)
    site.answers[FILE] = lambda _: time.sleep(1.5)
    started = time.monotonic()
    refused(tonesite.NO_CONNECTION)
    assert time.monotonic() - started < 1.2


def test_a_trickling_site_is_given_up(site: StandIn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tonesite, "LONGEST_READ", 0.3)

    def trickle(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.end_headers()
        for _ in range(30):
            handler.wfile.write(b"x")
            time.sleep(0.05)

    site.answers[FILE] = lambda handler: with_errors_ignored(lambda: trickle(handler))
    started = time.monotonic()
    refused(tonesite.NO_CONNECTION)
    assert time.monotonic() - started < 1.2


def test_no_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    real_open = tonesite._open
    monkeypatch.setattr(tonesite, "_open", lambda _: real_open(urllib.request.Request(f"http://127.0.0.1:{port}/")))
    monkeypatch.setattr(tonesite, "TIMEOUT", 0.5)
    refused(tonesite.NO_CONNECTION)


# ---------------------------------------------------------------- picking a tone

KEY = "t3k_pub_example-1"
CODE = "c0de-value"


class Visit:
    """Runs select_tone in a thread and plays the browser view; the token request is answered by `exchange`."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.stopped = threading.Event()
        self.opened = threading.Event()
        self.address = ""
        self.result: object = "still waiting"
        self.exchanges: list[tuple[str, dict[str, object]]] = []
        self.token_answer = json.dumps({"access_token": SECRET, "token_type": "Bearer", "expires_in": 3600}).encode()
        monkeypatch.setattr(tonesite, "read_url", self.exchange)
        self.thread = threading.Thread(target=self.run, daemon=True)

    def exchange(self, url: str, **options: object) -> bytes:
        self.exchanges.append((url, options))
        return self.token_answer

    def open(self, address: str) -> bool:
        self.address = address
        self.opened.set()
        return True

    def run(self) -> None:
        try:
            self.result = tonesite.select_tone(KEY, self.stopped, open_browser=self.open)
        except ToneError as error:
            self.result = error

    def start(self) -> Visit:
        self.thread.start()
        assert self.opened.wait(3)
        return self

    @property
    def asked(self) -> dict[str, str]:
        return {name: values[0] for name, values in parse_qs(urlsplit(self.address).query).items()}

    def come_back(self, query: object = None, path: str = "/callback", method: str = "GET", **changes: str | None) -> tuple[int, str, dict]:
        """Return to the program as the site does; `changes` alters the good answer, None drops a value."""
        fields = {"code": CODE, "state": self.asked["state"], "tone_id": "42"} | changes
        text = query if isinstance(query, str) else urlencode({name: value for name, value in fields.items() if value is not None})
        connection = http.client.HTTPConnection("127.0.0.1", urlsplit(self.asked["redirect_uri"]).port, timeout=3)
        connection.request(method, f"{path}?{text}")
        answer = connection.getresponse()
        page = answer.read().decode()
        connection.close()
        return answer.status, page, dict(answer.getheaders())

    def end(self) -> object:
        self.thread.join(15)
        assert not self.thread.is_alive()
        return self.result


@pytest.fixture
def visit(monkeypatch: pytest.MonkeyPatch) -> Iterator[Visit]:
    current = Visit(monkeypatch)
    yield current
    current.stopped.set()
    if current.thread.ident:
        current.thread.join(3)


def test_challenge_matches_rfc_7636_appendix_b() -> None:
    assert tonesite.pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_the_sign_in_address(visit: Visit) -> None:
    visit.start()
    assert visit.address.startswith("https://www.tone3000.com/api/v1/oauth/authorize?")
    asked = visit.asked
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/callback", asked.pop("redirect_uri"))
    assert len(asked.pop("state")) >= 43 and len(asked.pop("code_challenge")) == 43
    assert asked == {"client_id": KEY, "response_type": "code", "code_challenge_method": "S256", "prompt": "select_tone",
                     "format": "nam", "architecture": "2", "gears": "amp_amp-cab_pedal", "menubar": "true"}


def test_a_picked_tone(visit: Visit, capfd: pytest.CaptureFixture[str]) -> None:
    visit.start()
    status, page, headers = visit.come_back()
    assert visit.end() == (42, SECRET)
    assert status == 200 and CODE not in page and visit.asked["state"] not in page
    assert headers["Cache-Control"] == "no-store" and headers["Referrer-Policy"] == "no-referrer"
    [(url, options)] = visit.exchanges
    form = options["form"]
    assert isinstance(form, dict) and "token" not in options
    assert url == "https://www.tone3000.com/api/v1/oauth/token"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert challenge == visit.asked["code_challenge"]
    assert {name: value for name, value in form.items() if name != "code_verifier"} == {
        "grant_type": "authorization_code", "code": CODE, "redirect_uri": visit.asked["redirect_uri"], "client_id": KEY}
    output = "".join(capfd.readouterr())
    assert CODE not in output and SECRET not in output


@pytest.mark.parametrize("changes", [
    {"state": "foreign"}, {"state": None}, {"state": ""}, {"state": "\u00fc"}, {"code": None}, {"code": ""}, {"code": "a b"},
    {"tone_id": None}, {"tone_id": "0"}, {"tone_id": "-1"}, {"tone_id": "4x"}, {"tone_id": "\u0664"}, {"tone_id": "9" * 30},
    {"state": "foreign", "canceled": "true"}, {"state": None, "error": "access_denied"}, {"path": "/other"}, {"method": "POST"},
    {"method": "HEAD"}, {"query": ""}, {"query": "&".join(["a=1"] * 500)},
])
def test_other_answers_are_refused_and_the_wait_goes_on(visit: Visit, changes: dict, capfd: pytest.CaptureFixture[str]) -> None:
    visit.start()
    status, _, headers = visit.come_back(**changes)
    assert status >= 400 and headers["Cache-Control"] == "no-store"
    assert visit.exchanges == [] and visit.thread.is_alive()
    assert visit.come_back()[0] == 200
    assert visit.end() == (42, SECRET)
    assert "".join(capfd.readouterr()) == ""


@pytest.mark.parametrize("double", ["state", "code", "tone_id"])
def test_a_value_given_twice_is_refused(visit: Visit, double: str) -> None:
    visit.start()
    good = {"code": CODE, "state": visit.asked["state"], "tone_id": "42"}
    assert visit.come_back(urlencode([*good.items(), (double, good[double])]))[0] == 400
    assert visit.thread.is_alive()


def test_only_the_first_good_answer_counts(visit: Visit) -> None:
    asked_again: list[int] = []

    def slow_exchange(url: str, **options: object) -> bytes:
        try:
            asked_again.append(visit.come_back(tone_id="43")[0])
        except OSError:
            asked_again.append(0)
        return visit.exchange(url, **options)

    tonesite.read_url = slow_exchange  # the fixture's monkeypatch puts the real one back
    visit.start().come_back()
    assert visit.end() == (42, SECRET)
    assert asked_again == [0], "the door must be shut before the code is exchanged"


@pytest.mark.parametrize("code", [None, CODE])
def test_cancelled(visit: Visit, code: str | None) -> None:
    visit.start().come_back(code=code, tone_id=None, canceled="true")
    assert visit.end() is None
    assert visit.exchanges == []


@pytest.mark.parametrize(("error", "text"), [("access_denied", tonesite.ACCESS_REFUSED), ("<b>server_error", tonesite.SIGN_IN_FAILED)])
def test_refused_sign_in(visit: Visit, error: str, text: str) -> None:
    _, page, _ = visit.start().come_back(code=None, tone_id=None, error=error)
    assert str(visit.end()) == text and error not in page


@pytest.mark.parametrize("answer", [
    b"", b"[]", b"{}", b'{"access_token": 5}', b'{"access_token": ""}', b'{"access_token": "a\\nb"}', b"\xff",
    b'{"access_token": "x", "token_type": "mac"}',
])
def test_a_useless_token_answer(visit: Visit, answer: bytes) -> None:
    visit.token_answer = answer
    visit.start().come_back()
    assert str(visit.end()) == tonesite.BAD_REPLY


def test_stop_ends_the_wait_even_with_a_silent_visitor(visit: Visit) -> None:
    visit.start()
    with socket.create_connection(("127.0.0.1", urlsplit(visit.asked["redirect_uri"]).port)):
        time.sleep(0.1)
        started = time.monotonic()
        visit.stopped.set()
        assert visit.end() is None
        assert time.monotonic() - started < 1


def test_stopped_before_the_start_opens_nothing(visit: Visit) -> None:
    visit.stopped.set()
    visit.run()
    assert visit.result is None and not visit.opened.is_set()


def test_stopped_during_the_token_request(visit: Visit) -> None:
    def exchange(url: str, **options: object) -> bytes:
        visit.stopped.set()
        return visit.exchange(url, **options)

    tonesite.read_url = exchange
    visit.start().come_back()
    assert visit.end() is None


def raise_an_error(_: str) -> bool:
    raise RuntimeError("no view")


@pytest.mark.parametrize("opener", [lambda _: False, raise_an_error])
def test_view_not_opened(opener: Callable[[str], bool]) -> None:
    with pytest.raises(ToneError, match=re.escape(tonesite.NO_VIEW)):
        tonesite.select_tone(KEY, threading.Event(), open_browser=opener)


def test_no_free_port_for_the_return_address(visit: Visit, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(tonesite._ReturnDoor, "server_bind", fail)
    visit.run()
    assert str(visit.result) == tonesite.NO_VIEW and not visit.opened.is_set()


@pytest.mark.parametrize("key", ["", "t3k_cs_secret", "t3k_pub_", "t3k_pub_a b", "t3k_pub_a\n", None])
def test_only_a_publishable_key_is_used(visit: Visit, key: object) -> None:
    with pytest.raises(ToneError) as caught:
        tonesite.select_tone(key, visit.stopped, open_browser=visit.open)  # type: ignore[arg-type]
    assert str(caught.value) == tonesite.BAD_KEY and not visit.opened.is_set()


# ---------------------------------------------------------------- reading a tone

API = "https://www.tone3000.com/api/v1"


def tone(**changes: object) -> dict[str, object]:
    return {"id": 42, "title": "Plexi", "format": "nam", "gear": "amp", "url": PAGE} | changes


def model(number: int, **changes: object) -> dict[str, object]:
    return {"id": number, "name": f"m{number}", "architecture_version": "2", "model_url": FILE} | changes


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Answers by address without its query; a list is given out page by page."""
    answers: dict[str, object] = {}

    def read(url: str, *, token: str | None = None, **_: object) -> bytes:
        assert token == SECRET
        parts = urlsplit(url)
        answer = answers[f"https://{parts.netloc}{parts.path}"]
        if isinstance(answer, list):
            query = parse_qs(parts.query)
            assert (query["tone_id"], query["architecture"], query["page_size"]) == (["42"], ["2"], ["300"])
            answer = answer[int(query["page"][0]) - 1]
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    monkeypatch.setattr(tonesite, "read_url", read)
    answers[f"{API}/tones/42"] = tone()
    return answers


@pytest.mark.parametrize("gear", ["amp", "amp-cab", "pedal"])
def test_all_pages_in_the_order_of_the_site(replies: dict[str, object], gear: str) -> None:
    replies[f"{API}/tones/42"] = tone(gear=gear)
    models = [model(number) for number in range(700, 0, -1)]
    replies[f"{API}/models"] = [{"data": models[start:start + 300], "total_pages": 3} for start in (0, 300, 600)]
    assert tonesite.get_tone(42, SECRET) == (tone(gear=gear), models)


def test_only_a2_models(replies: dict[str, object]) -> None:
    models = [model(1, architecture_version="1"), model(2), model(3, architecture_version=None)]
    replies[f"{API}/models"] = [{"data": models, "total_pages": 1}]
    assert tonesite.get_tone(42, SECRET)[1] == [model(2)]


def test_the_architecture_may_be_a_number(replies: dict[str, object]) -> None:
    versions = [1, 2, True, 3, "2", 22, 0]
    models = [model(number, architecture_version=version) for number, version in enumerate(versions, 1)]
    replies[f"{API}/models"] = [{"data": models, "total_pages": 1}]
    assert tonesite.get_tone(42, SECRET)[1] == [models[1], models[4]]


@pytest.mark.parametrize("version", [1, True, 3])
def test_other_architecture_numbers_are_no_a2_model(replies: dict[str, object], version: object) -> None:
    replies[f"{API}/models"] = [{"data": [model(1, architecture_version=version)], "total_pages": 1}]
    with pytest.raises(ToneError, match=re.escape(tonesite.NO_A2_MODEL)):
        tonesite.get_tone(42, SECRET)


@pytest.mark.parametrize("page", [{"data": [], "total_pages": 0}, {"data": [model(1, architecture_version="custom")], "total_pages": 1}])
def test_no_a2_model(replies: dict[str, object], page: object) -> None:
    replies[f"{API}/models"] = [page]
    with pytest.raises(ToneError, match=re.escape(tonesite.NO_A2_MODEL)):
        tonesite.get_tone(42, SECRET)


@pytest.mark.parametrize("changes", [{"format": "ir"}, {"format": None}, {"gear": "cab"}, {"gear": "outboard"}, {"gear": ["amp"]}])
def test_unusable_tone(replies: dict[str, object], changes: dict[str, object]) -> None:
    replies[f"{API}/tones/42"] = tone(**changes)
    with pytest.raises(ToneError, match=re.escape(tonesite.NOT_USABLE)):
        tonesite.get_tone(42, SECRET)


@pytest.mark.parametrize("answer", [b"<html>", [], b"[" * 100_000, tone(id=43)])
def test_a_tone_answer_of_the_wrong_shape(replies: dict[str, object], answer: object) -> None:
    replies[f"{API}/tones/42"] = answer if isinstance(answer, (bytes, dict)) else b"[]"
    with pytest.raises(ToneError, match=re.escape(tonesite.BAD_REPLY)):
        tonesite.get_tone(42, SECRET)


@pytest.mark.parametrize("page", [
    [], {"data": None, "total_pages": 1}, {"data": ["x"], "total_pages": 1}, {"data": [model(1)]},
    {"data": [model(1)], "total_pages": 10**6},
])
def test_a_model_list_of_the_wrong_shape(replies: dict[str, object], page: object) -> None:
    replies[f"{API}/models"] = [page]
    with pytest.raises(ToneError, match=re.escape(tonesite.BAD_REPLY)):
        tonesite.get_tone(42, SECRET)


@pytest.mark.parametrize("number", [0, "42", "42/../../user", True, None])
def test_tone_number_is_checked_before_any_request(replies: dict[str, object], number: object) -> None:
    with pytest.raises(ToneError, match=re.escape(tonesite.NOT_USABLE)):
        tonesite.get_tone(number, SECRET)  # type: ignore[arg-type]


# ---------------------------------------------------------------- making one model ready

@pytest.fixture
def converter(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], Path, object]]:
    """Stands in for the other writer's convert_batch: results lie in a folder of their own."""
    calls: list[tuple[list[str], Path, object]] = []

    def convert_batch(files: list[str], workspace: Path, tool: object, timeout: float = 30) -> list[str]:
        calls.append((files, Path(workspace), tool))
        folder = Path(workspace) / f"batch{len(calls)}"
        folder.mkdir()
        made = folder / "converted.wav"
        made.write_bytes(b"wav of " + Path(files[0]).read_bytes())
        return [str(made)]

    monkeypatch.setattr(tonesite, "convert_batch", convert_batch)
    return calls


def test_model_is_fetched_and_converted(site: StandIn, converter: list, tmp_path: Path) -> None:
    site.gives(FILE, body=b"capture")
    workspace = tmp_path / "new" / "work"
    path = tonesite.prepare_model(model(7, name="[Hot] \u00fc"), SECRET, workspace, "tool")
    assert Path(path) == workspace / "(Hot) u 7.wav" and Path(path).read_bytes() == b"wav of capture"
    capture = workspace / "captures" / "(Hot) u 7.nam"
    assert capture.read_bytes() == b"capture"
    assert converter == [([str(capture)], workspace, "tool")]
    assert sorted(entry.name for entry in workspace.iterdir()) == ["(Hot) u 7.wav", "captures"]
    assert site.seen == [(FILE, f"Bearer {SECRET}", b"")]


def test_the_same_model_again(site: StandIn, converter: list, tmp_path: Path) -> None:
    site.gives(FILE, body=b"one")
    tonesite.prepare_model(model(7), SECRET, tmp_path, "tool")
    site.gives(FILE, body=b"two")
    assert Path(tonesite.prepare_model(model(7), SECRET, tmp_path, "tool")).read_bytes() == b"wav of two"


def test_too_large_a_capture_leaves_nothing(site: StandIn, converter: list, tmp_path: Path) -> None:
    site.gives(FILE, body=b"x" * (4 * 1024 * 1024 + 1))
    with pytest.raises(ToneError, match=re.escape(tonesite.TOO_LARGE)):
        tonesite.prepare_model(model(7), SECRET, tmp_path / "work", "tool")
    assert converter == [] and not (tmp_path / "work").exists()


@pytest.mark.parametrize(("changes", "text"), [
    ({"id": "7"}, tonesite.BAD_MODEL_NUMBER), ({"model_url": None}, tonesite.BAD_ADDRESS),
    ({"model_url": "https://evil.test/x"}, tonesite.BAD_ADDRESS),
])
def test_a_bad_model_is_refused_before_any_request(site: StandIn, converter: list, tmp_path: Path, changes: dict, text: str) -> None:
    with pytest.raises(ToneError, match=re.escape(text)):
        tonesite.prepare_model(model(7, **changes), SECRET, tmp_path, "tool")
    assert site.seen == [] and converter == []


def test_errors_of_the_converter_pass_unchanged(site: StandIn, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class ConversionTimeout(ValueError):
        pass

    def fail(*_: object) -> list[str]:
        raise ConversionTimeout("later")

    site.gives(FILE, body=b"capture")
    monkeypatch.setattr(tonesite, "convert_batch", fail)
    with pytest.raises(ConversionTimeout):
        tonesite.prepare_model(model(7), SECRET, tmp_path, "tool")
