"""What licenses/THIRD-PARTY.md says of the packages for Linux and a Mac: their parts, for the rules of notices.py. The files are named there as
in the Windows package (place), so that the pictures, the packages and the two tools are found by the same patterns.

The bundled Python is python-build-standalone's: the libraries its modules are made with are inside them. texts_unix/ has the text of
each, from that project at the release that is packed."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from notices import FFMPEG, LIBUSB, M4, PY, SITE, SOUNDS, Part, fixed_parts as windows_parts

TEXTS = Path(__file__).resolve().parent / "texts_unix"
FOLDER = "python-build"                                  # under licenses/
RELEASE = "20261215"
BUILD = "https://github.com/astral-sh/python-build-standalone"
CHROMIUM = "156.0.8078.159"                              # (Electron 45.8.2's)
LOOKED_UP = {"Electron": "45.8.2", "Python": "3.12.16", "OpenSSL": "3.5.10", "expat": "2.11.0", "libusb-package": "1.0.30.1", "sounddevice": "0.5.6",
             "soundfile": "0.14.0", "numpy": "2.5.5", "pillow": "13.0.0"}
OURS = ("hx-unbound", "hx-unbound.png", "allow-floor.sh", "70-hx-unbound.rules", "resources/hx-unbound.icns", "resources/en.lproj/", "Contents/Info.plist",
        "Contents/PkgInfo")
_OTHERS = re.compile(r"(^|/)([^/]+\.libs|\.dylibs|_soundfile_data|_sounddevice_data|libusb_package)/.*\.(so|dylib)(\.[\d.]+)?$")


def of_others(file: str) -> bool:
    """Whether a file of an installed package is a library of somebody else, which needs a part of its own."""
    return bool(_OTHERS.search(file))


def place(file: str, system: str) -> str:
    """A packed file as the parts name it; "" for one of this program's own."""
    if system == "darwin":
        file = re.sub(r"^Contents/Resources/", "resources/", file)
        file = re.sub(r"^resources/licenses/", "licenses/", file)
    file = re.sub(r"^resources/python/lib/python3\.\d+/", PY + "Lib/", file)
    return "" if file.startswith(OURS[5]) or file in OURS else file


def packed_versions(electron: str, pip: str) -> dict[str, str]:
    """Asked of the Python that is copied, the one this runs in. pip: its wheel's name."""
    import pyexpat
    import ssl
    return {"Electron": electron.strip().removeprefix("v"), "Python": sys.version.split()[0], "OpenSSL": ssl.OPENSSL_VERSION.split()[1],
            "expat": pyexpat.EXPAT_VERSION.removeprefix("expat_"), "pip": pip.split("-")[1]}


def fixed_parts(v: dict[str, str]) -> list[Part]:
    python, more = "python/LICENSE.txt", "python/python-incorporated-software.rst"
    unknown = {name: "-" for name in ("Chromium", "SQLite", "libmpdec", "zlib", "bzip2", "Tcl/Tk", "libsndfile", "libusb", "PortAudio")}
    same = [part for part in windows_parts({**unknown, **v}) if any(pattern.startswith((M4, SOUNDS, "resources/app/", "resources/hx-unbound-floor/"))
                                                                    for pattern in part.files)]
    return [
        Part("FFmpeg (libffmpeg, in Electron)", "LGPL-2.1-or-later", ("electron/LICENSES.chromium.html", "libusb/libusb-COPYING.txt"),
             f"https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/{FFMPEG}", ("libffmpeg.so", "Contents/Frameworks/*/libffmpeg.dylib"),
             f"with Chromium {CHROMIUM}"),
        Part("Electron, with Chromium and Node.js", "MIT and others", ("electron/LICENSE", "electron/LICENSES.chromium.html"),
             f"https://github.com/electron/electron/tree/v{v['Electron']}",
             ("hx-unbound-window", "chrome-sandbox", "chrome_crashpad_handler", "*.pak", "icudtl.dat", "snapshot_blob.bin", "v8_context_snapshot.bin",
              "libvk_swiftshader.so", "libvulkan.so.1", "vk_swiftshader_icd.json", "Contents/MacOS/HX Unbound", "Contents/Frameworks/*"), v["Electron"]),
        Part("pip (a wheel, for the training tools' own Python)", "MIT and others", ("pip/LICENSE.txt",), "https://github.com/pypa/pip",
             (PY + "Lib/ensurepip/_bundled/pip-*.whl",), v["pip"]),
        Part(f"Python, as python-build-standalone {RELEASE} makes it, with the libraries in it: OpenSSL, SQLite, expat, libffi, mpdecimal, bzip2, XZ's "
             "liblzma, zlib, zstd, libuuid, libedit, ncurses, Tcl/Tk, and on Linux the X11 libraries, FreeType and fontconfig", "PSF-2.0 and others",
             (python, more, *(f"{FOLDER}/{file.name}" for file in sorted(TEXTS.iterdir()))),
             f"{BUILD}/releases/tag/{RELEASE}, https://github.com/python/cpython/tree/v{v['Python']}",
             (PY + "bin/python*", PY + "Lib/lib-dynload/*", PY + "Lib/**", PY + "lib/libpython3*", PY + "lib/libtcl9*", PY + "lib/libtk9*", PY + "lib/libncursesw*",
              PY + "lib/tcl9*", PY + "lib/tk9*", PY + "lib/itcl4*", PY + "lib/thread3*"), v["Python"]),
        Part("libusb (libusb-1.0, in libusb-package)", "LGPL-2.1-or-later", ("libusb/libusb-COPYING.txt", "libusb/libusb-AUTHORS.txt"),
             f"https://github.com/libusb/libusb/tree/{LIBUSB}", (SITE + "libusb_package/libusb-1.0*",), "with libusb-package"),
        Part("libsndfile (in soundfile), with FLAC, LAME, mpg123, Ogg, Opus and Vorbis", "LGPL-2.1-or-later; of the others see the text",
             ("soundfile/_soundfile_data/COPYING", "soundfile/licensing/license_notes.md"),
             "https://github.com/libsndfile/libsndfile; of the others: soundfile/licensing/license_notes.md", (SITE + "_soundfile_data/libsndfile*",), "with soundfile"),
        Part("PortAudio (in sounddevice)", "MIT", ("portaudio/portaudio.txt",), "https://github.com/PortAudio/portaudio",
             (SITE + "_sounddevice_data/portaudio-binaries/libportaudio.dylib",), "with sounddevice"),
        Part("OpenBLAS and the GCC runtime (in numpy)", "BSD-3-Clause; the runtime GPL-3.0-or-later WITH GCC-exception-3.1", ("numpy/licenses/LICENSE.txt",),
             "https://github.com/OpenMathLib/OpenBLAS", (SITE + "numpy.libs/*", SITE + "numpy/.dylibs/*"), "with numpy"),
        Part("Picture libraries (in pillow)", "see the text", ("pillow/licenses/LICENSE",), "https://github.com/python-pillow/Pillow",
             (SITE + "pillow.libs/*", SITE + "PIL/.dylibs/*"), "with pillow"),
        *same,
    ]


def third_party(text: str) -> str:
    """notices.third_party's list, as it is for these packages."""
    return (text.replace("The LGPL libraries are separate DLLs:", "The LGPL libraries are files of their own:").rstrip("\n")
            + f"\n- {FOLDER}/: {BUILD}/tree/{RELEASE} (LICENSE.*.txt)\n")
