"""Puts this folder on the import path for the tests, and those of the modules (hxhost/editor.py)."""
import sys
from importlib.util import spec_from_file_location

import pytest

from hxhost import placeword
from hxhost.editor import PARTS, on_path

on_path()


class PartsFirst:
    """The shared tests put src/ first again when they are loaded: a module of parts/ is found here before any path is looked at."""

    @staticmethod
    def find_spec(name, path=None, target=None):
        file = PARTS / f"{name}.py"
        return spec_from_file_location(name, file) if path is None and file.is_file() else None


sys.meta_path.insert(0, PartsFirst)


@pytest.fixture(autouse=True)
def _numbered_from_000():
    """A test that chooses how presets are numbered chooses it for itself."""
    yield
    placeword.follow({})
