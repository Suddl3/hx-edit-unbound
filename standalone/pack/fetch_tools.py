"""Checkouts of the converter and the Floor tools as setup.ps1 names them (address and commit), for build_package.py --tools FOLDER.

    python pack/fetch_tools.py FOLDER
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import contents


def wanted(setup: str) -> dict[str, tuple[str, str]]:
    """{checkout: (address, commit)}."""
    commits, found = contents.tool_versions(setup), {}
    for name, word in contents.TOOLS.items():
        line = re.search(rf"^\${word.replace('Commit', 'Repo')}\s*=\s*'(https://[^']+)'", setup, re.MULTILINE)
        if not line:
            raise ValueError(f"setup.ps1 names no address for {name}")
        found[name] = (line[1], commits[name])
    return found


def main(folder: Path) -> None:
    setup = (Path(__file__).resolve().parents[2] / "setup.ps1").read_text(encoding="utf-8")
    for name, (address, commit) in wanted(setup).items():
        to = folder / name
        to.mkdir(parents=True, exist_ok=True)
        for command in (["init", "--quiet"], ["fetch", "--quiet", "--depth", "1", address, commit],
                        ["-c", "advice.detachedHead=false", "checkout", "--quiet", "FETCH_HEAD"]):
            subprocess.run(["git", "-C", str(to), *command], check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
