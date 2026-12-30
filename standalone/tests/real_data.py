"""Real data for the tests, by environment variables: HXU_TEST_PRESETS (a folder of *.bin), HXU_TEST_RECORDING (one .bin or more),
HX_EDIT_DIR (HX Edit's folder). Tests that need one skip without it."""

import functools
import os
from pathlib import Path

import pytest


def path_of(name):
    value = os.environ.get(name)
    if not value or not Path(value).exists():
        pytest.skip(f'{name} is not set')
    return Path(value)


def recordings(beside=False):
    """HXU_TEST_RECORDING may name several, os.pathsep between them. beside: with the others in their folders."""
    paths = [Path(p) for p in os.environ.get('HXU_TEST_RECORDING', '').split(os.pathsep) if p]
    if not paths or not all(p.exists() for p in paths):
        pytest.skip('HXU_TEST_RECORDING is not set')
    return paths + [p for folder in dict.fromkeys(p.parent for p in paths) for p in sorted(folder.glob('*.bin')) if p not in paths] \
        if beside else paths


@functools.lru_cache(None)
def preset_files():
    return tuple(sorted(path_of('HXU_TEST_PRESETS').glob('*.bin')))
