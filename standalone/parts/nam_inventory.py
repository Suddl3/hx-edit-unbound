"""What the modules of src/ look for under this name. In this program only the host has the Floor's USB link (hxhost/floorusb.py)
and gives it to them (hxhost/toollink.py), so a module that would open one of its own finds no Floor."""
from captureconvert import is_nam_profile, is_pedal_profile  # noqa: F401


def device_path():
    return None


def open_link(where):
    raise OSError(f"The Floor is reached through the host's link only, not at {where}")
