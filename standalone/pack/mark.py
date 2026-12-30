"""The last file of a package, resources/packed.json: that its build came to its end, whether it was to hold the two tools, and how many files
and bytes each part has. check_package.js holds the package against it (packed.js)."""
from __future__ import annotations

import json
from pathlib import Path

NAME = "packed.json"
SEAL = "_CodeSignature"                                  # (a Mac app's: made anew when the mark is in it)


def parts(root: Path, resources: Path) -> dict[str, list[int]]:
    """{a folder of resources, or "" for all else: [files, bytes]}. Links are not counted, nor an app's seal."""
    found: dict[str, list[int]] = {}
    for file in root.rglob("*"):
        if file.is_symlink() or not file.is_file() or file == resources / NAME or SEAL in file.parts:
            continue
        inside = file.relative_to(resources).parts if file.is_relative_to(resources) else ()
        part = found.setdefault(inside[0] if len(inside) > 1 else "", [0, 0])
        part[0] += 1
        part[1] += file.stat().st_size
    return found


def write(root: Path, resources: Path, with_tools: bool) -> None:
    (resources / NAME).write_text(json.dumps({"withTools": with_tools, "parts": parts(root, resources)}, indent=1), encoding="utf-8")
