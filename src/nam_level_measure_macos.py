"""nam_level_measure.py on the Mac (slice 4-5a, docs/MAC-PLAN.md): the same measurements, with the Floor found as
Core Audio's "HELIX Audio" (one device, 8 channels in and out) instead of Windows' WDM-KS pair. Runs as the measurer
nam_level.Meter starts (the Mac launcher's level_options), shipped beside nam_level_measure.py.

usage: nam_level_measure_macos.py --di DI.wav [--start 20] [--seconds 2] [--peak -6]
       nam_level_measure_macos.py --serve
"""
import sys

import nam_level_measure

DEVICE = 'HELIX Audio'
API = 'Core Audio'


def find_device(name, kind):
    """The Floor's device index for kind ('input' / 'output'). name: Windows' device name, unused here (the Mac has
    one device for both)."""
    import sounddevice as sd
    for index, device in enumerate(sd.query_devices()):
        if (sd.query_hostapis(device['hostapi'])['name'] == API and DEVICE in device['name']
                and device[f'max_{kind}_channels'] >= 8):
            return index
    raise RuntimeError(f'The Floor is not available as a USB audio device ({DEVICE}, 8 channels).')


# (measure, guitar_level and serve look find_device up in their module when they run)
nam_level_measure.find_device = find_device

if __name__ == '__main__':
    sys.exit(nam_level_measure.main())
