"""Who signed a program file, as Windows sees it (WinVerifyTrust). The file is not run."""
from __future__ import annotations

import ctypes
import msvcrt
import os
from ctypes import wintypes
from pathlib import Path
from typing import BinaryIO

YAMAHA = "Yamaha Guitar Group, Inc."                    # Line 6's owner, whose name their programs are signed with
DAMAGED = 0x80096010                                    # TRUST_E_BAD_DIGEST: signed, and changed since
_READ, _SHARE_READ, _EXISTING = 0x80000000, 1, 3
_NO_WINDOW, _NO_REVOCATION, _FILE, _OPEN, _CLOSE = 2, 0, 1, 1, 2
_NO_REVOCATION_CHECK = 0x10                             # (it would wait for the network. A missing root certificate Windows may still fetch)
_ORGANISATION, _ATTRIBUTE = b"2.5.4.10", 3


class NotSigned(ValueError):
    """Nobody Windows trusts signed this file. damaged: somebody did, and it was changed since."""

    def __init__(self, text: str, damaged: bool):
        super().__init__(text)
        self.damaged = damaged


class _Guid(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class _File(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("path", wintypes.LPCWSTR), ("handle", wintypes.HANDLE), ("subject", ctypes.c_void_p)]


class _Asked(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("policy", ctypes.c_void_p), ("sip", ctypes.c_void_p), ("ui", wintypes.DWORD),
                ("revocation", wintypes.DWORD), ("union", wintypes.DWORD), ("file", ctypes.POINTER(_File)), ("action", wintypes.DWORD),
                ("state", wintypes.HANDLE), ("url", wintypes.LPCWSTR), ("flags", wintypes.DWORD), ("context", wintypes.DWORD),
                ("settings", ctypes.c_void_p)]


class _Certificate(ctypes.Structure):                   # (CRYPT_PROVIDER_CERT, its start)
    _fields_ = [("size", wintypes.DWORD), ("context", ctypes.c_void_p)]


_EMBEDDED = _Guid(0xAAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))


def held(path: Path) -> BinaryIO:
    """The file opened to read. Until it is closed nobody can write into it: what was checked is what is read."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), _READ, _SHARE_READ, None, _EXISTING, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


def signer_of(file: BinaryIO, path: Path) -> str:
    """The organisation that signed this file (held). NotSigned where the signature is missing, broken or not trusted."""
    trust = ctypes.WinDLL("wintrust")
    trust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(_Guid), ctypes.POINTER(_Asked)]
    trust.WinVerifyTrust.restype = ctypes.c_long
    about = _File(ctypes.sizeof(_File), str(path), msvcrt.get_osfhandle(file.fileno()), None)
    asked = _Asked(size=ctypes.sizeof(_Asked), ui=_NO_WINDOW, revocation=_NO_REVOCATION, union=_FILE, file=ctypes.pointer(about), action=_OPEN,
                   flags=_NO_REVOCATION_CHECK)
    nobody = wintypes.HWND(-1)
    code = trust.WinVerifyTrust(nobody, ctypes.byref(_EMBEDDED), ctypes.byref(asked)) & 0xFFFFFFFF
    try:
        if code:
            raise NotSigned(f"WinVerifyTrust says {code:#010x}", code == DAMAGED)
        return _organisation(trust, asked.state)
    finally:
        asked.action = _CLOSE
        trust.WinVerifyTrust(nobody, ctypes.byref(_EMBEDDED), ctypes.byref(asked))


def _organisation(trust: ctypes.WinDLL, state: int) -> str:
    for name, arguments in (("WTHelperProvDataFromStateData", [wintypes.HANDLE]),
                            ("WTHelperGetProvSignerFromChain", [ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
                            ("WTHelperGetProvCertFromChain", [ctypes.c_void_p, wintypes.DWORD])):
        getattr(trust, name).argtypes, getattr(trust, name).restype = arguments, ctypes.c_void_p
    signer = trust.WTHelperGetProvSignerFromChain(trust.WTHelperProvDataFromStateData(state), 0, False, 0)
    found = signer and trust.WTHelperGetProvCertFromChain(signer, 0)
    if not found:
        raise NotSigned("the signature names nobody", False)
    crypt = ctypes.WinDLL("crypt32")
    crypt.CertGetNameStringW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_char_p, wintypes.LPWSTR, wintypes.DWORD]
    name = ctypes.create_unicode_buffer(256)
    crypt.CertGetNameStringW(ctypes.cast(found, ctypes.POINTER(_Certificate)).contents.context, _ATTRIBUTE, 0, _ORGANISATION, name, len(name))
    return name.value
