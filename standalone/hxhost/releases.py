"""The newest release of a project on GitHub, asked for when the player chooses it, and how it compares with the one that is there.

The request names this program's family and nothing else: no version, no key, nothing of the user or the PC. The answer is anybody's text:
its size and types are checked, and of its addresses only a release page of the same project is used. Nothing is downloaded."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
from typing import Any, Optional
from urllib.parse import urlsplit

FIRMWARE = "https://github.com/Suddl3/hx-unbound-floor/releases"
PROGRAM = ""                                            # where this program's own releases are; "": nowhere yet
API = "https://api.github.com"
AGENT = "HX-Unbound"
MOST = 2 << 20                                          # bytes of an answer
LISTED = 5                                              # releases asked for: drafts and strange ones are passed over
UNREACHED = "GitHub could not be reached. Is this PC connected to the internet?"
WAIT, WHOLE = 10.0, 20.0                                # s for each part of an answer, and for all of it
NAME = 100                                              # characters of a release's name that are shown
SAME, NEWER, OLDER, UNKNOWN = "same", "newer", "older", "unknown"


class NoRelease(Exception):
    """In words for the player. page: whether the project's page may help all the same."""

    def __init__(self, words: str, page: bool = True):
        super().__init__(words)
        self.page = page


@dataclass(frozen=True)
class Release:
    """early: a preview of a release, as its makers mark it."""
    tag: str
    name: str
    day: str
    early: bool
    page: str


class SamePlace(urllib.request.HTTPRedirectHandler):
    """A project that was renamed is found again; no other server is asked."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl) if old[:2] == new[:2] else None


def newest(releases: str, api: str = API) -> Release:
    """Of the project whose releases are at this address. NoRelease says why there is none."""
    path = urlsplit(releases).path.removesuffix("/releases")
    request = urllib.request.Request(f"{api}/repos{path}/releases?per_page={LISTED}",
                                     headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.build_opener(SamePlace).open(request, timeout=WAIT) as answer:
            listed = json.loads(_whole(answer))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise NoRelease("GitHub has no releases there.") from error
        raise NoRelease("GitHub refused the question: too many were asked from this connection. Try again in an hour." if error.code in (403, 429)
                        else f"GitHub refused the question ({error.code}). Try again later.") from error
    except OSError as error:
        raise NoRelease(UNREACHED, page=False) from error
    except (HTTPException, ValueError, RecursionError) as error:
        raise NoRelease("GitHub gave an answer that this editor cannot read.") from error
    if not isinstance(listed, list):
        raise NoRelease("GitHub gave an answer that this editor cannot read.")
    found = [each for each in (_release(entry, releases) for entry in listed[:LISTED]) if each]
    if listed and not found and not all(isinstance(entry, dict) and entry.get("draft") is True for entry in listed):
        raise NoRelease("GitHub gave an answer that this editor cannot read.")
    if not found:
        raise NoRelease("There is no release yet.")
    return max(found, key=lambda each: each[0])[1]


def _whole(answer: Any) -> bytes:
    end, parts, size = time.monotonic() + WHOLE, [], 0
    while part := answer.read(1 << 16):
        size += len(part)
        if size > MOST:
            raise ValueError("too long an answer")
        if time.monotonic() > end:
            raise TimeoutError("too slow an answer")
        parts.append(part)
    return b"".join(parts)


def _release(entry: Any, releases: str) -> Optional[tuple[datetime, Release]]:
    """(when, the release), or None for a draft or what is no release."""
    if not isinstance(entry, dict) or entry.get("draft") is not False:
        return None
    tag, name, when, page = (entry.get(key) for key in ("tag_name", "name", "published_at", "html_url"))
    if not isinstance(tag, str) or not isinstance(when, str) or not (tag := _line(tag)):
        return None
    try:
        at = datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return at, Release(tag, _line(name) if isinstance(name, str) and _line(name) else tag, f"{at.day} {at:%B %Y}", entry.get("prerelease") is True,
                       page if isinstance(page, str) and page_of(page, releases) else releases)


def _line(text: str) -> str:
    """One line of it, without what is not to be seen."""
    return " ".join("".join(c if c.isprintable() else " " for c in text[:10 * NAME]).split())[:NAME].rstrip()


def page_of(url: str, releases: str) -> bool:
    """Whether this is the page of one release of that project."""
    return re.fullmatch(re.escape(releases) + r"/tag/[A-Za-z0-9._+-]{1,100}", url) is not None and not url.endswith(("/.", "/.."))


def release_of(firmware: Any) -> str:
    """The release (its tag) that a Floor's firmware says it is, or "". What it tells of itself, a floor_firmware.FloorFirmware, has its
    blocks and functions but no release."""
    said = getattr(firmware, "release", "")
    return said if isinstance(said, str) else ""


def compared(there: str, tag: str) -> str:
    """What the release with this tag is beside the one that is there: SAME, NEWER, OLDER, or UNKNOWN."""
    if there and there == tag:
        return SAME
    one, other = _numbers(there), _numbers(tag)
    if one is None or other is None:
        return UNKNOWN
    return SAME if one == other else NEWER if other > one else OLDER


def _numbers(version: str) -> Optional[tuple]:
    """v1.2.0 as (1, 2); None for what has more than numbers."""
    if not re.fullmatch(r"v?[0-9]{1,6}(\.[0-9]{1,6}){0,4}", version):
        return None
    numbers = [int(part) for part in version.removeprefix("v").split(".")]
    while numbers and not numbers[-1]:
        numbers.pop()
    return tuple(numbers)
