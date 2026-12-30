"""Choose a tone on TONE3000's own site and fetch its NAM captures.

Everything the site sends is untrusted: names can hold any character, addresses can point anywhere. Codes and tokens
stay out of error texts, and this module writes no log at all.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import http.client
import json
import os
import queue
import re
import secrets
import socket
import socketserver
import tempfile
import threading
import time
import unicodedata
import urllib.request
import webbrowser
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple, Protocol, TypeGuard
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit

from captureconvert import convert_batch

SITE = "https://www.tone3000.com"
API = f"{SITE}/api/v1"
SITE_HOSTS = frozenset({"tone3000.com", "www.tone3000.com"})

MAX_BYTES = 4 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 15.0  # seconds of silence
LONGEST_READ = 60.0  # seconds for one whole answer, against a site that sends a byte now and then

GEARS = ("amp", "amp-cab", "pedal")
A2 = "2"
PAGE_SIZE = 300  # the most the site gives in one page
MAX_PAGES = 50

RETURN_PATH = "/callback"
VISITOR_TIMEOUT = 5  # seconds a connection to the return address may stay silent

STEM_LIMIT = 31  # characters an IR slot keeps of a name
DEVICE_NAMES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
                         | {f"{port}{digit}" for port in ("COM", "LPT") for digit in range(10)})

NO_CONNECTION = "TONE3000 cannot be reached. Check the internet connection and try again."
ACCESS_REFUSED = "TONE3000 refused access. Sign in again."
TOO_MANY_REQUESTS = "TONE3000 has had too many requests. Wait a minute and try again."
OTHER_STATUS = "TONE3000 could not answer the request (HTTP status {status})."
TOO_LARGE = "The file from TONE3000 is too large."
BAD_ADDRESS = "TONE3000 led to an unexpected or insecure address. Nothing was fetched from it."
BAD_REPLY = "TONE3000 sent an answer this program does not understand."
BAD_KEY = "The TONE3000 key is missing or is not a publishable key (t3k_pub_...)."
NO_VIEW = "The TONE3000 view could not be opened."
SIGN_IN_FAILED = "The sign-in at TONE3000 did not work. Try again."
NO_A2_MODEL = "This tone has no A2 model."
NOT_USABLE = "This tone cannot be used here. Pick a NAM tone of an amp, an amp with cab, or a pedal."
BAD_MODEL_NUMBER = "TONE3000 gave this model a number that cannot be used."

DOWNLOADING_TEXT = "Getting the capture from TONE3000..."
CHOOSE_MODEL_TEXT = "This tone has several models. Which one do you want?"
CANCELLED_TEXT = "No tone was picked."
UNNAMED_TEXT = "TONE3000 capture"

_links_lock = threading.Lock()


class ToneError(Exception):
    """Something went wrong with TONE3000; the text is fit to show to the player."""


class _RedirectsAreAnswers(urllib.request.HTTPRedirectHandler):
    """Stop urllib from following redirects: it would take the token along and accept http."""

    def http_error_302(self, req: Any, fp: Any, code: int, msg: str, headers: Any) -> None:
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _open(request: urllib.request.Request) -> http.client.HTTPResponse:
    """The only place that touches the network. Any status but 2xx is raised as HTTPError."""
    return urllib.request.build_opener(_RedirectsAreAnswers).open(request, timeout=TIMEOUT)


def read_url(url: str, *, token: str | None = None, form: Mapping[str, str] | None = None, limit: int = MAX_BYTES) -> bytes:
    """Fetch an address of the site; with `form` as a POST.

    The answer may come from another https host after a redirect. From the first foreign host on the token is left out,
    even if the way leads back to the site.
    """
    if token is not None and not _is_plain(token):
        raise ToneError(ACCESS_REFUSED)
    address = _encoded(url)
    if not _on_site(address):
        raise ToneError(BAD_ADDRESS)
    for _ in range(MAX_REDIRECTS + 1):
        if not _on_site(address):
            token = None
        answer = _request(address, token, form, limit)
        if isinstance(answer, bytes):
            return answer
        if form is not None:  # a form holds the sign-in code, which is for the first address only
            break
        address = answer
    raise ToneError(BAD_ADDRESS)


def _request(address: str, token: str | None, form: Mapping[str, str] | None, limit: int) -> bytes | str:
    """Send one request; gives the content, or the address of a redirect."""
    headers = {"User-Agent": "tonesite/1.0"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = None if form is None else urlencode(form).encode("ascii")
    # "from None" everywhere: the original errors can hold addresses and with them secrets.
    try:
        with _open(urllib.request.Request(address, data=body, headers=headers)) as answer:
            return _read_limited(answer, limit)
    except HTTPError as error:
        with error:
            return _redirect_target(address, error)
    except (OSError, http.client.HTTPException):
        raise ToneError(NO_CONNECTION) from None
    except ValueError:  # a host name that cannot exist, met on a redirect
        raise ToneError(BAD_ADDRESS) from None


def _read_limited(answer: http.client.HTTPResponse, limit: int) -> bytes:
    """Read at most `limit` bytes, whatever length the site states, and notice an answer that ends too early."""
    stated = answer.length
    content = bytearray()
    give_up = time.monotonic() + LONGEST_READ
    while len(content) != stated and (piece := answer.read1(65536)):
        content += piece
        if len(content) > limit:
            raise ToneError(TOO_LARGE)
        if time.monotonic() > give_up:
            raise ToneError(NO_CONNECTION)
    if stated is not None and len(content) != stated:
        raise ToneError(NO_CONNECTION)
    return bytes(content)


def _redirect_target(address: str, error: HTTPError) -> str:
    """Checked address a redirect leads to; every other status is an error for the player."""
    if error.code in (401, 403):
        raise ToneError(ACCESS_REFUSED) from None
    if error.code == 429:
        raise ToneError(TOO_MANY_REQUESTS) from None
    location = error.headers.get("Location")
    if error.code not in (301, 302, 303, 307, 308) or not location:
        raise ToneError(OTHER_STATUS.format(status=error.code)) from None
    try:
        target = urljoin(address, _encoded(location.encode("latin-1", "replace")))
    except ValueError:
        raise ToneError(BAD_ADDRESS) from None
    if not _https_host(target):
        raise ToneError(BAD_ADDRESS) from None
    return target


def _encoded(address: str | bytes) -> str:
    """Percent-encode spaces and letters outside ASCII, which addresses made from names can hold."""
    raw = address.encode("utf-8", "replace") if isinstance(address, str) else address
    if re.search(rb"[\x00-\x1f\x7f]", raw):
        raise ToneError(BAD_ADDRESS)
    return quote(raw, safe="%:/?#[]@!$&'()*+,;=~")


def _is_plain(text: object) -> TypeGuard[str]:
    """Printable ASCII without spaces: fit for a header or a query value."""
    return isinstance(text, str) and re.fullmatch(r"[\x21-\x7e]+", text) is not None


class Stopped(Protocol):
    """What select_tone asks while it waits; threading.Event fits."""

    def is_set(self) -> bool: ...


class _Answer(NamedTuple):
    """How a visit ended. All fields empty means that the player cancelled."""

    code: str = ""
    tone_id: int = 0
    error: str = ""


def select_tone(key: str, stopped: Stopped, *, open_browser: Callable[[str], object] = webbrowser.open) -> tuple[int, str] | None:
    """Let the player sign in and pick a tone; gives its number and an access token, or None when cancelled or stopped."""
    if not isinstance(key, str) or not re.fullmatch(r"t3k_pub_[A-Za-z0-9_-]+", key):
        raise ToneError(BAD_KEY)
    if stopped.is_set():
        return None
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with _ReturnDoor(state) as door:
        address = f"{API}/oauth/authorize?" + urlencode({
            "client_id": key, "redirect_uri": door.address, "response_type": "code", "state": state,
            "code_challenge": pkce_challenge(verifier), "code_challenge_method": "S256", "prompt": "select_tone",
            "format": "nam", "architecture": A2, "gears": "_".join(GEARS),
            "menubar": "true",  # its close button is the only cancel the site reports
        })
        try:
            opened = open_browser(address)
        except Exception:  # whatever went wrong in the caller's window, the player needs this one text
            opened = False
        if not opened:
            raise ToneError(NO_VIEW)
        answer = door.wait(stopped)
    if answer is None or answer == _Answer():
        return None
    if answer.error:
        raise ToneError(ACCESS_REFUSED if answer.error == "access_denied" else SIGN_IN_FAILED)
    token = _exchange(answer.code, verifier, door.address, key)
    return None if stopped.is_set() else (answer.tone_id, token)


def pkce_challenge(verifier: str) -> str:
    """S256 of RFC 7636: only who knows the verifier can later turn the code into a token."""
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def _exchange(code: str, verifier: str, return_address: str, key: str) -> str:
    """Turn the one-time code into an access token."""
    reply = _json_object(read_url(f"{API}/oauth/token", form={
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": return_address, "client_id": key,
    }))
    token = reply.get("access_token")
    if not _is_plain(token) or str(reply.get("token_type", "bearer")).lower() != "bearer":
        raise ToneError(BAD_REPLY)
    return token


class _ReturnDoor(ThreadingHTTPServer):
    """Web server on 127.0.0.1 to which the site sends the browser back. It lets exactly one answer in."""

    daemon_threads = True  # a silent visitor must not hold up the end
    allow_reuse_address = False  # on Windows, reuse would let another program take over the port

    def __init__(self, state: str) -> None:
        self._state = state
        self._answers: queue.SimpleQueue[_Answer] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._taken = False
        try:
            super().__init__(("127.0.0.1", 0), _Visitor)
        except OSError:
            raise ToneError(NO_VIEW) from None
        self.address = f"http://127.0.0.1:{self.server_address[1]}{RETURN_PATH}"

    def server_bind(self) -> None:
        """Bind without the name lookup of HTTPServer, which can take seconds."""
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]

    def __enter__(self) -> _ReturnDoor:
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.shutdown()
        self.server_close()

    def handle_error(self, request: object, client_address: object) -> None:
        """Keep quiet: the standard way prints a report for every broken connection."""

    def judge(self, query: str) -> _Answer | None:
        """The answer in a query, once; None when it does not belong to this visit, is incomplete or comes too late."""
        answer = _read_answer(query, self._state)
        with self._lock:
            if answer is None or self._taken:
                return None
            self._taken = True
            return answer

    def deliver(self, answer: _Answer) -> None:
        self._answers.put(answer)

    def wait(self, stopped: Stopped) -> _Answer | None:
        while not stopped.is_set():
            with contextlib.suppress(queue.Empty):
                return self._answers.get(timeout=0.2)
        return None


def _read_answer(query: str, state: str) -> _Answer | None:
    """Check the values the site returned. The state comes first: without it, any web page could end the visit."""
    try:
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=20)
    except ValueError:
        return None
    values = dict(pairs)
    if len(values) != len(pairs) or not hmac.compare_digest(values.get("state", "").encode(), state.encode()):
        return None
    if values.get("canceled") == "true":  # a code can come along, but without a tone it is of no use
        return _Answer()
    if values.get("error"):
        return _Answer(error=values["error"])
    code, number = values.get("code"), values.get("tone_id", "")
    if not _is_plain(code) or not re.fullmatch(r"[1-9][0-9]{0,17}", number):
        return None
    return _Answer(code=code, tone_id=int(number))


class _Visitor(BaseHTTPRequestHandler):
    """Answers one request with a fixed page that repeats nothing of what was sent."""

    server: _ReturnDoor
    timeout = VISITOR_TIMEOUT
    server_version, sys_version = "tonesite", ""

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        answer = self.server.judge(query) if path == RETURN_PATH else None
        if answer is None:
            self.send_error(400)
            return
        try:
            self._send_page(200, "All done. You can go back to the program.")
        finally:  # the answer counts even when the window is closed before it has the page
            self.server.deliver(answer)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self._send_page(code, "This page does not belong to the current sign-in.")

    def _send_page(self, status: int, text: str) -> None:
        page = f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>TONE3000</title><p>{text}</p></html>'.encode()
        self.send_response(status)
        for name, value in (
            ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(page))), ("Connection", "close"),
            ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'none'"),
        ):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(page)

    def log_message(self, format: str, *args: object) -> None:
        """Write nothing: the request line holds the sign-in code."""


def get_tone(tone_id: int, token: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A tone and all its A2 models, in the site's order."""
    if not _is_number(tone_id):
        raise ToneError(NOT_USABLE)
    tone = _json_object(read_url(f"{API}/tones/{tone_id}?architecture={A2}", token=token))
    if tone.get("id") != tone_id:
        raise ToneError(BAD_REPLY)
    if tone.get("format") != "nam" or tone.get("gear") not in GEARS:
        raise ToneError(NOT_USABLE)
    models = [model for model in _all_models(tone_id, token) if _is_a2(model.get("architecture_version"))]
    if not models:
        raise ToneError(NO_A2_MODEL)
    return tone, models


def _is_a2(version: object) -> bool:
    """The documentation gives the version as text; the same value as a whole number counts too."""
    return version == A2 or (type(version) is int and version == int(A2))


def _all_models(tone_id: int, token: str) -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        query = urlencode({"tone_id": tone_id, "architecture": A2, "page": page, "page_size": PAGE_SIZE})
        reply = _json_object(read_url(f"{API}/models?{query}", token=token))
        found, pages = reply.get("data"), reply.get("total_pages")
        if type(pages) is not int or pages > MAX_PAGES or not isinstance(found, list):
            raise ToneError(BAD_REPLY)
        if not all(isinstance(model, dict) for model in found):
            raise ToneError(BAD_REPLY)
        models += found
        if page >= pages:
            break
    return models


def _json_object(content: bytes) -> dict[str, Any]:
    try:
        value = json.loads(content)
    except (ValueError, RecursionError):
        raise ToneError(BAD_REPLY) from None
    if not isinstance(value, dict):
        raise ToneError(BAD_REPLY)
    return value


def prepare_model(model: Mapping[str, Any], token: str, workspace: str | Path, converter: str | Path) -> Path:
    """Download and convert one model; gives the .wav in `workspace`, with the capture beside it in `captures`.

    Errors of convert_batch pass unchanged, since callers tell them apart.
    """
    stem = file_stem(model.get("name"), model.get("id"))
    address = model.get("model_url")
    if not isinstance(address, str):
        raise ToneError(BAD_ADDRESS)
    content = read_url(address, token=token, limit=MAX_BYTES)
    workspace = Path(workspace)
    capture = workspace / "captures" / f"{stem}.nam"
    capture.parent.mkdir(parents=True, exist_ok=True)
    capture.write_bytes(content)
    [converted] = convert_batch([str(capture)], workspace, converter)
    result = workspace / f"{stem}.wav"
    os.replace(converted, result)
    if Path(converted).parent != workspace:
        with contextlib.suppress(OSError):  # only tidying: the folder convert_batch made is empty now
            Path(converted).parent.rmdir()
    return result


def shown_name(tone: Mapping[str, Any], model: Mapping[str, Any]) -> str:
    """Name for a list row. It is still plain text from the site: escape it before putting it into HTML."""
    parts = (_one_line(tone.get("title")), _one_line(model.get("name")))
    return " - ".join(part for part in parts if part) or UNNAMED_TEXT


def _one_line(text: object) -> str:
    """Drop line breaks, control characters and the marks that reverse the writing direction."""
    if not isinstance(text, str):
        return ""
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())


def file_stem(name: object, number: object) -> str:
    """File name without extension for a model; the number at its end keeps two models apart."""
    if not _is_number(number) or number >= 10 ** (STEM_LIMIT - 2):  # room for one letter and the space
        raise ToneError(BAD_MODEL_NUMBER)
    ending = f" {number}"
    room = STEM_LIMIT - len(ending)
    readable = _windows_safe(name)[:room].rstrip(" .") or "Model"[:room]
    # Windows looks only at what stands before the first dot, so "con.x 12" would still be the console.
    if (readable + ending).split(".")[0].rstrip().upper() in DEVICE_NAMES:
        readable = f"_{readable}"[:room].rstrip(" .")
    return readable + ending


def _windows_safe(name: object) -> str:
    """Plain ASCII without the characters Windows forbids; empty when nothing readable is left."""
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    text = text.translate(str.maketrans("[]{}", "()()"))
    text = " ".join(re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', " ", text).split()).strip(" .")
    return text if re.search(r"[A-Za-z0-9]", text) else ""


def _is_number(value: object) -> TypeGuard[int]:
    """True for a positive whole number; True itself is an int to Python but not to us."""
    return type(value) is int and value > 0


def tone_url(tone: Mapping[str, Any]) -> str:
    """Page to open for "show on the site"; an address that is not plainly the site's own is not trusted."""
    address = tone.get("url")
    if _is_plain(address) and _on_site(address):
        return address
    number = tone.get("id")
    if not _is_number(number):
        raise ToneError(NOT_USABLE)
    return f"{SITE}/tones/{number}"


def _on_site(address: str) -> bool:
    return _https_host(address) in SITE_HOSTS


def _https_host(address: str) -> str | None:
    """Host of an https address on the usual port and without a user name; None for every other address."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or port not in (None, 443) or "@" in parts.netloc:
        return None
    return parts.hostname


def remember_link(model_id: object, address: str) -> None:
    """Note a model's tone page for the HX Edit version. A convenience only, so no failure ever reaches the caller.

    The address is kept without query and fragment: that of a private tone carries a share token.
    """
    base = os.environ.get("LOCALAPPDATA")
    if not base or not _is_number(model_id) or not _is_plain(address) or not _on_site(address):
        return
    path = Path(base) / "HX Edit NAM" / "tone-links.json"
    with contextlib.suppress(OSError, ValueError, RecursionError), _links_lock:
        links = json.loads(path.read_text("utf-8")) if path.exists() else {}
        if isinstance(links, dict):
            links[str(model_id)] = re.split("[?#]", address, maxsplit=1)[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            _replace_file(path, json.dumps(links, indent=1))


def _replace_file(path: Path, text: str) -> None:
    """Swap in a finished file in one step, so that a reader never meets half of it."""
    handle, draft = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with open(handle, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(draft, path)
    except BaseException:
        Path(draft).unlink(missing_ok=True)
        raise
