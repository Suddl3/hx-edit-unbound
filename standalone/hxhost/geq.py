"""The Floor's Global EQ: settings 190..203. Ranges and Reset's defaults are HX Edit's (PROTOCOL.md, "Global EQ").

Reset is this editor's: what HX Edit's own Reset writes is not recorded. It writes the defaults of 190..201 and leaves
Apply EQ and On.

The list of the Floor's answer (0x4c) holds 190..202 in this order; 203 (On) is told beside it.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple, Optional


class Setting(NamedTuple):
    number: int
    lo: float
    hi: float
    default: Optional[float] = None     # what Reset writes; None: Reset leaves it
    whole: bool = False
    switch: bool = False


def _band(first: int, low: float, high: float, frequency: float) -> tuple:
    return (Setting(first, low, high, frequency), Setting(first + 1, 0.1, 10.0, 0.707),
            Setting(first + 2, -12.0, 12.0, 0.0))


APPLY, ON = 202, 203
SETTINGS = {s.number: s for s in (
    *_band(190, 20.0, 500.0, 110.0), *_band(193, 125.0, 8000.0, 2000.0), *_band(196, 500.0, 18000.0, 8000.0),
    Setting(199, 19.9, 1000.0, 19.9),           # Low Cut; the bottom is Off
    Setting(200, 1000.0, 20100.0, 20100.0),     # High Cut; the top is Off
    Setting(201, -60.0, 12.0, 0.0),             # Level
    Setting(APPLY, 1, 3, whole=True),           # 1 = 1/4", 2 = XLR, 3 = both
    Setting(ON, 0, 1, switch=True),
)}
FIRST = min(SETTINGS)


# The tuner's settings a restore may write (live/settings2.py). Its offsets of strings 4 to 6 are 91, 92 and 93, but which names a
# backup has for them is not sure.
TUNER = {s.number: s for s in (Setting(86, 425.0, 455.0), Setting(87, 0, 1, switch=True), *(Setting(n, -25, 25, whole=True) for n in (88, 89, 90)),
                               Setting(133, 0, 1, whole=True))}


RESTORED = {**SETTINGS, **TUNER}


def fits(number: Any, value: Any, settings: dict = SETTINGS) -> Optional[Any]:
    """The value as it is to be written, or None: no such setting, the wrong kind or out of its range."""
    setting = settings.get(number) if type(number) is int else None
    if setting is None:
        return None
    if setting.switch:
        return value if type(value) is bool else None
    if type(value) not in ((int,) if setting.whole else (int, float)):
        return None
    if not (math.isfinite(value) and setting.lo <= value <= setting.hi):
        return None
    return value if setting.whole else float(value)


def held(on: bool, values: tuple) -> dict:
    """The answer of 0x4c as {setting: value}."""
    return {**{FIRST + place: value for place, value in enumerate(values)}, ON: bool(on)}


def same(asked: Any, took: Any) -> bool:
    """Whether the Floor holds what was written: it keeps floats in 32 bits, and a backup has six digits of them."""
    if isinstance(asked, float):
        return isinstance(took, (int, float)) and math.isclose(took, asked, rel_tol=1e-5, abs_tol=1e-6)
    return took == asked
