"""The link bridge's proxy WinUSB.dll in a test launch's HX Edit copy (docs/LINK_SHARING.md, "Next: step 2"). Test only.

    HX_EDIT_COPY_DIR=<the test copy folder>            required: the launch uses that fixed folder (start-hx-edit-nam.pyw)
    HX_EDIT_WINUSB_PROXY=<path to WinUSB.dll>          the proxy, as built by the link-bridge CI run
    HX_EDIT_WINUSB_PROXY_SHA256=<its SHA-256>          the hash that run printed; the file must match it
    LOCALAPPDATA=<a test folder>                       not the user's own: the editor keeps its settings, library,
                                                       Floor records and trace.log there (research/costfix-appdata)

With these set, the launcher copies the proxy next to "HX Edit NAM.exe" in that launch's copy, checks the copy's hash
again and writes a line to trace.log. HX Edit's libusb then loads it in place of Windows' WinUSB. The proxy's own
settings (HXU_PROXY_LOG, HXU_PROXY_LOG_FRAMES, HXU_BRIDGE_OFF, HXU_LINK_PIPE) reach HX Edit through the launcher's
environment: frida's spawn passes it on.

Without HX_EDIT_WINUSB_PROXY nothing changes, and a launch whose copy holds a WinUSB.dll anyway is stopped. The setting
is refused, before the launcher does anything else, unless HX_EDIT_COPY_DIR is set, LOCALAPPDATA points away from the
user's own folder (so the test changes nothing of theirs, and with no record of a send there the start-up look change
cannot run), the hash is given and matches, and the file is a 32-bit DLL. An everyday launch (start.ps1, the desktop
shortcut) sets none of these.

The everyday way in (docs/LINK_SHARING.md, "Sharing the link"): settings.json "linkBridge": true, off unless set. Then
a launch puts link-bridge/WinUSB.dll (in this editor's folder) into its own HX Edit copy, but only that exact file:
its SHA-256 must be PINNED, the build this editor was tested with. Without the setting nothing changes, as above. With
it but without the right file, the launch goes on as usual, with no proxy, and says why in trace.log."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct

SETTING = 'HX_EDIT_WINUSB_PROXY'
HASH_SETTING = 'HX_EDIT_WINUSB_PROXY_SHA256'
COPY_SETTING = 'HX_EDIT_COPY_DIR'
NAME = 'WinUSB.dll'
PROXY_SETTINGS = ('HXU_PROXY_LOG', 'HXU_PROXY_LOG_FRAMES', 'HXU_BRIDGE_OFF', 'HXU_LINK_PIPE', 'HXU_REAL_WINUSB')

# settings.json's switch (off unless true), where the file is kept, and the one build it may be: the link-bridge CI
# artifact of #43 commit c36792a (run 47882313998, MSVC 19.52.37029), the DLL that passed step 2 live on 2026-12-07.
# Users get that exact file from the release link-bridge-2026-12-07 (setup.ps1 $LinkBridgeTag, step 5c, which reads
# this hash and keeps the download only when it matches). A new proxy build means a new hash here and a new release
# tag in setup.ps1, in the same change that is tested with it: a CI rebuild on a newer MSVC gives other bytes.
USER_SETTING = 'linkBridge'
BUNDLED = Path(__file__).resolve().parent.parent / 'link-bridge' / NAME
PINNED = '59a385dbc4f2f3b4378a1bc0bdf1ab1265ded81f8343382a23c02fca341785df'
PIPE = r'\\.\pipe\hx-unbound-floor-link'


class ProxyRefused(RuntimeError):
    pass


def own_local_appdata():
    """The user's own Local AppData folder (the shell's known folder, whatever LOCALAPPDATA says), or None."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('a', wintypes.DWORD), ('b', wintypes.WORD), ('c', wintypes.WORD), ('d', ctypes.c_ubyte * 8)]

    local = GUID(0xF1B32785, 0x6FBA, 0x4FCF, (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91))
    out = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(local), 0, None, ctypes.byref(out)) != 0:
        return None
    try:
        return out.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


def same_folder(a, b):
    return os.path.normcase(os.path.abspath(a)).rstrip('\\/') == os.path.normcase(os.path.abspath(b)).rstrip('\\/')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_x86_dll(data):
    """A PE image for i386 (HX Edit is 32-bit) with the DLL flag set."""
    if len(data) < 0x40 or data[:2] != b'MZ':
        return False
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b'PE\0\0':
        return False
    machine, characteristics = struct.unpack_from('<H', data, pe + 4)[0], struct.unpack_from('<H', data, pe + 22)[0]
    return machine == 0x014C and bool(characteristics & 0x2000)


def requested(environ=None, own=None):
    """The proxy this launch puts in its copy, as (path, sha256), or None. Raises ProxyRefused when the setting is
    there but any condition fails; call it before the launcher talks to the Floor or prepares the copy. own: the
    user's own Local AppData (default: the shell's)."""
    environ = os.environ if environ is None else environ
    given = environ.get(SETTING, '').strip()
    if not given:
        return None
    if not environ.get(COPY_SETTING, '').strip():
        raise ProxyRefused('%s is for test launches only: it needs %s (the test copy folder) as well. Nothing was '
                           'started.' % (SETTING, COPY_SETTING))
    data_folder = environ.get('LOCALAPPDATA', '').strip()
    own = own_local_appdata() if own is None else own
    if not data_folder or not own or same_folder(data_folder, own):
        raise ProxyRefused('%s is for test launches only: set LOCALAPPDATA to a test folder (for example '
                           r'E:\Dev\HelixNam\research\costfix-appdata), so the test leaves your own settings, library '
                           'and Floor records alone. Nothing was started.' % SETTING)
    expected = environ.get(HASH_SETTING, '').strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise ProxyRefused('%s needs %s: the SHA-256 the link-bridge CI run printed for this WinUSB.dll. Nothing was '
                           'started.' % (SETTING, HASH_SETTING))
    path = Path(given)
    if not path.is_file():
        raise ProxyRefused('%s: no file at %s. Nothing was started.' % (SETTING, path))
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise ProxyRefused('%s: %s has SHA-256 %s, not the expected %s. Nothing was started.'
                           % (SETTING, path, digest, expected))
    if not is_x86_dll(data):
        raise ProxyRefused('%s: %s is not a 32-bit DLL. Nothing was started.' % (SETTING, path))
    return path.resolve(), digest


def wanted(settings):
    """settings.json's "linkBridge" is on (exactly true: anything else is off)."""
    return isinstance(settings, dict) and settings.get(USER_SETTING) is True


def from_setting(settings, bundled=None, pinned=PINNED):
    """The everyday switch: (proxy, why). proxy is (path, sha256) for place(), or None; why says in words why not
    (None when the setting is off, which needs no word). Never raises: without the right file the launch goes on
    as it always did."""
    if not wanted(settings):
        return None, None
    path = Path(bundled or BUNDLED)
    if not path.is_file():
        return None, 'the link bridge file is not in this editor (%s)' % path
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != pinned:
        return None, '%s is not the build this editor was tested with (SHA-256 %s, not %s)' % (path, digest, pinned)
    if not is_x86_dll(data):
        return None, '%s is not a 32-bit DLL' % path
    return (path.resolve(), digest), None


def pipe_up(name=PIPE):
    """The proxy's pipe is there: HX Edit runs with the proxy and has the Floor's link (looked up in the pipe
    folder, without connecting, so a client already there is not disturbed)."""
    if os.name != 'nt':
        return False
    prefix = '\\\\.\\pipe\\'
    if not name.lower().startswith(prefix):
        return False
    try:
        return name[len(prefix):].lower() in (entry.lower() for entry in os.listdir(prefix))
    except OSError:
        return False


def place(copy_folder, proxy):
    """Copy the proxy next to HX Edit NAM.exe in this launch's copy; returns the placed file. proxy: requested()'s
    (path, sha256). The placed file is hashed again, so a file that changed in between is not left there."""
    path, digest = proxy
    target = Path(copy_folder) / NAME
    shutil.copyfile(path, target)
    if sha256(target) != digest:
        target.unlink()
        raise ProxyRefused('%s: the copy in %s does not match %s; removed it.' % (SETTING, copy_folder, digest))
    return target


def check_clean(copy_folder):
    """Without either setting, a WinUSB.dll in the copy (any case) stops the launch: only a launch that asked for the
    proxy may have one."""
    found = [p for p in Path(copy_folder).iterdir() if p.name.lower() == NAME.lower()]
    if found:
        raise ProxyRefused('%s found in HX Edit\'s copy (%s) though neither %s nor settings.json "%s" asked for it. '
                           'Close HX Edit, remove the copy folder and start again.'
                           % (found[0].name, copy_folder, SETTING, USER_SETTING))


# The proxy's log. The pinned build opens HXU_PROXY_LOG, else %TEMP%\hx-unbound-winusb-proxy.log, once as it loads,
# appends to it (shared for reading and writing, not for deleting) and never trims it. It has no switch to quiet it:
# HXU_PROXY_LOG is only a path, and an unusable one turns off every line, the useful ones too. While HX Edit runs with
# the bridge it logs "WinUsb_AbortPipe on the IN pipe ..." every 100 ms (about 3 MB an hour; soak of 2026-12-14). So
# the launcher tidies that file when no proxy has it open: before HX Edit starts and after it closes. A run of the same
# line becomes its first line plus one line that counts the rest; then only the last LOG_KEEP bytes are kept. Every
# other line (loaded, bridge started/stopped, pipe, client, refused frames, errors) stays. A path set by hand in
# HXU_PROXY_LOG (a test or a diagnosis) is left as it is.
LOG_NAME = 'hx-unbound-winusb-proxy.log'
LOG_KEEP = 512 * 1024
_LOG_LINE = re.compile(rb'^(\d\d:\d\d:\d\d\.\d{3}) \[\d+\] (.*)$')


def log_path(environ=None):
    """The proxy log the launcher tidies: the proxy's default, in the folder GetTempPathW gives as the proxy sees it;
    None when HXU_PROXY_LOG names another file."""
    environ = os.environ if environ is None else environ
    if environ.get('HXU_PROXY_LOG', '').strip():
        return None
    folder = None
    if os.name == 'nt':
        import ctypes
        buffer = ctypes.create_unicode_buffer(300)
        n = ctypes.windll.kernel32.GetTempPathW(len(buffer), buffer)
        folder = buffer.value if 0 < n < len(buffer) else None
    if not folder:
        import tempfile
        folder = tempfile.gettempdir()
    return Path(folder) / LOG_NAME


def compacted(data, keep=LOG_KEEP):
    """The log's bytes, tidied: each run of lines with the same text (after the time and thread) keeps its first line,
    and one line at the time of its last says how many more there were; then at most `keep` bytes, from a line start."""
    lines = data.splitlines()
    out, i = [], 0
    while i < len(lines):
        match = _LOG_LINE.match(lines[i])
        j = i + 1
        if match:
            while j < len(lines):
                other = _LOG_LINE.match(lines[j])
                if not other or other.group(2) != match.group(2):
                    break
                j += 1
        out.append(lines[i])
        if j - i == 2:
            out.append(lines[i + 1])
        elif j - i > 2:
            last = _LOG_LINE.match(lines[j - 1]).group(1)
            out.append(b'%s [launcher] the line above %d more times, until here' % (last, j - i - 1))
        i = j
    text = b''.join(line + b'\r\n' for line in out)
    if len(text) > keep:
        start = text.find(b'\n', len(text) - keep) + 1
        text = b'(older lines removed by HX Edit Unbound\'s launcher)\r\n' + text[start:]
    return text


def tidy_log(path=None, environ=None, keep=LOG_KEEP):
    """Tidy the proxy log (compacted) when no proxy has it open; its trace.log line when it changed, else None.
    path: the log (default log_path(), None for a path set by hand)."""
    path = log_path(environ) if path is None else Path(path)
    if path is None or not path.is_file():
        return None
    held = path.with_name(path.name + '.tidying')
    try:
        os.replace(path, held)          # (refused while a proxy has it open: it doesn't share deleting)
    except OSError:
        return {'type': 'startup', 'event': 'winusb-proxy-log', 'log': str(path), 'tidied': False,
                'why': 'in use or not movable'}
    try:
        data = held.read_bytes()
        text = compacted(data, keep)
        with open(path, 'xb') as log:  # (a proxy can't have made a new one: no HX Edit runs now)
            log.write(text)
        held.unlink()
    except OSError as error:
        if held.exists() and not path.exists():
            os.replace(held, path)
        return {'type': 'startup', 'event': 'winusb-proxy-log', 'log': str(path), 'tidied': False, 'why': str(error)}
    if len(text) == len(data):
        return None
    return {'type': 'startup', 'event': 'winusb-proxy-log', 'log': str(path), 'tidied': True, 'bytes': len(data),
            'kept': len(text)}


def describe(placed, digest, environ=None, by='test'):
    """The trace.log line for a launch with the proxy. by: "test" (HX_EDIT_WINUSB_PROXY) or "setting" (linkBridge)."""
    environ = os.environ if environ is None else environ
    return {'type': 'startup', 'event': 'winusb-proxy', 'file': str(placed), 'sha256': digest, 'by': by,
            'settings': {k: environ[k] for k in PROXY_SETTINGS if k in environ}}
