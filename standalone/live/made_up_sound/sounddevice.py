"""Stands in for sounddevice in the programs a check starts (rows_host.py --real puts it before the real one): a Floor whose
guitar plays by itself and whose main output is what it is given, each sound measured at another level than the last. No sound
device of this PC is looked for or opened."""
import os
from pathlib import Path

import numpy as np

IN, OUT = "Digital Audio Interface (Line 6 Helix)", "Speakers (Line 6 Helix)"
LEVELS = 1.0, 0.501, 0.708, 0.355                       # 0, -6, -3 and -9 dB
READINGS = 2                                            # of each sound (nam_level_flow)


def played():
    file = Path(os.environ.get("HXU_MADE_UP_SOUND", ""))
    return int(file.read_text()) if file.is_file() else 0


def note(count):
    Path(os.environ["HXU_MADE_UP_SOUND"]).write_text(str(count))


if played() % READINGS:                                 # (a scan stopped in the middle of a sound: the next begins with a new one)
    note((played() // READINGS + 1) * READINGS)


def query_devices():
    return [{"name": IN, "hostapi": 0, "max_input_channels": 8, "max_output_channels": 0},
            {"name": OUT, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 8}]


def query_hostapis(index):
    return {"name": "Windows WDM-KS"}


def rec(frames, samplerate, channels, device=None, dtype="float32"):
    t = np.arange(frames) / samplerate
    out = np.zeros((frames, channels), dtype)
    out[:, 6] = 0.2 * np.sin(2 * np.pi * 196 * t) * (0.6 + 0.4 * np.cos(2 * np.pi * 1.5 * t))
    return out


def playrec(signal, samplerate, channels, device=None, dtype="float32"):
    count = played()
    note(count + 1)
    out = np.zeros((len(signal), channels), dtype)
    out[:, 0] = out[:, 1] = signal[:, 6] * LEVELS[count // READINGS % len(LEVELS)]
    out[:, 6] = signal[:, 6]
    return out


def wait():
    pass
