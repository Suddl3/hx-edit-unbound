"""The player's TONE3000 Publishable Key: kept in this program's own folder, else HX Edit Unbound's (only read). It is never logged,
and no window is told more than where it comes from."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from .editor import module
from .whole import put_in_place

FILE, NAME = "tone3000-publishable-key", "T3K_PUBLISHABLE_KEY"
FORM = re.compile(r"t3k_pub_\S+")                       # (as setup.ps1 checks it)


class ToneKey:
    """own: this program's data folder. other: HX Edit Unbound's, if there is one."""

    def __init__(self, own: Path, other: Optional[Path] = None):
        self._own, self._other = Path(own) / FILE, other / FILE if other else None

    def _find(self) -> tuple[str, str]:
        """(where it comes from, the key): the environment's goes first, as in HX Edit Unbound."""
        read, given = module("capture_facts").publishable_key, (os.environ.get(NAME) or "").strip()
        if given and (key := read({NAME: given})):
            return "environment", key
        for source, file in (("own", self._own), ("unbound", self._other)):
            if file and (key := read({}, file)):
                return source, key
        return "", ""

    def read(self) -> str:
        return self._find()[1]

    def view(self) -> dict:
        return {"from": self._find()[0], "own": self._own.is_file()}

    def keep(self, text: str) -> bool:
        """False: that is no Publishable Key."""
        key = text.strip()
        if not FORM.fullmatch(key):
            return False
        self._own.parent.mkdir(parents=True, exist_ok=True)
        part = self._own.with_suffix(".part")
        part.write_text(key + "\n", encoding="utf-8")
        put_in_place(part, self._own)
        return True

    def forget(self) -> None:
        self._own.unlink(missing_ok=True)
