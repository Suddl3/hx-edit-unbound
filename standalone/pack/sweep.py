"""Run with the package's own Python: everything the host may load only later is there. Opens no device.

    resources\\python\\python.exe sweep.py <resources folder> <scratch folder>
"""
from __future__ import annotations

import importlib
import pkgutil
import re
import subprocess
import sys
from pathlib import Path

resources, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
app, python = resources / "app", resources / "python"
sys.path[:0] = [str(app / "standalone"), str(app / "standalone" / "parts"), str(app / "src")]
failed = []

import hxhost                                            # noqa: E402
from hxhost.platforms import venv_python                 # noqa: E402

names = [f"hxhost.{m.name}" for m in pkgutil.iter_modules(hxhost.__path__)
         if m.name != "signature" or sys.platform == "win32"]      # (it asks Windows, and is loaded only there)
for file in (app / "standalone" / "hxhost").glob("*.py"):
    names += re.findall(r"""\bmodule\(["'](\w+)["']\)""", file.read_text(encoding="utf-8"))
# (sounddevice and libusb are looked for as files: loading them would list this PC's devices)
names += ["numpy", "PIL.Image", "soundfile", "msgpack", "usb.core", "libusb_package", "tkinter", "venv", "ensurepip"]
for name in sorted(set(names)):
    try:
        importlib.import_module(name)
    except BaseException as error:                       # noqa: BLE001 (SystemExit too: all are findings)
        failed.append(f"{name}: {type(error).__name__}: {error}")
for name, module in list(sys.modules.items()):
    origin = getattr(module, "__file__", None)
    if origin and name != "__main__" and not Path(origin).resolve().is_relative_to(resources):
        failed.append(f"{name} came from outside the package: {origin}")
SITE = {"win32": "Lib"}.get(sys.platform, f"lib/python{sys.version_info.major}.{sys.version_info.minor}") + "/site-packages/"
SOUND = SITE + "_sounddevice_data/portaudio-binaries/"
for pattern in {"win32": (SOUND + "libportaudio64bit.dll", SITE + "libusb_package/libusb-1.0.dll"),
                "darwin": (SOUND + "libportaudio.dylib", SITE + "libusb_package/libusb-1.0.dylib")}.get(
                    sys.platform, (SITE + "libusb_package/libusb-1.0.so",)):     # (Linux: PortAudio is the system's)
    if not (python / pattern).is_file():
        failed.append(f"missing: {pattern}")
# (the training tools make their own Python from this one: parts/nam_tools.py)
made = subprocess.run([sys.executable, "-m", "venv", str(scratch / "train venv")], capture_output=True, text=True, timeout=180)
if made.returncode:
    failed.append("venv: " + (made.stderr or made.stdout)[-300:])
elif subprocess.run([str(venv_python(scratch / "train venv")), "-m", "pip", "--version"], capture_output=True).returncode:
    failed.append("venv: its pip does not run")
# (what the program looks for beside itself)
import floor_lite_store                                  # noqa: E402
import floor_send                                        # noqa: E402

notes = []
for name, found in (("helix-lt-nam", floor_lite_store.converter_path().is_file()), ("hx-unbound-floor", floor_send.tools_current({}))):
    if not (resources / name).is_dir():
        notes.append(f"note {name} is not packed: the program downloads it when it is needed")
    elif not found:
        failed.append(f"{name} is packed, but the program does not find it or needs a newer one")
print(f"{len(set(names))} modules")
for line in notes + failed:
    print(line)
sys.exit(1 if failed else 0)
