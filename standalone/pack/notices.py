"""licenses/THIRD-PARTY.md of the package: every part that others made, with the version really packed, its licence, where the text
is and where the part comes from. The build stops when a packed file belongs to no part here, or when a text here was taken for
another version than the packed one. texts/ holds what the parts do not bring themselves; TAKEN says where each was taken from."""
from __future__ import annotations

import ctypes
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

import contents

TEXTS = Path(__file__).resolve().parent / "texts"
RAW = "https://raw.githubusercontent.com"
LIBUSB = "87a55632db62c9bdc58cd31d3ccfa673f1bb017f"          # (the libusb that libusb-package 1.0.30.1 has as its submodule)
FFMPEG = "9db86ce5b5b454dfc96c435f9f0723012980c37f"          # (ffmpeg_revision in Chromium 156.0.8078.159's DEPS, Electron 45.8.2's)
TAKEN = {                                                    # file in texts/: its address
    "python-incorporated-software.rst": f"{RAW}/python/cpython/v3.12.7/Doc/license.rst",
    "openssl.txt": f"{RAW}/openssl/openssl/openssl-3.0.15/LICENSE.txt",
    "expat.txt": f"{RAW}/libexpat/libexpat/R_2_6_3/expat/COPYING",
    "portaudio.txt": f"{RAW}/PortAudio/portaudio/v19.7.0/LICENSE.txt",
    "libusb-COPYING.txt": f"{RAW}/libusb/libusb/{LIBUSB}/COPYING",
    "libusb-AUTHORS.txt": f"{RAW}/libusb/libusb/{LIBUSB}/AUTHORS",
    "roboto-OFL.txt": f"{RAW}/googlefonts/roboto-3-classic/main/OFL.txt",
}
# What was looked up for one version of a part: another one packed stops the build, so that it is looked up again
LOOKED_UP = {"Electron": "45.8.2", "Python": "3.12.7", "OpenSSL": "3.0.15", "expat": "2.6.3", "PortAudio": "19.7.0",
             "libusb-package": "1.0.30.1"}

# Programs, libraries, pictures, sounds and fonts: never covered by a pattern that takes a whole folder ("/**")
NAMED = frozenset((".dll", ".exe", ".pyd", ".whl", ".node", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico", ".wav",
                   ".mp3", ".ogg", ".flac", ".ttf", ".otf", ".woff", ".woff2", ".nam", ".so", ".dylib"))
OURS = ("resources/app/*.py", "resources/app/*.pyw", "resources/app/*.js", "resources/app/*.html", "resources/app/*.json",
        "resources/app/*.csv", "resources/app/requirements-train.txt")


@dataclass(frozen=True)
class Part:
    name: str
    licence: str
    texts: tuple                                             # under licenses/
    source: str
    files: tuple                                             # patterns, from the package's folder; "x/**" is all of x but NAMED and installed packages
    version: str = ""
    exact: frozenset = field(default_factory=frozenset)      # files by name, for an installed package


PY, DLLS, SITE = "resources/python/", "resources/python/DLLs/", "resources/python/Lib/site-packages/"
SOUNDS = "resources/hx-unbound-floor/helix-floor/floor/sounds/metronome/"
M4 = "resources/hx-unbound-floor/helix-floor/floor/m4/"
# Python's own compiled modules; one that is not here can hold a library of others
PYDS = ("_asyncio _ctypes _ctypes_test _elementtree _hashlib _msi _multiprocessing _overlapped _queue _socket _sqlite3 _ssl _testbuffer "
        "_testcapi _testclinic _testconsole _testimportmultiple _testinternalcapi _testmultiphase _testsinglephase _tkinter _uuid _wmi "
        "_zoneinfo select unicodedata winsound").split()


def packed_versions(root: Path, electron: str) -> dict[str, str]:
    """{part: version}, asked of the packed files or of the Python that is copied (the one this runs in)."""
    import _decimal
    import pyexpat
    import sqlite3
    import ssl
    import zlib

    def said(file: str, pattern: str) -> str:
        path = next(iter(sorted(root.glob(file))), None)
        found = path and re.search(pattern.encode(), path.read_bytes())
        if not found:
            raise SystemExit(f"notices.py finds no version in {file}")
        return found[1].decode()

    return {
        "Electron": electron.strip().removeprefix("v"), "Chromium": said("*.exe", r"Chrome/([\d.]+)"),
        "Python": sys.version.split()[0], "OpenSSL": ssl.OPENSSL_VERSION.split()[1], "SQLite": sqlite3.sqlite_version,
        "expat": pyexpat.EXPAT_VERSION.removeprefix("expat_"), "libmpdec": _decimal.__libmpdec_version__,
        "zlib": zlib.ZLIB_RUNTIME_VERSION, "bzip2": said(DLLS + "_bz2.pyd", r"(\d\.\d\.\d), \d+-\w+-\d{4}"),
        "Tcl/Tk": said(PY + "tcl/tcl8.*/init.tcl", r"package require -exact Tcl ([\d.]+)"),
        "pip": said(PY + "Lib/ensurepip/_bundled/pip-*.whl", r"pip-([\d.]+)\.dist-info"),
        "PortAudio": said(SITE + "_sounddevice_data/portaudio-binaries/*.dll", r"PortAudio V([\d.]+)"),
        "libsndfile": said(SITE + "_soundfile_data/*.dll", r"libsndfile-(\d+\.\d+\.\d+)"),
        "libusb": libusb_version(root / SITE / "libusb_package" / "libusb-1.0.dll"),
    }


def libusb_version(dll: Path) -> str:
    """Asks the library itself, which opens and lists nothing for it."""
    class Version(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint16) for name in ("major", "minor", "micro", "nano")]
    library = ctypes.CDLL(str(dll))
    library.libusb_get_version.restype = ctypes.POINTER(Version)
    found = library.libusb_get_version().contents
    text = f"{found.major}.{found.minor}.{found.micro} (build {found.nano})"
    ctypes.windll.kernel32.FreeLibrary(ctypes.c_void_p(library._handle))      # (else the made folder cannot be deleted)
    return text


def fixed_parts(v: dict[str, str]) -> list[Part]:
    """v: packed_versions. Every part that is not an installed Python package or a checkout. (Those in hx-unbound-floor: only where it is packed.)"""
    python = "python/LICENSE.txt"
    more = "python/python-incorporated-software.rst"
    return [
        Part("FFmpeg (ffmpeg.dll, in Electron)", "LGPL-2.1-or-later", ("electron/LICENSES.chromium.html", "libusb/libusb-COPYING.txt"),
             f"https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/{FFMPEG}", ("ffmpeg.dll",), f"with Chromium {v['Chromium']}"),
        Part("Direct3D shader compiler (d3dcompiler_47.dll, in Electron)", "Microsoft Windows SDK terms",
             ("https://learn.microsoft.com/en-us/legal/windows-sdk/redist",), "Microsoft", ("d3dcompiler_47.dll",), "with Electron"),
        Part("Electron, with Chromium and Node.js", "MIT and others", ("electron/LICENSE", "electron/LICENSES.chromium.html"),
             f"https://github.com/electron/electron/tree/v{v['Electron']}",
             ("HX Unbound.exe", "*.pak", "icudtl.dat", "snapshot_blob.bin", "v8_context_snapshot.bin", "dxcompiler.dll", "electron_wer.dll",
              "vk_swiftshader.dll", "vk_swiftshader_icd.json", "vulkan-1.dll"), v["Electron"]),
        Part("OpenSSL (libcrypto, libssl)", "Apache-2.0", ("openssl/openssl.txt",), "https://github.com/openssl/openssl",
             (DLLS + "libcrypto-3.dll", DLLS + "libssl-3.dll"), v["OpenSSL"]),
        Part("SQLite (sqlite3.dll)", "public domain", ("https://sqlite.org/copyright.html",), "https://sqlite.org", (DLLS + "sqlite3.dll",), v["SQLite"]),
        Part("libffi (libffi-8.dll)", "MIT", (python,), "https://github.com/libffi/libffi", (DLLS + "libffi-8.dll",), "with Python"),
        Part("expat (in pyexpat.pyd)", "MIT", ("expat/expat.txt",), "https://github.com/libexpat/libexpat", (DLLS + "pyexpat.pyd",), v["expat"]),
        Part("libmpdec, of mpdecimal (in _decimal.pyd)", "BSD-2-Clause", (more,), "https://www.bytereef.org/mpdecimal/",
             (DLLS + "_decimal.pyd",), v["libmpdec"]),
        Part("bzip2 (in _bz2.pyd)", "bzip2-1.0.6", (python,), "https://sourceware.org/bzip2/", (DLLS + "_bz2.pyd",), v["bzip2"]),
        Part("liblzma, of XZ Utils (in _lzma.pyd)", "public domain", ("https://tukaani.org/xz/",), "https://github.com/tukaani-project/xz",
             (DLLS + "_lzma.pyd",), "with Python"),
        Part("zlib (in Python and zlib1.dll)", "Zlib", (more,), "https://zlib.net", (DLLS + "zlib1.dll",), v["zlib"] + " in Python"),
        Part("Tcl/Tk, with Tix", "TCL", (python, "tcl-tk/tk8.6/license.terms"), "https://www.tcl-lang.org",
             (DLLS + "tcl86t.dll", DLLS + "tk86t.dll", PY + "tcl/*"), v["Tcl/Tk"]),
        Part("pip (a wheel, for the training tools' own Python)", "MIT and others", ("pip/LICENSE.txt",), "https://github.com/pypa/pip",
             (PY + "Lib/ensurepip/_bundled/pip-*.whl",), v["pip"]),
        Part("Microsoft Visual C++ runtime", "Microsoft terms, see python/LICENSE.txt", (python,), "Microsoft",
             (PY + "vcruntime140*.dll", SITE + "numpy.libs/msvcp140-*.dll"), "with Python and numpy"),
        Part("Python, with the software it lists", "PSF-2.0 and others", (python, more), f"https://github.com/python/cpython/tree/v{v['Python']}",
             (PY + "python*.exe", PY + "python3*.dll", PY + "LICENSE.txt", PY + "Lib/venv/scripts/nt/python*.exe",
              *(DLLS + name + ".pyd" for name in PYDS), DLLS + "py*.ico", DLLS + "python_lib.cat", PY + "Lib/**"), v["Python"]),
        Part("libusb (libusb-1.0.dll, in libusb-package)", "LGPL-2.1-or-later", ("libusb/libusb-COPYING.txt", "libusb/libusb-AUTHORS.txt"),
             f"https://github.com/libusb/libusb/tree/{LIBUSB}", (SITE + "libusb_package/libusb-1.0.dll",), v["libusb"]),
        Part("libsndfile (in soundfile), with FLAC, LAME, mpg123, Ogg, Opus and Vorbis", "LGPL-2.1-or-later; of the others see the text",
             ("soundfile/_soundfile_data/COPYING", "soundfile/licensing/license_notes.md"),
             f"https://github.com/libsndfile/libsndfile/tree/{v['libsndfile']}; of the others: soundfile/licensing/license_notes.md",
             (SITE + "_soundfile_data/libsndfile_x64.dll",), v["libsndfile"]),
        Part("PortAudio (in sounddevice)", "MIT", ("portaudio/portaudio.txt",), "https://github.com/PortAudio/portaudio",
             (SITE + "_sounddevice_data/portaudio-binaries/libportaudio64bit.dll",), v["PortAudio"]),
        Part("OpenBLAS (in numpy)", "BSD-3-Clause; its GCC runtime GPL-3.0-or-later WITH GCC-exception-3.1", ("numpy/licenses/LICENSE.txt",),
             "https://github.com/OpenMathLib/OpenBLAS", (SITE + "numpy.libs/libscipy_openblas64_-*.dll",), "with numpy"),
        Part("Gear pictures and scenes", "free to use, a credit is asked for", ("pictures/GEAR-PICTURES.md",),
             "https://github.com/Suddl3/hx-edit-unbound/releases/tag/gear-art-2026-11-22",
             ("resources/app/src/helix_model_icons/*.png", "resources/app/src/nam_capture_icons/*.png", "resources/app/src/focus_backgrounds/*.png",
              "resources/app/src/focus_backgrounds/*.jpg", "resources/app/art/*.png")),
        Part("Metronome hits (in hx-unbound-floor), of the Versilian Community Sample Library", "CC0-1.0", ("metronome-sounds/LICENSE.md",),
             "https://github.com/sgossner/VCSL",
             tuple(f"{SOUNDS}{hit}_*.wav" for hit in ("agogo", "claves", "cowbell", "stick", "woodblock"))),
        Part("Metronome's spoken numbers (in hx-unbound-floor), Microsoft Azure Speech", "Microsoft's Product Terms, see the text",
             ("metronome-sounds/LICENSE.md",), "Microsoft Azure Speech, voice Ada", (SOUNDS + "count_*.wav",)),
        Part("Letters drawn from Roboto Bold (look_font.bin, title_art.bin, in hx-unbound-floor)", "OFL-1.1", ("roboto/roboto-OFL.txt",),
             "https://github.com/googlefonts/roboto-3-classic", (M4 + "look_font.bin", M4 + "title_art.bin")),
        Part("Start picture (unbound_boot.png, in hx-unbound-floor), lettered in Microsoft's Bahnschrift", "see its LICENSE",
             ("hx-unbound-floor/LICENSE",), "make_unbound_boot.py beside it",
             ("resources/hx-unbound-floor/helix-floor/floor/splash/unbound_boot.png",)),
    ]


def package_part(name: str, version: str, licence: str, source: str, files: Iterable[str], texts: Iterable[str]) -> Part:
    """An installed Python package. files: from site-packages; a DLL among them is of someone else and needs a part of its own."""
    texts = tuple(sorted(texts))
    if not texts:
        raise SystemExit(f"{name} {version} brings no licence text: put it in pack/texts and name it in pack/notices.py")
    return Part(name, licence, texts, source, (), version, frozenset(SITE + f for f in files if not f.lower().endswith((".dll", ".exe"))))


def tool_part(name: str, commit: str, address: str) -> Part:
    return Part(name, "GPL-3.0-or-later", (f"{name}/LICENSE", f"{name}/NOTICE"), f"{address}/tree/{commit}", (f"resources/{name}/**",), commit)


def _covers(pattern: str, file: str) -> bool:
    if pattern.endswith("/**"):
        return file.startswith(pattern[:-2]) and not file.startswith(SITE) and Path(file).suffix.lower() not in NAMED
    return fnmatchcase(file, pattern)


def part_of(file: str, parts: Iterable[Part]) -> Part | None:
    return next((p for p in parts if file in p.exact or any(_covers(pattern, file) for pattern in p.files)), None)


def check(files: Iterable[str], parts: list[Part]) -> list[Part]:
    """The parts that are packed. files: all of the package, from its folder. Stops at one that belongs to no part."""
    unnamed, found = [], set()
    for file in files:
        if file.startswith("licenses/") or any(fnmatchcase(file, ours) for ours in OURS):
            continue
        if part := part_of(file, parts):
            found.add(part)
        else:
            unnamed.append(file)
    if unnamed:
        raise SystemExit("packed, but in no entry of the notices (pack/notices.py: whose is it, under which licence?):\n  "
                         + "\n  ".join(sorted(unnamed)[:20]) + (f"\n  and {len(unnamed) - 20} more" if len(unnamed) > 20 else ""))
    return [part for part in parts if part in found]


def check_versions(packed: dict[str, str], looked_up: dict[str, str] = LOOKED_UP) -> None:
    other = [f"{name}: packed {packed.get(name)}, looked up for {known}" for name, known in looked_up.items() if packed.get(name) != known]
    if other:
        raise SystemExit("pack/notices.py was written for other versions. Look up their texts and sources again (TAKEN, LOOKED_UP):\n  "
                         + "\n  ".join(other))


def check_texts(licences: Path, parts: Iterable[Part]) -> None:
    missing = [f"{part.name}: {text}" for part in parts for text in part.texts
               if not text.startswith("https://") and not (licences / text).is_file()]
    if missing:
        raise SystemExit("the notices name texts that are not in licenses/:\n  " + "\n  ".join(missing))


def packed_note(name: str, commit: str, address: str) -> str:
    """The word that goes into a tool's folder and into the list."""
    return (f"{name}: commit {commit} of {address}, its files unchanged but for line endings, with compiled .pyc files added. Not packed: every folder named "
            + ", ".join(sorted(contents.NOT_IN_TOOLS)) + f". The full source: {address}/tree/{commit}")


def fetched_note(name: str, commit: str, address: str) -> str:
    """Of one that is not packed."""
    return (f"{name}, GPL-3.0-or-later: commit {commit} of {address}, with its LICENSE and NOTICE. Left out: every folder named "
            + ", ".join(sorted(contents.NOT_IN_TOOLS)) + f". The full source: {address}/tree/{commit}")


def texts_taken(parts: Iterable[Part]) -> list[str]:
    """Those of TAKEN that these parts name."""
    named = {text.rpartition("/")[2] for part in parts for text in part.texts}
    return [name for name in TAKEN if name in named]


def third_party(parts: Iterable[Part], notes: Iterable[str]) -> str:
    parts = list(parts)
    tools = (["## The two tool folders", ""] if any(p.name in contents.TOOLS for p in parts) else
             ["## Not in this folder", "", "The program downloads these from GitHub when they are first needed and you agree, into its data folder. "
              "File > Preferences removes them.", ""])
    row = lambda *cells: "| " + " | ".join(cells) + " |"
    linked = lambda text: text if text.startswith("https://") else f"[{text}]({text})"
    lines = ["# Third-party software, pictures and sounds in this folder", "",
             row("What", "Version", "Licence", "Text", "Source"), "|---|---|---|---|---|",
             *(row(p.name, p.version or "-", p.licence, ", ".join(map(linked, p.texts)), p.source) for p in parts), "",
             "The LGPL libraries are separate DLLs: they can be replaced with other builds.", "",
             *tools, *(f"- {note}" for note in notes), "",
             "## Pictures", "", "Gear pictures from [HX Unbound](https://github.com/Suddl3/hx-edit-unbound). They and the scenes (but two, drawn by code) are AI-generated.",
             "Model, maker and brand names on them belong to their owners. Not affiliated with or endorsed by Line 6 or any other maker.", "",
             "## Where the texts were taken from", "", "Those not listed here came with the part itself.", "",
             *(f"- {name}: {address}" for name, address in TAKEN.items() if name in texts_taken(parts)), ""]
    return "\n".join(lines)
