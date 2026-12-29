"""Start the local HX Edit Unbound build and service the IR import converter."""

import argparse
import ctypes
from datetime import datetime
import json
import os
import re
from pathlib import Path
import tempfile
from threading import Event, Lock, Thread, Timer, enumerate as running_threads
import time


ROOT = Path(__file__).resolve().parent
# helix-lt-nam's converter: inside a built package (beside src), else beside the repository folder
INSTALLED = None    # app_install.installed: this launch is an installed editor's (None: a clone), set by main
UPDATES = None      # its app_update.Updates, once HX Edit is up
FLOOR_VERSION = None   # whether that firmware is what this editor was made for (floor_version.Check), for the Workbench
FLOOR_SEEN = None   # the Floor's firmware profile for this launch (floor_firmware.detect), set by the launcher
FLOOR_SETTINGS = None   # the Floor settings page's view for this launch (floor_settings.page_view), in memory only;
                        # None: no page (not a Floor launch, not a Helix Floor)
FLOOR_SETTINGS_READ = None   # that reading itself (floor_settings.Reading), for changing a setting (floor_settings_change)
FLOOR_SETTINGS_KEEP = None   # the kept copy and its question after a firmware install (floor_settings_keep.Keep), when changing is on
FLOOR_STORE_SESSION = None   # this launch's capture-store session (floor_capture_store.SessionReport), when one ran
SIM_STORE = None    # DEVELOPER ONLY: the simulated store of a test copy that asks for it (dev_sim_store; never packaged)
SHOWN = None        # what this launch's copy shows of the gear: gear_follow.follow's answer (name_gear), or None
# (look sync's line, gear_follow: the panes show it for a moment; Art packs keeps it while it is true)
NEXT_START = 'HX Edit will match your Floor at its next start.'
CONVERTER = next((base / 'helix-lt-nam' / 'tools' / 'nam2ir.py' for base in (ROOT.parent, ROOT.parent.parent)
                  if (base / 'helix-lt-nam' / 'tools' / 'nam2ir.py').is_file()),
                 ROOT.parent.parent / 'helix-lt-nam' / 'tools' / 'nam2ir.py')
TITLE = 'HX Edit Unbound'
TRACE = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'trace.log'


def editor_window():
    """The visible HX Edit main window ("HX Edit - <device>", or "HX Edit Unbound - <device>"), or None.

    Notices from this background process opened behind HX Edit when they had no owner; owned by
    the editor's window they always open in front of it.
    """
    if os.name != 'nt':
        return None
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    buffer = ctypes.create_unicode_buffer(256)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):     # GW_OWNER: top level
            user32.GetWindowTextW(hwnd, buffer, 256)
            if buffer.value.startswith(('HX Edit - ', 'HX Edit Unbound - ')):   # Unbound: NamLibrary.cs UnboundLook
                found.append(hwnd)
                return False
        return True
    try:
        user32.EnumWindows(visit, 0)
    except OSError:
        return None
    return found[0] if found else None


LAUNCH_LOCK = r'Local\HXEditUnboundLauncher'
_launch_lock = None      # this launcher's named mutex, held until the process ends (Windows frees it then)


def claim_launch(name=LAUNCH_LOCK):
    """False when another HX Edit Unbound launcher is already running in this Windows session. Two quick starts of the
    shortcut both got past the "is HX Edit open?" check before either window existed, and the two launches then shared
    one HX Edit and stalled its Floor slot check (2026-11-27). A named mutex is taken first thing instead; True when it
    cannot be told (not Windows, or the mutex could not be made), so a launch is never refused by mistake."""
    global _launch_lock
    if os.name != 'nt':
        return True
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return True
    if ctypes.get_last_error() == 183:          # ERROR_ALREADY_EXISTS: another launcher holds it
        kernel32.CloseHandle(wintypes.HANDLE(handle))
        return False
    _launch_lock = handle
    return True


def show_running_editor():
    """Bring the editor of the launch already running forward. With no editor window the running launch is still starting or
    (more often) finishing with the Floor after HX Edit closed (its capture queue, up to the close bound): say so, so the
    second start is not silent."""
    window = editor_window()
    if window:
        user32 = ctypes.windll.user32
        user32.ShowWindow(window, 9)            # SW_RESTORE
        user32.SetForegroundWindow(window)
    else:
        message('HX Edit Unbound is finishing with the Floor, try again in a moment.', 0x40)     # MB_ICONINFORMATION


def message(text, flags):
    # MB_SETFOREGROUND (0x10000): bring the notice forward when this process may.
    return ctypes.windll.user32.MessageBoxW(editor_window(), str(text), TITLE, flags | 0x10000)


def level_di(exe):
    """Where a build says NAM's input file is (res/nam-level.flag), one more place Level looks for it."""
    flag = exe.parent / 'res' / 'nam-level.flag'
    try:
        path = Path(flag.read_text(encoding='utf-8').strip())
    except OSError:
        return None
    return path if path.suffix.lower() == '.wav' and path.is_file() else None


def trace(payload):
    """Append editor diagnostics to TRACE; they hold no capture or preset names."""
    line = json.dumps({'time': datetime.now().isoformat(timespec='seconds'), **payload})
    print(line)
    try:
        TRACE.parent.mkdir(parents=True, exist_ok=True)
        with TRACE.open('a', encoding='utf-8') as log:
            log.write(line + '\n')
    except OSError:
        pass


def floor_firmware_store_with_lite_kinds(floor):
    """Whether the Floor's own 0x4f answer lists a Lite (2) or Pedal (3) store kind (floor_firmware.lite_store / pedal_store)."""
    import floor_firmware
    return floor_firmware.lite_store(floor) or floor_firmware.pedal_store(floor)


def dev_sim_store():
    """DEVELOPER ONLY: the simulated store, when this copy asks for it in both ways dev_sim_store.asked says; None
    otherwise, and always in a packaged build (dev_sim_store.py is not in it)."""
    try:
        import dev_sim_store
    except ImportError:
        return None
    return dev_sim_store.open_if_asked(ROOT, os.environ, trace)


def run_launch_store_session(floor, library=None, run=None, closing=False):
    """The Floor's capture store, at the start and again at the close, only when something is queued for it
    (floor_reference's text): the queue runs with a hard watchdog, then one LIST is kept in FLOOR_STORE_SESSION. Called
    from apply_floor_look: at the start on the Floor-work thread, at the close (closing) on the close work thread (close_floor_jobs) once HX Edit has
    let the USB link go. Never raises, never fails the launch (whatever goes wrong is one line in trace.log); returns the
    session's report or None."""
    global FLOOR_STORE_SESSION
    try:
        from floor_reference import store_session_wanted
        if not store_session_wanted(floor_reference=True, firmware=floor):
            return None
        if library is None:
            from nam_library import Library
            library = Library()
        if run is None:
            from floor_capture_store import run_store_session as run
        if SIM_STORE is not None:                   # (developer only: the simulated store, never the Floor's link)
            from functools import partial
            run = partial(run, transport=SIM_STORE.transport())
        if closing:
            from floor_capture_store import CLOSE_WATCHDOG
            report = run(floor, library, firmware_tools=CONVERTER.parent, watchdog=CLOSE_WATCHDOG)
        elif os.environ.get('HX_UNBOUND_LIVE_SELF_CHECK') == '1':
            # (the live sender's self-check: this start's LIST is read even with nothing queued, to compare with the
            # one read through HX Edit; floor_store_live.SELF_CHECK)
            report = run(floor, library, firmware_tools=CONVERTER.parent, read_anyway=True, requeue=False)
        elif floor_firmware_store_with_lite_kinds(floor):
            # (a Floor whose 0x4f marker has kind 2 or 3: the catalog's store numbers are made fresh from the LIST at every
            # start, nothing queued or not, before any drag or Clear; a store for the Full only, with no marker, reads only what is queued. A
            # capture that LIST says needs re-sending is queued for the close, as on every other Floor: requeue as default)
            report = run(floor, library, firmware_tools=CONVERTER.parent, read_anyway=True)
        else:
            report = run(floor, library, firmware_tools=CONVERTER.parent)
        if report is None:
            return None
        FLOOR_STORE_SESSION = report
        counts = {}
        for _, _, status in report.results:
            counts[status] = counts.get(status, 0) + 1
        trace({'type': 'startup', 'event': 'floor-store-close' if closing else 'floor-store', 'results': counts, 'listed': None if report.listed is None
               else len(report.listed), 'watchdog': report.watchdog, 'seconds': round(report.seconds, 1),
               'requests': report.requests, 'arms': report.arms, 'lockUnconfirmed': report.lock_unconfirmed,
               'workerAlive': report.worker_alive})
        return report
    except BaseException as error:                  # (a worker's last word or a bad import: never a failed launch)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        try:
            trace({'type': 'startup', 'event': 'floor-store-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        except Exception:
            pass
        return None


def store_shown():
    """Whether the library pages show the capture store's parts (floor_firmware.store_shown: the Floor reported a store,
    or did not answer and the last one that did had one)."""
    import floor_firmware
    return floor_firmware.store_shown(FLOOR_SEEN)


def library_store(live=None):
    """What the Floor's capture store allows from this launch, for the library pages: (state, words), floor_firmware.store_status;
    with live (floor_store_live.LiveStore) a third value: whether Send / Remove go at once through HX Edit's link."""
    import floor_firmware
    state, words = floor_firmware.store_status(FLOOR_SEEN)
    if live is None:
        return (state, words)
    # (and, for the Floor view, the store with its last LIST: through HX Edit, else this start's session)
    listed, source = live.listing(FLOOR_STORE_SESSION)
    lite = floor_firmware.lite_store(FLOOR_SEEN)       # (its store holds NAM Lite captures too: one store list of every kind)
    import focus_view                                  # (and a Lite block's capture is a store number: the picker's check)
    focus_view.set_store_captures(lite, listed, pedal=floor_firmware.pedal_store(FLOOR_SEEN))
    shown = getattr(FLOOR_SEEN, 'store', None) if state == 'ready' or lite else None
    result = (state, words, bool(live.offered), (shown, listed, source, getattr(live, 'list_problem', None)))
    if lite:                                           # (a fifth value: what each Lite variant can do on this Floor,
        # and the blocks that play it, smallest first: floor_firmware.store_blocks, as Put on block chooses)
        result += ({variant: (*floor_firmware.lite_store_status(FLOOR_SEEN, variant),
                              list(floor_firmware.store_blocks(FLOOR_SEEN, variant)))
                    for variant in ('original', 'light16', 'light14', 'pedal')},)
    return result


def floor_settings_view(reading):
    """The Floor settings page's view for this launch (floor_settings.page_view: "floorFirmwareAsk": false says asking is
    off), with the reading's line in trace.log (no values). None, and the reason in trace.log, when it cannot be made."""
    try:
        import floor_firmware
        import floor_settings
        from nam_catalog import load_settings
        line = reading.trace_line() if reading is not None else None
        if line:
            trace(line)
        return floor_settings.page_view(reading, asked=floor_firmware.asking(load_settings()))
    except Exception as error:                  # (the page only: never the launch)
        trace({'type': 'floorSettings', 'event': 'view-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        return None


def snapshot_edits_follow(view):
    """The version rule's Snapshot Edits (focus_view.SNAPSHOT_EDITS, amp_version_rule) from a Floor settings page view:
    at the start and after each change on the page. Never stops anything."""
    try:
        import focus_view
        focus_view.set_snapshot_edits(view)
    except Exception as error:
        trace({'type': 'floorSettings', 'event': 'snapshot-edits-failed', 'error': f'{type(error).__name__}'})


def floor_names_switch():
    """Whether the Floor's firmware can switch its model names (floor_unbound.names_switch); None when not known."""
    try:
        import floor_unbound
        return floor_unbound.names_switch(FLOOR_SETTINGS_READ)
    except Exception:
        return None


def floor_names_now(values=None):
    """The model names the Floor's Model Names setting says it shows ("helix" or "real"), from this start's reading or the
    values a change left (floor_settings_change.Changes.values); None without the setting."""
    try:
        import floor_unbound
        reading = FLOOR_SETTINGS_READ
        return floor_unbound.model_names(getattr(reading, 'table', None),
                                         getattr(reading, 'values', None) if values is None else values)
    except Exception:
        return None


def note_floor_names(names, folder=None):
    """Those names into the kept reading, which HX Edit's names follow (floor_send.note_names). Whether it changed."""
    try:
        import floor_send
        changed = floor_send.note_names(names, folder)
        if changed:
            trace({'type': 'gear', 'event': 'floor-names', 'names': names})
        return changed
    except Exception as error:                  # (the names only: never the launch)
        trace({'type': 'gear', 'event': 'floor-names-failed', 'error': f'{type(error).__name__}'[:80]})
        return False


def floor_settings_changing():
    """Whether changing a Floor setting is offered this launch: on unless settings.json "floorSettingsChange" is false, and
    the page was read from this Floor. Never raises."""
    try:
        import floor_settings_change
        from nam_catalog import load_settings
        return (floor_settings_change.switch_on(load_settings()) and isinstance(FLOOR_SETTINGS, dict)
                and FLOOR_SETTINGS.get('state') == 'read' and FLOOR_SETTINGS_READ is not None)
    except Exception:
        return False


def floor_settings_kept():
    """The kept copy of the Floor's settings (floor_settings_keep.Keep, floor-settings.json beside settings.json), compared
    with this start's reading: only when changing is on and the page was read (floor_settings_changing); otherwise None and
    no file is read or written. Never raises."""
    try:
        if not floor_settings_changing():
            return None
        import floor_settings_keep
        keep = floor_settings_keep.Keep(FLOOR_SETTINGS_READ, trace=trace)
        keep.at_start()
        return keep
    except Exception as error:                  # (the page only: never the launch)
        trace({'type': 'floorSettingsKeep', 'event': 'unavailable', 'error': f'{type(error).__name__}'[:80]})
        return None


def startup_line(firmware, library, primed, problem=None):
    """The one "startup" line of trace.log, so a launch that went wrong can be told apart afterwards: the Floor firmware
    for this launch (floor_firmware.detect) and where it came from (floor, remembered, configured or assumed), the
    library folder and how many captures it lists, the library index's result (floor_inventory.prime_library: indexed,
    how many refused, the first reason, timed out) and the library's trouble, if any (workbench.library_problem's kind).
    No capture names."""
    import floor_firmware
    line = {'type': 'startup', 'firmware': None, 'firmwareSource': None, 'library': None, 'entries': None,
            'primed': None, 'libraryProblem': None}
    if firmware is not None:
        line['firmware'] = firmware.describe()
        line['firmwareSource'] = floor_firmware.origin(firmware)
    try:
        line['library'] = str(library.folder)
        line['entries'] = len(library.entries())
    except Exception as error:                  # (said, not raised: this line never stops a launch)
        line['libraryError'] = str(error)[:200]
    if isinstance(primed, dict):
        refused = [item for item in primed.get('unsupported') or () if isinstance(item, dict)]
        line['primed'] = {'indexed': primed.get('indexed'), 'unsupported': len(refused),
                          'firstReason': str(refused[0].get('reason'))[:200] if refused else None,
                          'timedOut': bool(primed.get('timedOut'))}
    if isinstance(problem, dict):
        line['libraryProblem'] = problem.get('kind')
    return line


def remembered_captures(memory):
    """How many of the Floor's slots floor-memory.json last saw holding a capture (its content known), or 0."""
    try:
        return sum(1 for _, _, content in memory.slots() if content)
    except Exception:
        return 0


def ask_firmware():
    """Ask which NAM firmware the unit runs (Enter: the last answer) and keep it in settings.json: it sets
    the NAM blocks of HX Edit's catalog and the import modes. Cancel keeps the last answer."""
    import nam_modes
    from nam_catalog import nam_layers, nam_pedal, save_setting
    current = 'pedal' if nam_pedal() else 'layers' if nam_layers() else 'plain'
    try:
        key = nam_modes.choose_firmware(current)
    except OSError as error:                      # no task dialog: keep the last answer
        print(f'Could not ask for the firmware: {error}')
        return current
    key = key or current
    save_setting('namPedal', key == 'pedal')
    save_setting('namLayers', key in ('pedal', 'layers'))
    return key


def choose_and_train(payload, workspace):
    """The files to convert for an import: as chosen, or with the captures replaced by trained copies
    (the mode chooser, on a firmware with the lighter NAM blocks and an import that asks). None: cancelled."""
    from nam_catalog import nam_layers, nam_pedal
    files = list(payload['files'])
    captures = [f for f in files if f.lower().endswith('.nam')]
    if not (payload.get('ask') and captures and nam_layers()):
        return files
    import nam_modes
    owner = int(payload.get('owner') or 0)
    key = nam_modes.choose_mode([Path(c).stem for c in captures], owner, nam_pedal())
    if key is None:
        return None
    if key == 'original':
        return files
    trained = nam_modes.train(captures, key, workspace, CONVERTER.with_name('nam_refine.py'), owner)
    if trained is None:
        return None
    swap = dict(zip(captures, trained))
    return [swap.get(f, f) for f in files]


def drag_favorite_path():
    """The file a model dragged from the block picker is written to (tone_view dragFavorite)."""
    import tempfile
    folder = Path(tempfile.gettempdir()) / 'HX Edit Unbound'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / 'picker-drag.fav'


def run_editor(exe, workspace, device, profiles, firmware='plain', *, floor_reference=False,
               tone_window='embedded', navigation=False, client_id='', library=None):
    from functools import partial
    import nam_modes
    from nam_catalog import ir_parameters, save_setting, sidebar_width
    from nam_convert import convert_batch, stage_tone_import, validate_import
    from nam_library import Library
    from tone_preview import TonePreview
    from tone_browser import ToneBrowser
    from floor_reference import FLOOR_REFERENCE_OPTIONS
    from floor_capture import validate_floor_capture_files
    import floor_firmware
    import nam_catalog

    # The Floor firmware this copy's catalog was built for (floor_firmware.py): the NAM Pedal block and pedal files.
    # What the Floor itself runs, when the launcher asked it (FLOOR_SEEN, floor_firmware.detect): a NAM Pedal version
    # is offered only when this copy's catalog has the block and the Floor has it too.
    built = floor_firmware.recorded(exe.parent / 'res')
    running = FLOOR_SEEN or built
    floor_pedal = floor_reference and built.pedal and running.pedal
    # (the same for the NAM Lite 16 block: a Light version is put on it only when both have it)
    floor_lite16 = floor_reference and built.lite16 and running.lite16
    floor_lite14 = floor_reference and built.lite14 and running.lite14
    if navigation and not floor_reference:
        raise ValueError('Navigation requires the Floor reference profile.')
    library = library if library is not None else Library()
    if (exe.parent / 'res' / 'icons_models' / 'NAMCAP_green_screamer.png').is_file():
        library.publish_pictures(exe.parent / 'res' / 'icons_models')   # uploads reach the NAM model lists
    primed = None               # the library index's result (prime_library), for the startup line and the Workbench
    if navigation:
        from floor_inventory import prime_library
        from navigation_host import NavigationHost
        from nam_sidebar import prepare_sidebar
        from uuid import uuid4
        # Fail before an editor/device session starts if its library presentation
        # cannot be built. Packaged builds include the matching compiled helper.
        prepare_sidebar()
        # Offline conversion precedes spawning HX Edit, never its native event callback.
        primed = prime_library(library, CONVERTER, Path(workspace) / 'library-index', timeout=120)
    # What this launch found, said rather than swallowed (v0.7.2): one "startup" line in trace.log; the Workbench says
    # when the library cannot be used (workbench.library_problem: not "No captures yet") and when the Floor did not say
    # which firmware it runs (workbench.firmware_notice). None of it ever stops a launch.
    firmware_note = None
    remembered = 0
    def library_trouble():
        try:
            from workbench import library_problem
            return library_problem(library, primed, remembered_captures(memory) if memory is not None else remembered)
        except Exception as error:
            trace({'type': 'startup', 'event': 'library-check-failed', 'error': str(error)[:200]})
            return None
    def migration_view():
        # (the Lite migration's part of the Workbench's library message; None on every other Floor)
        try:
            return lite_migration.view() if lite_migration is not None else None
        except Exception as error:
            trace({'type': 'liteMigration', 'event': 'view-failed', 'error': f'{type(error).__name__}'})
            return None
    def amps_view():
        # (one amp, one number: only on a Floor whose 0x4f says its store has the version region, floor_firmware.
        # version_store; None on every other Floor, whose library message stays exactly as it was)
        try:
            import floor_firmware
            import focus_view
            focus_view.set_version_captures(None)          # (the Version row's numbers: set below, on a version Floor only)
            if library is None or not floor_firmware.version_store(FLOOR_SEEN):
                return None
            import floor_amps
            summary = getattr(live_store, 'summary', None)
            if summary is None:
                summary = getattr(FLOOR_STORE_SESSION, 'summary', None)
            focus_view.set_version_captures(summary, version_floor=True)   # (the Version row's numbers; unread: refused)
            listed = (live_store.listing(FLOOR_STORE_SESSION)[0] if live_store is not None
                      else getattr(FLOOR_STORE_SESSION, 'listed', None))
            names = {**(getattr(FLOOR_STORE_SESSION, 'amp_names', None) or {}), **(getattr(live_store, 'amp_names', None) or {})}
            return floor_amps.amps_view(library, FLOOR_SEEN, summary, listed, names=names)
        except Exception as error:
            trace({'type': 'amps', 'event': 'view-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
            return None
    memory = None
    if floor_reference:
        try:
            from floor_memory import FloorMemory
            from workbench import firmware_notice
            remembered = remembered_captures(FloorMemory(library.folder))
            firmware_note = firmware_notice(FLOOR_SEEN, floor_firmware.asking(nam_catalog.load_settings()))
        except Exception as error:
            trace({'type': 'startup', 'event': 'firmware-check-failed', 'error': str(error)[:200]})
        try:
            trace(startup_line(FLOOR_SEEN, library, primed, library_trouble()))
        except Exception as error:
            print(f'Could not write the startup line: {error}')
        try:                                    # (one amp, one number: v0.10.0 copies give their amp its number)
            if floor_firmware.version_store(FLOOR_SEEN):
                import floor_amps
                trace({'type': 'amps', 'event': 'migrated', 'rows': floor_amps.migrate(library)})
        except Exception as error:
            trace({'type': 'amps', 'event': 'migrate-failed', 'error': f'{type(error).__name__}'})
    host = None
    preview = None
    live_store = None           # Send / Remove capture to Floor while HX Edit is open (floor_store_live.LiveStore)
    settings_change = None      # changing a Floor setting while HX Edit is open (floor_settings_change.Changes), when on
    metronome = None            # the loaded preset's own metronome values (floor_metronome.Metronome), on a Floor that keeps them
    change_settings = False     # (floor_settings_changing: its script goes into HX Edit's)
    unbound_files = None        # Back up and Restore of the build's Unbound settings (floor_unbound_files.Files)
    lite_migration = None       # NAM Lite captures still in IR slots, into the store on the player's Review / Move
    sidebar = None
    meter = None
    focus = None
    workbench = None
    frame = None
    on_store_live = []          # the library's page drawn again once the store's script is in HX Edit (its buttons wait for that)
    on_classic = []             # what HX Edit's own window (Classic) says for a few seconds, having no page for it
    meter_seen = [False]        # the DSP meter has had its place in HX Edit's window (those words show there)
    after_resume = []           # what runs once HX Edit is running (the Workbench, when it was left on)
    # Look sync (gear_follow, docs/LIVE_LOOK.md): what HX Edit shows of the gear now, gear_follow.follow's answer. The copy
    # holds SHOWN until its next start; the Workbench and Focus Mode follow a newer reading at once (follow_floor).
    gear_now = [SHOWN]

    def names_real():
        # (the Real gear names tick: the names HX Edit shows, the Floor's while its firmware says them)
        return gear_now[0]['names'] == 'real' if gear_now[0] else nam_catalog.real_names_on()

    def names_from_floor():
        return bool(gear_now[0] and (gear_now[0].get('follows') or {}).get('names'))

    def names_note():
        # (what the switch says while the names follow the Floor)
        import gear_follow
        return gear_follow.names_note(floor_names_switch())
    if navigation:
        # Classic's "Chain pictures" (Reveal B12): HX Edit's own model pictures unless "3D gear" was chosen, put in place
        # before HX Edit reads them (both sets are kept in the copy: nam_catalog.patch_model_art); the trial build's
        # launch comes here without main()
        try:
            nam_catalog.choose_model_art(exe.parent / 'res', nam_catalog.load_settings().get('chainModelArt') is True)
        except OSError as error:
            print(f'Chain pictures not changed: {error}')
    pid = device.spawn([str(exe)], cwd=str(exe.parent))
    live_stop = Event()                 # the live look's watcher (floor_live.LiveLook.watch) ends with the session
    try:
        session = device.attach(pid)
        detached = Event()
        ready = Event()
        errors = []
        session.on('detached', lambda *_: detached.set())
        imports = (ROOT / 'nam_import.js').read_text(encoding='utf-8')
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        tone = (ROOT / 'tone_view.js').read_text(encoding='utf-8')
        options = dict(FLOOR_REFERENCE_OPTIONS) if floor_reference else {}
        if floor_firmware.lite_store(FLOOR_SEEN):
            # (a Floor whose capture store holds its NAM Lite captures, its own 0x4f answer at this start: a Lite block's
            # Model is a store number there, never an IR slot. Absent on every other Floor: the scripts as before)
            options['liteStore'] = True
            # (and the blocks that play each version, smallest first: a capture dragged from HX Edit's own list goes on
            # the block Put on block would choose, floor_firmware.store_block)
            options['storeBlocks'] = {variant: list(floor_firmware.store_blocks(FLOOR_SEEN, variant))
                                      for variant in ('original', 'light16', 'light14', 'pedal')}
        elif floor_firmware.pedal_store(FLOOR_SEEN):
            # (a store that takes Pedal captures, kind 3, without the Lite kind: the NAM Pedal block's Model is a store
            # number; the Lite blocks keep User IR slots)
            options['pedalStore'] = True
        if floor_firmware.store_models(FLOOR_SEEN):
            # (a Floor with a capture store: the blocks whose Model is a store number there, so the record of opened
            # presets keeps the numbers they play and a Remove from Floor can say which use it. Absent without a store)
            options['storeModels'] = list(floor_firmware.store_models(FLOOR_SEEN))
        before, initialize, after = '', '', ''
        if navigation:
            options.update(navigation=True, nativeDiscovery=True, payloadMetadata=library.payload_metadata())
            # A preview left on a block by a closed editor, and the slots already read back.
            from floor_memory import FloorMemory
            memory = FloorMemory(library.folder)
            # (and the names this editor gave its own previews in User IR 128: a leftover of ours is replaced without
            # asking, anything else is asked about first; Batch 3)
            options.update(leftoverPreview=memory.preview(), rememberedSlots=memory.slots(), ownPreviews=list(memory.previews()),
                           presetUsage=memory.presets(), presetStores=memory.preset_stores(), pickerSides=memory.sides(),
                           favoriteSlots=memory.favorites(), favoriteLooks=memory.looks())
            # The NAM block category exists in this copy's catalog (nam_catalog.patch_nam_category).
            options.update(namCategory=(exe.parent / 'res' / 'icons_category' / 'FX_HX_Category_NAM_Amp.png').is_file())
            # A NAM block's DSP load as this copy's catalog declares it (for the room check before adding one).
            options.update(namLoad=floor_firmware.recorded(exe.parent / 'res').nam_load,
                           modelLoads=nam_catalog.model_loads(exe.parent / 'res'),
                           # Dragging a model from the block picker: its @type, and where its one-block favorite goes.
                           modelTypes=nam_catalog.model_types(exe.parent / 'res'),
                           dragFavorite=str(drag_favorite_path()))
            # HX Unbound menu: "Mark NAM slots in the IR list" (on unless turned off).
            options.update(irDots=nam_catalog.load_settings().get('irNamDots') is not False)
            # HX Unbound options, as a first launch has them: HX Edit's own icons in Classic's chain (Reveal B12: Classic
            # feels like stock; "3D gear" is the other choice), large, with block names, no glow. A choice made in the
            # menu is kept in settings.json and wins from then on.
            options.update(chainArt=nam_catalog.load_settings().get('chainModelArt') is True,
                           chainArtFiles=nam_catalog.chain_art_files(exe.parent / 'res'),
                           # HX Unbound menu: "Large pictures in the signal chain" (off unless turned on).
                           chainLarge=nam_catalog.load_settings().get('chainLarge') is not False,
                           # HX Unbound menu: "Block names under large pictures" (on unless turned off).
                           chainNames=nam_catalog.load_settings().get('chainNames') is not False,
                           # HX Unbound options: "Glow behind them" (off unless turned on).
                           chainGlow=nam_catalog.load_settings().get('chainGlow') is True)
            # HX Unbound menu: "Focus Mode" (focus_view.py). What its script reads for each model comes from this
            # copy's own model files; without them the editor starts as usual and the menu item says so.
            focus_options = {}
            try:
                from focus_view import FocusView
                focus = FocusView(exe.parent / 'res', settings=nam_catalog.load_settings(), trace=trace, shown=SHOWN)
                focus_options = focus.frida_options()
                # Research only (a copy prepared with this marker file): HX Edit's own chain changes go to the trace.
                focus_options['chainProbe'] = (exe.parent / 'res' / 'chain-probe.flag').is_file()
            except Exception as error:
                focus = None
                trace({'type': 'focusView', 'event': 'unavailable', 'error': str(error)})
            # The Workbench (workbench.py): a modern view of the regular editor in the same kind of pane, reading and
            # writing through Focus Mode's script and checks; without Focus Mode it is not offered.
            workbench_start = False
            if focus is not None:
                try:
                    from workbench import WorkbenchView, setting_on
                    import dsp_costs
                    # (the DSP costs it measured are dropped when the Floor answers with another firmware)
                    workbench = WorkbenchView(exe.parent / 'res', settings=nam_catalog.load_settings(), trace=trace, shown=SHOWN,
                                              firmware=dsp_costs.firmware_of(FLOOR_SEEN))
                    workbench_start = setting_on(nam_catalog.load_settings())
                except Exception as error:
                    workbench = None
                    trace({'type': 'workbench', 'event': 'unavailable', 'error': str(error)})
            # Read-only research probes: only in a copy prepared with this marker file.
            options.update(namProbe=(exe.parent / 'res' / 'nam-probe.flag').is_file())
            # (the library's words in HX Edit's own messages: the store's on a Floor with one, floor_firmware.store_shown)
            options.update(storeShown=store_shown())
            before = '\n'.join((ROOT / name).read_text(encoding='utf-8') for name in
                ('floor_store_live.js', 'library_slot_state.js', 'automatic_slot_discovery.js', 'native_export_observer.js',
                 'nav_banner.js', 'target_binding.js', 'nam_sidebar.js', 'dsp_meter.js', 'window_keep.js', 'menu_row.js', 'menu_dark.js',
                 'setlists.js', 'focus_view.js')) + '\n'
            # Changing a Floor setting (floor_settings_live.js): not with settings.json "floorSettingsChange": false, and only with a
            # page read from this Floor; otherwise its script is not loaded and nothing is hooked for it.
            change_settings = floor_settings_changing()
            if change_settings:
                before += (ROOT / 'floor_settings_live.js').read_text(encoding='utf-8') + '\n'
            config = dict(request=uuid4().hex, repeat=True, automatic=True, requireHostMonitor=True)
            # The Floor's capture store while HX Edit is open (floor_store_live.js): optional; a failed guard or a missing
            # object leaves Send / Remove capture to Floor queued for the close, as before. Its hook on HX Edit's request
            # function goes in only on a Floor that reported a store this editor writes; on any other the script is loaded
            # but nothing is hooked (its exports answer "unavailable").
            if getattr(FLOOR_SEEN, 'source', None) == 'floor' and getattr(FLOOR_SEEN, 'store', None) is not None:
                live_js = ("\nlet floorStoreLive = null; try { floorStoreLive = installFloorStoreLive({editors: () => namView.floorStoreEditors(),"
                           " busy: () => namView.floorStoreBusy(), pause: (on, seconds) => namView.setFloorStorePause(on, seconds),"
                           " gate: floorLinkGate});"
                           " send({type: 'floorStoreLive', event: 'ready'}); }"
                           " catch (error) { send({type: 'floorStoreLive', event: 'unavailable', error: String(error.message)}); }")
            else:
                live_js = "\nlet floorStoreLive = null; send({type: 'floorStoreLive', event: 'unavailable', error: 'no capture store on this Floor'});"
            # Validate original native bytes before namView attaches to shared
            # entry points. The callback runs only after toneView exists and the
            # suspended editor resumes; installing it does not open the browser.
            # (one sender through HX Edit's link at a time: the capture store's and the Floor settings', floorLinkGate)
            initialize = ("\nconst floorLinkGate = {owner: ''};"
                          '\nconst navigationBanner = installNavigationBanner({openBrowser: (window, options) => toneView.openBrowser(window, options)});\n'
                          # The DSP meter is optional: a failed byte guard leaves the editor as it was.
                          "try { installDspMeter(); } catch (error) { send({type: 'dspMeter', event: 'unavailable', error: String(error.message)}); }\n"
                          # A reconnect leaves the window as the user has it (maximized stays maximized).
                          # (with a pane layout saved, HX Edit's own screen stays covered until the pane's page is up, J4)
                          f"try {{ installWindowKeeper({json.dumps({'cover': bool(workbench_start)})}); }} catch (error) {{ send({{type: 'windowKeeper', event: 'unavailable', error: String(error.message)}}); }}\n"
                          # HX Edit's menu row may be taken off its window only while this stands in for it (window_frame.py).
                          "try { installMenuRow(); } catch (error) { send({type: 'menuRow', event: 'unavailable', error: String(error.message)}); }\n"
                          # HX Edit's menu row drawn dark while a pane covers its screen (window_frame.py says when).
                          "try { installMenuDark(); } catch (error) { send({type: 'menuDark', event: 'unavailable', error: String(error.message)}); }\n")
            if change_settings:
                # (its byte check, before the capture store's hook goes on the same request function and changes its bytes)
                initialize = '\nconst floorSettingsGuard = floorSettingsLiveGuard();' + initialize
            after = (f'\nconnectNativeExportLibrary({json.dumps(config)}, namView);'
                     '\nnamView.setLibraryOpener(window => toneView.openBrowser(window, {library:true, dockPanel:navigationBanner.dockPanel()}));'
                     '\ninstallNamSidebar(namView);'
                     # The Workbench's setlists (setlists.js): optional; a failed byte guard leaves them out.
                     "\nlet setlists = null; try { setlists = installSetlists(); } catch (error) { send({type: 'toneTrace', reason: 'setlists', stage: 'unavailable', error: String(error.message)}); }"
                     # Focus Mode is optional: a failed byte guard leaves the editor as it was.
                     f"\ntry {{ installFocusView({json.dumps(focus_options)}, {{targetBinding, namView, toneView, setlists}}); }}"
                     " catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'unavailable', error: String(error.message)}); }"
                     + live_js +
                     "\nif (typeof rpc !== 'undefined') rpc.exports = floorStoreLiveExports(() => floorStoreLive,"
                     # (a Remove from Floor of a store number: the presets that play it, and the edit buffer's blocks on
                     # it now, unsaved, as the Workbench reads them)
                     " (number, variant) => namView.storeUsers(number, variant, (dsp, place, key) => targetBinding.peekValue("
                     "namView.editBuffer(), dsp, place, key)));")
            if change_settings:
                # (its hook on HX Edit's request function, and its two exports beside the store's)
                after += ("\nlet floorSettingsLive = null; try { floorSettingsLive = installFloorSettingsLive({editors: () => namView.floorStoreEditors(),"
                          " gate: floorLinkGate, guard: floorSettingsGuard}); send({type: 'floorSettingsLive', event: 'ready'}); }"
                          " catch (error) { send({type: 'floorSettingsLive', event: 'unavailable', error: String(error.message)}); }"
                          "\nif (typeof rpc !== 'undefined') Object.assign(rpc.exports, floorSettingsLiveExports(() => floorSettingsLive));")
        from dsp_costs import NAM_ENGINES
        binding_options = {'supportedEngines': list(NAM_ENGINES)}
        import focus_view
        if focus_view.FULL_MODEL in focus_view.model_loads(exe.parent / 'res'):
            # (an HX Edit with the NAM A2 Full: its rules for the routes that change a block in HX Edit itself, the NAM
            # sidebar's, the library's and TONE3000's: target_binding fullRefusal, as focus_view's guard for the pages)
            binding_options['fullBlock'] = True
        if options.get('liteStore'):          # (a Lite-store Floor: a NAM block's Model may be store number 128 too)
            binding_options['liteStore'] = True
        elif options.get('pedalStore'):       # (a Pedal-only store: the NAM Pedal block's Model may be 128 too, no other's)
            binding_options['pedalStore'] = True
        script = session.create_script(
            f"{before}{view}\n{imports}\n{tone}\n{initialize}const namView = installNamView({json.dumps(profiles)}, {sidebar_width()}, {json.dumps(ir_parameters(exe.parent / 'res'))}, {json.dumps(options)});"
            # Every NAM engine the firmware may have (A2 Lite, Pedal, Lite 16): a version put on its block is bound to it.
            f"\nconst targetBinding = {f'installTargetBinding({json.dumps(binding_options)})' if navigation else 'null'};"
            f"\nconst toneView = installToneView({json.dumps(nam_modes.tiles(firmware))}, {json.dumps(options)}, targetBinding);{after}\nsend({{ type: 'ready' }});"
        )
        if navigation:
            def floor_gone():
                # (the Floor turned off after a send: the restart Art packs asks for, so its note goes)
                import floor_send
                floor_send.floor_restarted(library.folder)
            host = NavigationHost(script, workspace, library, detached, on_floor_gone=floor_gone)
        def slot_usage():
            from workbench import usage_view
            return usage_view(memory.presets())
        preview = TonePreview(script, workspace, CONVERTER, detached, message, library=library,
                              client_id=client_id, browser_factory=partial(ToneBrowser, mode=tone_window),
                              payload_callback=(lambda _: host.metadata_changed()) if host else None,
                              trace_callback=trace if navigation else None,
                              optimize=bool(navigation and os.environ.get('HX_EDIT_NO_OPTIMIZE') != '1'),   # (tools: nam_tools, on first use)
                              pedal_block=bool(navigation and floor_pedal),
                              nam_load=running.nam_load if floor_reference else 36.0,
                              pedal_load=running.pedal_load if floor_reference else 7.5,
                              lite16_block=bool(navigation and floor_lite16),
                              lite16_load=running.lite16_load if floor_reference else 28.0,
                              lite14_block=bool(navigation and floor_lite14),
                              lite14_load=running.lite14_load if floor_reference else 25.75,
                              # (the library card's "On the Floor: slot 11 · 3 presets" under each version)
                              slot_usage=slot_usage if memory else None,
                              # (what the library card's Send capture to Floor may do: this launch's Floor answer)
                              floor=FLOOR_SEEN if floor_reference else None,
                              level=bool(navigation), level_di=level_di(exe) if navigation else None)
        if navigation:
            # Send / Remove capture to Floor at once, through HX Edit's own link (floor_store_live.py); queued as before
            # when its script is not in place or the Floor cannot take it now
            from floor_store_live import LiveStore
            live_store = LiveStore(lambda name, *args: getattr(script.exports_sync, name)(*args), detached,
                                   job_lock=FLOOR_JOB, trace=trace,
                                   **({'transport_factory': SIM_STORE.transport} if SIM_STORE is not None else {}))
            preview.live_store = live_store
            # (the card's "→ Model N" on a Lite-store Floor: the store's last whole LIST, through HX Edit or this start's)
            preview.store_listing = lambda: live_store.listing(FLOOR_STORE_SESSION)[0]
            # (the look's store numbers no library capture holds are named from the same LIST: floor_store.store_list)
            import floor_store
            floor_store.set_store_list(lambda: live_store.listing(FLOOR_STORE_SESSION)[0])
            if change_settings:
                # A Floor setting changed from the Workbench's Floor settings page, through HX Edit's own link
                # (floor_settings_change: checked here, read, written once, read again; FLOOR_JOB held for it)
                import floor_settings_change
                settings_change = floor_settings_change.Changes(
                    FLOOR_SETTINGS_READ, lambda name, *args: getattr(script.exports_sync, name)(*args), detached,
                    job_lock=FLOOR_JOB, trace=trace)
                if FLOOR_SETTINGS_KEEP is not None:
                    # (putting settings back after a firmware install: its rows go through these same changes, and a
                    # change from the page goes into the kept copy; floor_settings_keep)
                    FLOOR_SETTINGS_KEEP.attach(settings_change)
            if floor_firmware.lite_store(FLOOR_SEEN) and library is not None:
                # (a Floor whose store holds its Lite captures: those still in IR slots are found from what this launch
                # knows, said on the Workbench, and moved only on the player's Review and Move; lite_migration_ui)
                from lite_migration_ui import LiteMigration
                def migration_names():
                    # (each slot's name as HX Edit's IR list gives it, the Workbench's reading: the store file's name
                    # when the library does not know the capture)
                    seen = getattr(workbench, 'state', None) if workbench is not None else None
                    seen = seen if isinstance(seen, dict) else {}
                    return {c['slot']: c.get('name') for key in ('captures', 'otherCaptures', 'versionCaptures')
                            for c in seen.get(key) or [] if isinstance(c, dict) and isinstance(c.get('slot'), int)}
                def migration_check():
                    if detached.is_set():
                        return False                # (HX Edit's script is gone: no check can start)
                    script.post({'type': 'checkSlots', 'payload': {}})
                    return True
                def migration_slot_total():
                    # (the check's "of N": the permanent IR slots that hold something, as the Workbench last read them)
                    seen = getattr(workbench, 'state', None) if workbench is not None else None
                    seen = seen if isinstance(seen, dict) else {}
                    used = {c.get('slot') for key in ('captures', 'irs', 'otherCaptures') for c in seen.get(key) or []
                            if isinstance(c, dict) and isinstance(c.get('slot'), int) and 1 <= c['slot'] <= 127}
                    return len(used) or None
                lite_migration = LiteMigration(library, live_store, FLOOR_SEEN, session=lambda: FLOOR_STORE_SESSION,
                                               payloads=host.service.payload_wavs if host is not None else None,
                                               names=migration_names, check_slots=migration_check,
                                               slot_total=migration_slot_total)
            from nam_sidebar import NamSidebar
            def sidebar_action(action, identity, variant=None):
                # (variant: a Lite-store Floor's Put on Floor menu, the version chosen: "load:<id>:<variant>")
                if not detached.is_set():
                    script.post({'type': 'namSidebarAction', 'payload': {'action': action, 'id': identity,
                                                                         **({'variant': variant} if variant else {})}})
            from tone_preview import card_floor_store
            sidebar = NamSidebar(script, library, detached, action_handler=sidebar_action, trace=trace, store_shown=store_shown,
                                 store_view=lambda: card_floor_store(FLOOR_SEEN, live_store,
                                                                     live_store.listing(FLOOR_STORE_SESSION)[0], library)
                                 if floor_firmware.lite_store(FLOOR_SEEN) else None)
            preview.sidebar_status = sidebar.status
            preview.drop_handler = sidebar.drop       # the library window's drag onto the chain
            preview.native_drag_handler = sidebar.native_drag
            from dsp_meter import DspMeter
            # The HX Unbound menu button (beside the TONE3000 button): Level presets (in builds that have
            # them), the Floor look and the NAM library.
            def unbound_choice(name):
                if name == 'level' and preview.level:
                    sidebar_action('level', '')
                elif name == 'look':
                    sidebar_action('look', '')
                elif name == 'library':
                    sidebar_action('expand', '')
                elif name == 'checkSlots':
                    # Every permanent slot read back, ignoring what this PC remembers (nam_view checkAllSlots, R8).
                    if not detached.is_set():
                        script.post({'type': 'checkSlots', 'payload': {}})
                elif name == 'realNames' and names_from_floor():
                    # (look sync: HX Edit shows the names the Floor's firmware has; the switch would only contradict them.
                    # Show gear as in Art packs keeps the library's own choice, shown as waiting)
                    meter.set_real_names(names_real())
                    for view in (workbench, focus):
                        if view is not None:
                            view.notice(names_note())
                    if workbench is not None:
                        workbench.show_options(menu_options())
                elif name == 'realNames':
                    # The catalog is renamed when the copy is prepared, so the choice applies from the next launch.
                    on = not nam_catalog.real_names_on()
                    nam_catalog.save_setting(nam_catalog.REAL_NAMES_KEY, on)
                    meter.set_real_names(on)
                    if workbench is not None:
                        workbench.show_options(menu_options())
                    floor_refresh()                  # (Art packs' Show gear as follows the switch)
                elif name == 'irDots':
                    on = not ir_dots[0]
                    ir_dots[0] = on
                    nam_catalog.save_setting('irNamDots', on)
                    meter.set_ir_dots(on)
                    if not detached.is_set():
                        script.post({'type': 'irDots', 'payload': {'on': on}})
                elif name in ('chainLarge', 'chainNames', 'chainGlow'):
                    on = not chain_options[name]
                    chain_options[name] = on
                    nam_catalog.save_setting(name, on)
                    meter.set_chain_option(name, on)
                    if not detached.is_set():
                        script.post({'type': 'chainOption', 'payload': {'name': name, 'on': on}})
                elif name == 'focusMode':
                    focus_mode(not focus_on[0])
                elif name == 'workbench':
                    workbench_mode(True)
                elif name.startswith('layout:'):
                    # Classic's chooser (Reveal B12): that layout, kept as the page's own chooser keeps it, and shown
                    from workbench import LAYOUT as LAYOUT_KEY, checked_layout as layout_choice
                    choice = layout_choice(name.split(':', 1)[1])
                    if choice:
                        nam_catalog.save_setting(LAYOUT_KEY, choice)
                        workbench_mode(True)
                        if workbench is not None:
                            workbench.show_options(menu_options())
                elif name in ('chainIcons', 'chainGear') and (name == 'chainGear') != chain_art[0]:
                    unbound_choice('chainArt')           # (the pair: one of the two, the same switch as the option)
                elif name == 'chainArt':
                    on = not chain_art[0]
                    chain_art[0] = on
                    nam_catalog.save_setting('chainModelArt', on)
                    try:                                 # (HX Edit's block list follows at the next launch; the chain at once)
                        nam_catalog.choose_model_art(exe.parent / 'res', on)
                    except OSError as error:
                        trace({'type': 'chainArt', 'event': 'pictures-failed', 'error': str(error)})
                    meter.set_chain_art(on)
                    if not detached.is_set():
                        script.post({'type': 'chainArt', 'payload': {'on': on}})
            # Focus Mode, on or off: the pane, the script that reads the blocks for it, and the menu's tick.
            # It starts off with every launch, and the page's own "Editor" button turns it off the same way.
            focus_on = [False]
            focus_seen = [False]        # Focus Mode shown at least once this launch (the TONE3000 open says so, S1)
            focus_missing = [False]     # its script did not install (a byte guard): the menu item says so
            # The Workbench, on or off (settings.json "workbench", kept from one launch to the next). It is shown while
            # it is on and Focus Mode is not: Focus Mode's "Editor" button comes back to it, and the two panes never
            # stand over each other. HX Edit's own toolbar items (the meter, the Unbound button) step aside for either.
            workbench_on = [False]
            # HX Edit's window frame while either pane covers its screen (window_frame.py): a dark title bar. Its menu
            # row stays unless settings.json "workbenchMenuBar" is false (the Workbench's menu has the switch). With
            # the row away HX Edit's window comes back one row taller at the next launch: the frame keeps the
            # window's size (settings.json "hxWindowSize") and gives it its height back.
            # The row goes only once menu_row.js said it stands in for it ("menuRow" ready, below): without that HX
            # Edit ignores its own Save. A failure there never stops a pane from showing.
            from window_frame import MENU_BAR, WINDOW_SIZE, WindowFrame
            def menu_bar_kept():
                return nam_catalog.load_settings().get(MENU_BAR) is not False
            def frame_kept(handle):
                if not detached.is_set():
                    script.post({'type': 'menuRow', 'payload': {'kept': handle}})
            def frame_dark(window, on):
                if not detached.is_set():
                    script.post({'type': 'menuDark', 'payload': {'window': int(window) & 0xffffffff, 'on': bool(on)}})
            frame = WindowFrame(trace=trace, on_kept=frame_kept, on_dark=frame_dark,
                                size=nam_catalog.load_settings().get(WINDOW_SIZE),
                                on_size=lambda size: nam_catalog.save_setting(WINDOW_SIZE, size))
            def layout_kept():
                # the Workbench's layout (Batch 4), settings.json "workbenchLayout"; the Workbench when it cannot be read
                try:
                    from workbench import layout_of
                    return layout_of(nam_catalog.load_settings())
                except Exception:
                    return 'workbench'
            def scene_pin_kept():
                # Rig on stage's scene pin (Reveal B11), settings.json "workbenchScenePin"; on when it cannot be read
                try:
                    from workbench import scene_pin_of
                    return scene_pin_of(nam_catalog.load_settings())
                except Exception:
                    return True
            def drawer_width_kept():
                # the Captures drawer's dragged width, settings.json "workbenchDrawerWidth"; the default when it cannot be read
                try:
                    from workbench import drawer_width_of
                    return drawer_width_of(nam_catalog.load_settings())
                except Exception:
                    return 328
            def settings_page():
                # (the Floor settings page as this launch's changes leave it: its values, controls and what each change did)
                try:
                    import floor_settings
                    view = floor_settings.page_view(FLOOR_SETTINGS_READ, change=settings_change) or FLOOR_SETTINGS
                    snapshot_edits_follow(view)
                    if unbound_files is not None and isinstance(view, dict) and view.get('state') == 'read':
                        view = dict(view, files={'restore': unbound_files.restoring, 'notice': unbound_files.notice})
                    back = FLOOR_SETTINGS_KEEP.view() if FLOOR_SETTINGS_KEEP is not None else None
                    if back is not None and isinstance(view, dict) and view.get('state') == 'read':
                        view = dict(view, putBack=back)     # (floor_settings_keep.Keep.view)
                    return view
                except Exception:
                    return FLOOR_SETTINGS
            def update_changed():
                if workbench is not None and not detached.is_set():
                    workbench.show_options(menu_options())
                for step in on_classic:
                    step()
            updates = start_updates(update_changed)
            def menu_options():
                # (firmwareNotice: the Floor did not say which firmware it runs this launch; one line on the page until OK)
                return {'level': bool(preview.level), 'menuRow': frame.menu_ok, 'menuBar': menu_bar_kept(), 'layout': layout_kept(),
                        'firmwareNotice': firmware_note, 'realNames': names_real(), 'namesFromFloor': names_from_floor(), 'namesNote': names_note(),
                        # (floorSettings: the Floor settings page, read at this start: floor_settings.page_view; None: no page)
                        'floorSettings': FLOOR_SETTINGS if settings_change is None and unbound_files is None else settings_page(), 'drawerWidth': drawer_width_kept(), 'scenePin': scene_pin_kept(),
                        # (an installed editor's update line, app_update; None: a clone, updated with git)
                        'update': updates.view() if updates is not None else None,
                        # (floor_version: stock, older or newer firmware on the Floor; None without a Floor profile)
                        'firmwareCheck': FLOOR_VERSION.view() if FLOOR_VERSION is not None else None}
            def frame_show():
                try:
                    frame.apply(focus_on[0] or workbench_on[0], menu_bar_kept())
                except Exception as error:
                    trace({'type': 'windowFrame', 'event': 'failed', 'error': str(error)})
            classic_said = set()
            def classic_lines():
                """The firmware line and the update line in Classic, once each per launch: in the DSP meter's place for a few
                seconds (the Workbench and the other layouts keep theirs until they are answered)."""
                if meter is None or not meter_seen[0] or workbench_on[0] or focus_on[0]:
                    return
                update = updates.view() if updates is not None else {}
                for words in (FLOOR_VERSION.classic() if FLOOR_VERSION is not None else '',
                              f"HX Edit Unbound {update['version']} is available. Update it from the Workbench."
                              if update.get('state') == 'available' else ''):
                    if words and words not in classic_said:
                        classic_said.add(words)
                        trace({'type': 'startup', 'event': 'classic-line', 'said': words})
                        meter.receive({'type': 'dspNotice', 'text': words})
                        return                           # (one at a time: the next when the meter is placed again)
            on_classic.append(classic_lines)
            def workbench_show():
                shown = workbench_on[0] and not focus_on[0]
                if not shown and preview is not None and preview.bounds_override is not None:
                    preview.place_over(None)             # (a tool over the Workbench goes back over HX Edit's own panel)
                    if workbench is not None:
                        workbench.set_raise(True)
                if workbench is not None:
                    if shown:                            # (the looks may have been changed in Focus Mode meanwhile)
                        workbench.show_look(nam_catalog.load_settings())
                    workbench.set_on(shown)
                meter.set_chain_option('focusMode', focus_on[0] or workbench_on[0])
                frame_show()
                if not detached.is_set():
                    script.post({'type': 'focusMode', 'payload': {'pane': 'workbench', 'on': shown}})
            def metronome_pane():
                if metronome is not None:                # (its values are asked for only while a pane is shown)
                    metronome.pane('focus' if focus_on[0] else 'workbench' if workbench_on[0] else '')
            def workbench_mode(on, notice=None, keep=True):
                if on and (workbench is None or focus_missing[0]):
                    on, notice = False, 'The Workbench is not available in this copy.'
                workbench_on[0] = on
                if keep:
                    nam_catalog.save_setting('workbench', on)
                workbench_show()
                metronome_pane()
                if notice:
                    meter.receive({'type': 'dspNotice', 'text': notice})
                else:
                    classic_lines()
            def focus_mode(on, notice=None):
                if on and (focus is None or focus_missing[0]):
                    on, notice = False, 'Focus Mode is not available in this copy.'
                focus_on[0] = on
                if on:
                    focus_seen[0] = True                 # (for the TONE3000 open's trace, S1)
                # (S3: one pane over HX Edit's window all the way through: going back, the Workbench is shown before
                # Focus Mode goes; coming in, the Workbench stays until Focus Mode's page is up: its first use starts
                # its pane, and hiding the Workbench at once showed HX Edit's own screen for a moment)
                if not on:
                    workbench_show()
                if focus is not None:
                    if on:                               # the defaults may have been changed on the Floor look page meanwhile
                        focus.show_look(nam_catalog.load_settings())
                    if on and workbench is not None and library is not None:
                        try:                             # (and the store as it is now, for Focus Mode: show_library)
                            from workbench import library_view as library_now
                            show_library(library_now(library, library_trouble(), library_store(live_store), shown=store_shown(), migration=migration_view(), amps=amps_view()))
                        except Exception as error:
                            trace({'type': 'focusView', 'event': 'store-view-failed', 'error': str(error)[:200]})
                    focus.set_on(on)
                metronome_pane()
                meter.set_chain_option('focusMode', on)
                if notice:
                    meter.receive({'type': 'dspNotice', 'text': notice})
                if not detached.is_set():
                    script.post({'type': 'focusMode', 'payload': {'on': on}})
                if on and focus is not None and not focus.page_ready:
                    def ready_then():                    # (once: the page's ready, or 4 s, whichever comes first)
                        if focus_on[0] and not ready_done[0]:
                            ready_done[0] = True
                            workbench_show()
                    ready_done = [False]
                    focus.on_ready = ready_then
                    Timer(4.0, ready_then).start()
                    trace({'type': 'focusView', 'event': 'waits-for-page'})
                elif on:
                    workbench_show()                     # out of Focus Mode's way
            def focus_load(number, view=None):
                view = view or focus                     # the pane that asked (Focus Mode or the Workbench)
                try:
                    import nam_level
                    if metronome is not None:
                        metronome.asked(number)          # (no metronome change until HX Edit is there too)
                    nam_level.load_preset(number)
                except Exception as error:               # no MIDI port, or it is busy: said in the pane
                    trace({'type': 'focusView', 'event': 'preset-load-failed', 'number': number, 'error': str(error)})
                    view.notice(f'Preset {number:03d} did not load. {error}')
                    return
                for _ in range(30):                      # HX Edit follows within a moment when the Floor took it
                    time.sleep(.1)
                    preset = (view.state or {}).get('preset') if isinstance(view.state, dict) else None
                    if isinstance(preset, dict) and preset.get('number') == number:
                        return
                if view.on:
                    trace({'type': 'focusView', 'event': 'preset-load-unseen', 'number': number})
                    view.notice(f'The Floor did not load preset {number:03d}. Check MIDI PC Receive in its Global Settings.')
            floor_actions = [None]                       # Floor look's Art packs (floor_send.FloorActions)
            def floor_panes():
                return [view for view in (workbench, focus) if view is not None]
            def show_library(view):
                # The NAM library's view for the Workbench, and its capture store for Focus Mode, which names, pictures
                # and offers the store's captures from it as the Workbench does (focus_view.show_store)
                workbench.show_library(view)
                if focus is not None:
                    focus.show_store(view)
            def floor_packs():
                # Floor look's Art packs (floor_packs.js) in either pane, the same actions as the classic Floor look
                # page's (floor_send.FloorActions): Send to Floor / Apply now hand over to the send window and HX Edit
                # closes; the real-gear download runs on its own thread. What it says goes to the pages with its state.
                if library is None or not floor_panes():
                    return None
                if floor_actions[0] is None:
                    import floor_send
                    said = {'text': '', 'busy': False}
                    def say(words, busy=False):
                        said.update(text=str(words or ''), busy=bool(busy))
                    def post(art):
                        actions.art_event(art)
                        shown = dict(actions.state(fresh=not art.get('running')), said=dict(said))
                        follow_floor(shown)
                        for view in floor_panes():
                            view.show_floor(shown)
                    actions = floor_send.FloorActions(library, say=say, post=post)
                    actions.said = said
                    actions.changed = lambda: floor_refresh()       # (the send window finished, stopped or closed)
                    # The live look (docs/LIVE_LOOK.md, settings.json "linkBridge"): once HX Edit holds the Floor with
                    # the link bridge, a look change goes to the Floor at once and is saved on it just after
                    import floor_live
                    actions.live = floor_live.LiveLook(library, actions.memory_of, on_change=lambda: floor_refresh(),
                                                       trace=trace)
                    Thread(target=actions.live.watch, args=(live_stop,), daemon=True).start()
                    floor_actions[0] = actions
                return floor_actions[0]
            def floor_live_change():
                # A look change saved here goes to the Floor now when the live look can run (else it waits for Apply
                # now or the close, as before)
                actions = floor_packs()
                if actions is not None and actions.live is not None:
                    Thread(target=actions.live.change, daemon=True).start()
            look_loaded = [None]                         # the preset loaded, as nam_view.js's look round says it
            def note_preset_name(key, name, why, same):
                # A save or a rename the editor saw (HX Edit's Save or Save As, the Workbench's rename): the Floor keeps
                # that place's number under the new name, and so does the kept reading of the Floor's preset numbers, so
                # the preset's look goes to the Floor at once (floor_presets.note_name: only while the kept reading is HX
                # Edit's own Presets list everywhere but that place). -> True when it changed.
                import floor_send
                try:
                    setlist = int(str(key).split(':')[0])
                except ValueError:
                    return False
                seen = [getattr(view, 'names_seen', None) for view in (focus, workbench) if view is not None]
                shown = next((one['presets'] for one in seen if one and one.get('setlist') == setlist), None)
                noted = floor_send.note_preset_name(key, name, shown, same=same)
                if noted:
                    trace({'type': 'presetNumbers', 'event': 'named', 'why': why, 'key': key})
                return noted
            def preset_round(payload):
                # Look sync, stage 2 (docs/LIVE_LOOK.md section 11): a preset's own look is a draft until the preset is
                # saved. nam_view.js's look round (noteLookRound / lookSaved, apart from the version slots' round, so
                # it follows presets whose slots can't be read) says which preset is loaded ("loaded"), when HX Edit
                # saved it ("save", key: where it was saved, so Save As keeps it at the new place; from: the preset
                # loaded) or left it unsaved ("discard": another preset loaded, from HX Edit or the Floor's switches).
                # focus_view.draft_round keeps the draft only for a save of the draft's own preset, as both the save and
                # look_loaded say; anything else drops it. The live look then puts the saved look on the card, or back
                # on the Floor's screen.
                import focus_view
                # (a save seen: the Floor's number at that place kept under the saved name, and in place its look's name too)
                noted = payload.get('kind') == 'save' and note_preset_name(payload.get('key'), payload.get('name'), 'save',
                                                                           payload.get('from') == payload.get('key'))
                settings = nam_catalog.load_settings()
                draft = focus_view.look_draft(settings)
                changed, look_loaded[0] = focus_view.draft_round(settings, payload, look_loaded[0])
                if not changed:
                    if noted and payload.get('key') in focus_view.preset_looks(settings):
                        floor_live_change()             # (its look, kept already, can go to the Floor now)
                    return
                for key, kept in changed.items():
                    nam_catalog.save_setting(key, kept)
                trace({'type': 'lookDraft', 'event': 'saved' if focus_view.LOOKS_KEY in changed else
                       'dropped' if focus_view.DRAFT_KEY in changed else 'unparked',
                       'round': payload.get('kind'), 'key': draft[0] if draft else None,
                       'to': payload.get('key') or payload.get('to'), 'from': payload.get('from')})
                for view in (focus, workbench):
                    if view is not None:
                        view.show_look(nam_catalog.load_settings())
                floor_refresh()
                floor_live_change()
            def follow_look(payload):
                # Look sync, "lookMarksPreset" (docs/LIVE_LOOK.md section 11): HX Edit's Undo and Redo drive the look.
                # focus_view.js's lookFollow says what they did to the look mark: undone ("park": the draft is parked,
                # the saved look shown again, on the Floor's screen too), redone ("restore": the parked draft back) or
                # gone from what HX Edit can redo ("drop"). No mark is made or taken back here (mark_look is not run).
                import focus_view
                event = payload.get('event')
                changed = focus_view.look_follow(nam_catalog.load_settings(), event, payload.get('key'))
                trace({'type': 'lookDraft', 'event': 'follow', 'follow': event, 'key': payload.get('key'), 'done': bool(changed)})
                if not changed:
                    return
                for key, kept in changed.items():
                    nam_catalog.save_setting(key, kept)
                if focus_view.DRAFT_KEY in changed:
                    for view in (focus, workbench):
                        if view is not None:
                            view.show_look(nam_catalog.load_settings())
                    floor_refresh()
                    floor_live_change()
            def mark_look(view, before):
                # Look sync (settings.json "lookMarksPreset", on unless false: focus_view.look_marks_on; LIVE_LOOK.md section
                # 11): a look draft made marks the preset changed in HX Edit (one undo step that changes nothing), a
                # draft gone on the same preset takes that step back (focus_view.look_mark_step, focus_view.js
                # lookMarkCommand).
                import focus_view
                command = focus_view.look_mark_step(before, nam_catalog.load_settings(), view.state)
                if command and not detached.is_set():
                    script.post({'type': 'focusCommand', 'payload': command})
                    trace({'type': 'lookDraft', 'event': 'mark', **command})
            told_next = [False]
            def follow_floor(state):
                # Look sync (gear_follow, docs/LIVE_LOOK.md): a reading may say the Floor's gear differs from what HX Edit
                # shows. The Workbench and Focus Mode follow at once (their catalog again, the Floor's names over the
                # copy's); HX Edit's own block list, names and pictures only at its next start, said once, quietly.
                if isinstance(state, dict):
                    state['namesSwitch'] = floor_names_switch()      # (how Art packs says the names are changed)
                follow = state.get('follow') if isinstance(state, dict) else None
                if not isinstance(follow, dict) or SHOWN is None:
                    return
                import gear_follow
                now = {part: follow.get(part) for part in ('names', 'pictures')}
                before = gear_now[0] or {}
                gear_now[0] = follow
                if now != {part: before.get(part) for part in ('names', 'pictures')}:
                    overlay = nam_catalog.names_overlay(exe.parent / 'res', now['names'])
                    for view in floor_panes():
                        view.show_gear(now, overlay)
                    trace({'type': 'gear', 'event': 'follow', **now})
                if now['names'] != before.get('names') or names_from_floor() != bool((before.get('follows') or {}).get('names')):
                    if meter is not None:
                        meter.set_real_names(names_real())
                    if workbench is not None:
                        workbench.show_options(menu_options())
                # (only what differs because HX Edit follows the Floor; a new Show gear as with no Floor known says
                # so in Art packs itself)
                later = [part for part in gear_follow.differs(now, SHOWN) if (follow.get('follows') or {}).get(part)]
                state['follow'] = dict(follow, next_start=later)
                if later and not told_next[0]:
                    told_next[0] = True
                    for view in floor_panes():
                        view.notice(NEXT_START)
            def floor_refresh():
                # Art packs' state again (a look change may now be waiting: floor-look.json's hash), off this thread
                actions = floor_packs()
                if actions is None:
                    return
                def run():
                    try:
                        shown = dict(actions.state(), said=dict(actions.said))
                        follow_floor(shown)
                        for view in floor_panes():
                            view.show_floor(shown)
                    except Exception as error:           # (Art packs only: never the launcher)
                        trace({'type': 'floorLook', 'event': 'packs-state-failed', 'error': str(error)})
                Thread(target=run, daemon=True).start()
            def floor_ask(value, shown):
                # A click in Art packs or its line, in a pane that is shown (focus_view.checked_floor_ask): its state again, Send to
                # Floor or Apply now (asked on the page first: HX Edit closes), the real-gear download, Stop.
                from focus_view import checked_floor_ask
                asked = checked_floor_ask(value)
                actions = floor_packs() if asked and shown else None
                if actions is None:
                    return
                do, argument = asked
                if do in ('send', 'apply', 'check'):
                    actions.hand_over(do)
                elif do == 'use':
                    # Show gear as: Real gear names and the real-gear pictures together (HX Edit shows the names from
                    # its next start); the menu's Real gear names switch follows
                    if actions.use(argument):
                        if meter is not None:
                            meter.set_real_names(names_real())
                        if workbench is not None:
                            workbench.show_options(menu_options())
                elif do == 'artGet':
                    actions.art_get(argument)
                elif do == 'artStop':
                    actions.art_stop()
                elif do == 'restarted':
                    actions.restarted()
                elif do == 'show':
                    actions.show_window()
                floor_refresh()
            def pane_request(view, shown, name, value):
                # What either pane asks of HX Edit, each request checked by the pane's driver (focus_view.FocusView)
                # and only while that pane is shown. True when it was one of these.
                if name == 'select' and isinstance(value, dict) and value.get('dsp') in (0, 1) and isinstance(value.get('id'), str):
                    # A block clicked in the pane's chain: HX Edit selects it, and the pane follows.
                    if shown and not detached.is_set():
                        script.post({'type': 'focusCommand', 'payload': {'action': 'select', 'dsp': value['dsp'], 'id': value['id'][:16]}})
                elif name in ('set', 'snapshot', 'preset', 'model', 'capture', 'version', 'add', 'remove', 'move', 'moveSplit', 'route', 'endpoint', 'assign', 'snapValue', 'snapJob', 'splitType', 'ir', 'rename', 'snapColor', 'setlist'):
                    # A knob, a switch or the bypass (inside the model's own range: view.checked_set), another snapshot,
                    # another preset of the loaded setlist (focus_view.js first closes a drag left open, then asks back:
                    # 'load'), or another model or a capture for the block the pane shows.
                    check = {'set': view.checked_set, 'snapshot': view.checked_snapshot, 'preset': view.checked_preset,
                             'model': view.checked_model, 'capture': view.checked_capture,
                             # the Workbench's Version row: another version of the amp at the block's number (amp_send.js)
                             'version': view.checked_version,
                             # the Workbench's changes to the chain: a block added, removed or moved (HX Edit's own entries)
                             'add': view.checked_add, 'remove': view.checked_remove, 'move': view.checked_move,
                             'moveSplit': view.checked_split, 'route': view.checked_route, 'assign': view.checked_assign,
                             'endpoint': view.checked_endpoint,              # (an input's or an output's place, R7)
                             'snapValue': view.checked_snap_value, 'splitType': view.checked_split_type,
                             # Amp per snapshot: values written into some snapshots of the block (snapshot_amps.js)
                             'snapJob': view.checked_snap_job,
                             'ir': view.checked_ir,
                             # the Workbench's name box: a snapshot's name in the edit buffer (one undo step)
                             'rename': view.checked_rename,
                             # its colour list: a snapshot's LED colour in the edit buffer (one undo step)
                             'snapColor': view.checked_snapshot_color,
                             # the Workbench's setlists: another setlist looked at (HX Edit's list asked for its names)
                             'setlist': view.checked_look}[name]
                    command = check(value) if shown else None
                    if command and not detached.is_set():
                        script.post({'type': 'focusCommand', 'payload': command})
                elif name in ('metronome', 'metronomeView'):
                    # The metronome tile (floor_metronome): a change of the preset's beats or accent, checked there; and
                    # its controls opened or closed, the page focused, Per Preset turned on
                    if metronome is not None and shown:
                        (metronome.ask if name == 'metronome' else metronome.look)(value)
                elif name in ('undo', 'redo'):
                    # HX Edit's own Undo / Redo (its Edit menu's entries, focus_view.js), as the pane's buttons ask them.
                    # (key: the pane's key that asked it, Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z, for the script's trace)
                    if shown and not detached.is_set():
                        payload = {'action': name}
                        if isinstance(value, dict) and value.get('key') in ('ctrl+z', 'ctrl+y', 'ctrl+shift+z'):
                            payload['key'] = value['key']
                        script.post({'type': 'focusCommand', 'payload': payload})
                elif name == 'load':
                    # The preset is loaded as a footswitch or the Level tool loads it (a MIDI Program Change over
                    # USB); HX Edit follows on its own. Nothing is saved; what was not saved in the preset left
                    # behind is lost, as with HX Edit's own preset list.
                    if shown and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 127:
                        Thread(target=focus_load, args=(value, view), daemon=True).start()
                else:
                    return False
                return True
            def focus_action(name, value):
                if name == 'exit':
                    focus_mode(False)
                elif name == 'failed':
                    focus_mode(False, 'Focus Mode could not start.')
                elif focus is not None and pane_request(focus, focus_on[0], name, value):
                    pass
                elif name == 'look':
                    # Change look in the pane: a block's or a preset's own look (settings.json presetLooks), or a
                    # default (floorLook.assign, the same one the Floor look page edits). Checked by focus_view.
                    if focus is not None and focus_on[0]:
                        before = nam_catalog.load_settings()
                        changed = focus.changed_look(value, before)
                        for key, kept in changed.items():
                            nam_catalog.save_setting(key, kept)
                        if changed:
                            mark_look(focus, before)
                            focus.show_look(nam_catalog.load_settings())
                            floor_refresh()
                            floor_live_change()         # (on the Floor at once, with the live look)
                elif name == 'floor':
                    floor_ask(value, focus is not None and focus_on[0])   # (Change look's Art packs)
            def workbench_panel(value):
                # The Workbench's lower panel as the page measured it (its own pixels), in HX Edit's window: where a
                # tool's window goes instead of HX Edit's own panel. None when it is not a sensible rectangle.
                pane = workbench.bounds if isinstance(workbench.bounds, dict) else None
                if not pane or not isinstance(value, dict):
                    return None
                found = [value.get(key) for key in ('x', 'y', 'w', 'h')]
                if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in found):
                    return None
                x, y, w, h = (int(round(n)) for n in found)
                w, h = min(w, int(pane['w']) - x), min(h, int(pane['h']) - y)
                if x < 0 or y < 0 or w < 200 or h < 120:
                    return None
                return {'visible': True, 'x': int(pane['x']) + x, 'y': int(pane['y']) + y, 'w': w, 'h': h}
            def preview_free(then, keep_workbench=False):
                # TonePreview runs one session at a time (HX Edit's script allows one): the one open closes first,
                # as its own Close does, then `then` runs. keep_workbench: the Workbench's own session may stay.
                def wait():
                    alive = preview.thread is not None and preview.thread.is_alive()
                    if alive and not (keep_workbench and preview.workbench):
                        preview.close_window('workbench')
                        deadline = time.monotonic() + 8
                        while preview.thread is not None and preview.thread.is_alive() and time.monotonic() < deadline:
                            time.sleep(.05)
                    then()
                Thread(target=wait, daemon=True).start()
            def workbench_tool_closed():
                preview.on_presentation = None
                workbench.set_raise(True)
                workbench.tool_closed()                      # (the page closes the frame it sat in)
            def workbench_tool_presentation(mode):
                # TONE3000's own Pop out / Dock while it sits in the Workbench: popped out, the Workbench goes back to
                # the chain (the window plays on in its own window; the pane raises itself again, no child window
                # over it); docked, the page opens its view again around it.
                trace({'type': 'workbench', 'event': 'tool-presentation', 'mode': mode})
                workbench.set_raise(mode == 'floating')
                workbench.show_session('presentation', {'mode': mode})
            def amp_action(do, identity, request):
                import floor_amps
                import floor_firmware
                import floor_store_live
                if not floor_firmware.version_store(FLOOR_SEEN):
                    return                                  # (nothing of it on any other Floor)
                live = live_store if live_store is not None and live_store.installed is True else None
                if do == 'ampUsers':
                    def ask_users():
                        users = (floor_store_live.AmpSender(live).users(request['num'], FLOOR_SEEN) if live is not None
                                 else {'state': 'unknown', 'presets': []})
                        workbench.show_session('ampUsers', {'num': request['num'], **users})
                    Thread(target=ask_users, daemon=True, name='amp-users').start()
                    return
                if do == 'ampCancel':
                    floor_amps.cancel(library, identity)
                    return
                # (the send dialog is told how it came out: workbench.show_session 'ampDone')
                outcome = lambda said: workbench.show_session('ampDone', {'id': identity, **said})
                asked = {'do': {'ampSend': 'send', 'ampOff': 'off', 'ampMove': 'move'}[do], **request}
                if live is not None:
                    floor_store_live.AmpSender(live).click(library, identity, asked, FLOOR_SEEN, workbench.notice,
                                                           outcome=outcome)
                    return
                # (no link: queued for the close, as Remove from Floor is: floor_store_live.amp_queued)
                floor_store_live.amp_queued(live_store, library, identity, asked, FLOOR_SEEN, workbench.notice, outcome)
            def workbench_action(name, value):
                if name == 'floorSetting':
                    # The Floor settings page's pick: {id, to, from}, checked by floor_settings_change; nothing with
                    # settings.json "floorSettingsChange": false (no Changes then)
                    if settings_change is not None:
                        settings_change.ask(value)
                    return
                if name == 'floorSettingsBack':
                    # (first the answer to a settings file's "Restore these?": {do: 'restore' | 'cancel', seq})
                    if unbound_files is not None and unbound_files.answer(value):
                        return
                    # Put back / Leave them after a firmware install: {do, ids?, at}, checked by floor_settings_keep; nothing
                    # without the switch and a kept copy (no Keep then), nothing sent without the changes' sender
                    if settings_change is not None and FLOOR_SETTINGS_KEEP is not None:
                        FLOOR_SETTINGS_KEEP.message(value)
                    return
                if name == 'tool' and isinstance(value, dict) and value.get('name') in ('look', 'level', 'library', 'tone'):
                    # A tool from the Workbench's rail, over its lower panel (the Workbench stays): its window is placed
                    # there (TonePreview.place_over) and the pane stops raising itself above it until it closes.
                    place = workbench_panel(value)
                    trace({'type': 'workbench', 'event': 'tool', 'name': value['name'], 'place': place, 'pane': workbench.bounds})
                    if preview is None or place is None or (value['name'] == 'level' and not preview.level):
                        workbench_mode(False)                    # (as before: the tool opens on HX Edit's own screen)
                        if value['name'] == 'tone':
                            sidebar_action('catalog', '')
                        else:
                            unbound_choice(value['name'])
                        return
                    def open_tool():
                        preview.on_browser_closed = workbench_tool_closed
                        preview.on_presentation = workbench_tool_presentation if value['name'] == 'tone' else None
                        preview.place_over(place)
                        workbench.set_raise(False)
                        if value['name'] == 'tone':
                            # (placed over the Workbench's frame: the script needs no HX Edit pane for it; the layout
                            # and whether Focus Mode was shown go with it, for its trace: S1)
                            sidebar_action('catalog', f"workbench|layout={layout_kept()}|focus={int(focus_seen[0])}")
                        else:
                            unbound_choice(value['name'])
                    if preview.workbench_open():
                        preview_free(open_tool)              # (the Workbench's Levels session closes first)
                    else:
                        open_tool()
                    return
                if name == 'levels' and isinstance(value, dict):
                    # The Workbench's own Levels page (nam_level_flow.LevelFlow in a session without a window,
                    # TonePreview.WorkbenchSession): open, close, or one of the library page's own Level commands,
                    # which the session checks as it checks them from that page.
                    if preview is None or not preview.level or not workbench_on[0] or focus_on[0]:
                        return
                    do, argument = value.get('do'), value.get('arg')
                    page = value.get('page') if value.get('page') in SESSION_PAGES else 'level'
                    if do == 'open':
                        # (one session for either page: the NAM library's Floor actions run in it too)
                        if preview.workbench_open():
                            preview.workbench_action('levelOpen' if page == 'level' else 'library')
                        else:
                            preview_free(lambda: sidebar_action('workbench', page))
                    elif do == 'close':
                        if preview.workbench_open():
                            preview.close_window('workbench')
                    elif do in LEVEL_COMMANDS and (argument is None or (isinstance(argument, str) and len(argument) <= 20000)):
                        preview.workbench_action(do + (':' + argument if argument else ''))
                    elif library is not None and (action := checked_floor(value, library.entries())):
                        preview.workbench_action(action)
                    return
                if name == 'library' and isinstance(value, dict):
                    # The Workbench's NAM library: the library on this PC changed here (workbench.checked_library):
                    # a capture's kind, instrument or picture, an uploaded picture deleted, a capture removed, its
                    # TONE3000 page opened. Nothing touches the Floor.
                    if library is None or not workbench_on[0] or focus_on[0]:
                        return
                    if value.get('do') == 'view':
                        show_library(library_view(library, library_trouble(), library_store(live_store), shown=store_shown(), migration=migration_view(), amps=amps_view()))
                        return
                    if value.get('do') == 'liteMigration':
                        # The Lite migration's Review / Not now / Move / Close / Check (lite_migration_ui.checked): nothing
                        # is sent but by Move, after a Review
                        from lite_migration_ui import checked as migration_command
                        command = migration_command(value)
                        if command is not None and lite_migration is not None:
                            trace({'type': 'liteMigration', 'event': command})
                            lite_migration.act(command)
                        return
                    if value.get('do') == 'storeList':
                        # The Floor view's "Read the Floor's store": its LIST through HX Edit now (floor_store_live)
                        if live_store is not None:
                            live_store.read_list(library, FLOOR_SEEN, done=lambda: show_library(
                                library_view(library, library_trouble(), library_store(live_store), shown=store_shown(), migration=migration_view(), amps=amps_view())))
                        return
                    if value.get('do') == 'storeRemoveNumber':
                        # The Floor view's Remove from Floor for a store number with no library row on this PC (deleted
                        # here, or put there from another PC): at once through HX Edit, checked against the Floor's own
                        # list (floor_store_live.remove_number); the view is drawn again after it
                        number = checked_store_remove(value)
                        if number is not None:
                            import floor_store_live
                            floor_store_live.remove_number(live_store, library, *number, FLOOR_SEEN, workbench.notice,
                                                           done=lambda: show_library(library_view(
                                                               library, library_trouble(), library_store(live_store), shown=store_shown(),
                                                               migration=migration_view(), amps=amps_view())))
                        return
                    from workbench import checked_amp
                    amp = checked_amp(value, library.entries())
                    if amp is not None:
                        # One amp, one number (a Floor whose store has the version region): Send / Take off / Change
                        # number at once through HX Edit's link when it can (floor_store_live.AmpSender), else queued
                        # for the close or the next start; ampUsers: who plays a number, for the send dialog
                        amp_action(*amp)
                        return
                    edit = checked_library(value, library.entries())
                    if edit is None:
                        return
                    do, identity, choice = edit
                    if do in ('storeSend', 'storeRemove'):
                        # Send capture to Floor / Remove capture from Floor: at once through HX Edit's link when it can
                        # (floor_store_live), else queued for the close or the next start. choice: a Lite variant on a
                        # Floor whose store holds them (its store key, nam_library.store_key), else the Full
                        import floor_store_live
                        import nam_library
                        identity = nam_library.store_key(identity, choice or 'full')
                        floor_store_live.click(live_store, library, identity, 'send' if do == 'storeSend' else 'remove',
                                               FLOOR_SEEN, workbench.notice)
                        return
                    try:
                        if do == 'gear':
                            library.update(identity, gear=choice)
                        elif do == 'instrument':
                            library.set_instrument(identity, choice or None)
                        elif do == 'icon':
                            library.set_icon(identity, choice)
                        elif do == 'iconDelete':
                            library.remove_picture(choice)
                        elif do == 'remove':
                            library.remove(identity)
                        elif do == 'removeMany':
                            library.remove_many(choice)
                        elif do == 'openSource':
                            os.startfile(choice)               # (a TONE3000 page, checked: in the player's browser)
                    except (OSError, ValueError, KeyError) as error:
                        workbench.notice(f'Library: {error}')
                    return
                if name == 'tray' and isinstance(value, dict):
                    # The Workbench's TONE3000 tray: Keep on this PC or Load on Floor for the profile previewing now,
                    # as the window's own card asks it (TonePreview.tone_action checks the shape; browse() the rest),
                    # or Stop preview (the window's own End preview).
                    trial, slot = value.get('trial'), value.get('slot')
                    if preview is not None and value.get('do') == 'end':
                        preview.tone_action('end')
                    elif preview is not None and value.get('do') in ('preview', 'retry', 'source'):
                        # the tray's Preview (the tone picked, again), Try again, View on TONE3000 (the bar's, U1)
                        preview.tone_action({'preview': 'auditionSelected', 'retry': 'retry', 'source': 'source'}[value['do']])
                    elif (preview is not None and value.get('do') == 'replace' and isinstance(value.get('slot'), int)
                          and not isinstance(value.get('slot'), bool) and 1 <= value['slot'] <= 128):
                        preview.tone_action(f"replace:{value['slot']}")                   # every slot taken: this one
                    elif (preview is not None and value.get('do') == 'profile' and isinstance(value.get('id'), int)
                          and not isinstance(value.get('id'), bool) and 0 < value['id'] < 10 ** 12):
                        preview.tone_action(f"model:{value['id']}")                       # the card's Profile list
                    elif (preview is not None and value.get('do') == 'target' and value.get('dsp') in (0, 1)
                          and not isinstance(value.get('dsp'), bool) and isinstance(value.get('id'), str)
                          and re.fullmatch(r'block\d{1,2}', value['id'])):
                        preview.tone_action(f"target:{value['dsp']}:{value['id']}")   # the tray's "Which block?"
                    elif preview is not None and isinstance(trial, int) and not isinstance(trial, bool):
                        if value.get('do') == 'keep':
                            preview.tone_action(f'keep:{trial}')
                        elif value.get('do') == 'full':
                            preview.tone_action(f'full:{trial}')        # Put on Floor as Full (store slot)
                        elif value.get('do') == 'put' and value.get('variant') in ('original', 'light16', 'light14', 'pedal', 'full'):
                            preview.tone_action(f"put:{trial}:{value['variant']}")   # (a Lite-store Floor's Put on Floor)
                        elif value.get('do') == 'save' and isinstance(slot, int) and not isinstance(slot, bool) and 1 <= slot <= 127:
                            preview.tone_action(f'save:{trial}:{slot}')
                    return
                if name == 'notice':
                    workbench.notice(value if isinstance(value, str) else '')   # (the pane's own word: a file it could not read)
                    return
                if name == 'chosen':
                    # The pane's own Windows dialog (focus_view.cs Choose; the page cannot send this): .nam files or a
                    # folder to import, a picture (made 256 px PNG by the pane), a folder to export a capture to.
                    # (also the Floor settings page's Back up and Restore: the settings file to write or to put back)
                    found = checked_settings_chosen(value)
                    if found is not None and unbound_files is not None:
                        kind, path = found
                        Thread(target=lambda: (unbound_files.save if kind == 'settingsSave' else unbound_files.load)(path),
                               daemon=True).start()
                        return
                    if library is None:
                        return
                    chosen = checked_chosen(value, library.entries(), tempfile.gettempdir())
                    if chosen is None:
                        return
                    kind, identity, paths = chosen
                    def run_chosen():
                        try:
                            if kind in ('nam', 'namFolder'):
                                from tone_preview import import_summary
                                workbench.notice(import_summary(import_files(library, paths)))
                            elif kind == 'picture':
                                library.set_icon(identity, library.add_picture(paths[0].read_bytes()))
                                paths[0].unlink(missing_ok=True)
                            elif kind == 'export':
                                workbench.notice(f'Exported to {library.export(identity, paths[0])}')
                        except (OSError, ValueError, KeyError) as error:
                            workbench.notice(f'Library: {error}')
                    Thread(target=run_chosen, daemon=True).start()
                    return
                if name == 'unsavedNote':
                    # The preset the Workbench last saw unsaved (its dot), kept for the next launch: HX Edit's undo
                    # position starts again at 0 after a restart (workbench.checked_unsaved; leftovers 2026-12-04).
                    nam_catalog.save_setting(UNSAVED, checked_unsaved(value))
                    return
                if name == 'prefs':
                    # The Workbench's own choices that outlive the page (the Levels page's target, metric, offsets):
                    # kept in settings.json, checked by workbench.prefs_after, never in the page.
                    prefs = prefs_after(nam_catalog.load_settings(), value)
                    if prefs is not None:
                        # (only the Levels choices: the unsaved note prefs() also returns is kept under UNSAVED)
                        nam_catalog.save_setting(PREFS, {'levels': prefs['levels']})
                        workbench.show_prefs(prefs)
                    return
                if name == 'clear':
                    # The Workbench's Floor slots: Clear, asked of the player on the page first (what is taken off, that
                    # Undo does not bring it back). workbench.checked_clear: only slots shown in use, none the loaded
                    # preset uses; focus_view.js clears them as HX Edit's own Clear does, and checks that again.
                    command = workbench.checked_clear(value) if workbench_on[0] and not focus_on[0] else None
                    if command and not detached.is_set():
                        script.post({'type': 'focusCommand', 'payload': command})
                    return
                if name == 'pin':
                    # A preset pinned or unpinned on the Presets view: kept in settings.json, never in the page.
                    pins = pins_after(nam_catalog.load_settings(), value)
                    if pins is not None:
                        nam_catalog.save_setting(PINS, pins)
                        workbench.show_pins(pins)
                    return
                if name == 'look':
                    # The Workbench's Floor look: the same looks and checks as Focus Mode's Change look (focus_view
                    # .look_change): a default (floorLook.assign, what the Floor shows) or this preset's own.
                    if workbench_on[0] and not focus_on[0]:
                        before = nam_catalog.load_settings()
                        changed = workbench.changed_look(value, before)
                        for key, kept in changed.items():
                            nam_catalog.save_setting(key, kept)
                        if changed:
                            mark_look(workbench, before)
                            workbench.show_look(nam_catalog.load_settings())
                            floor_refresh()
                            # (on the Floor at once with the live look; else it waits for Apply now or the close)
                            floor_live_change()
                    return
                if name == 'floor':
                    # Floor look's Art packs (the Workbench, Classic+ and Rig on stage draw it alike)
                    floor_ask(value, workbench_on[0] and not focus_on[0])
                    return
                if name == 'toolClose':
                    # The Workbench closed the frame a tool sat in (Close, Back to the chain, Esc, another tool's
                    # place): its window closes as its own Close does. (why: the view gave up waiting for it, R1)
                    if isinstance(value, dict) and value.get('why') == 'tone-not-open':
                        trace({'type': 'workbench', 'event': 'tool-not-open', 'name': 'tone'})
                    if preview is not None and preview.bounds_override is not None:
                        preview.close_window('workbench')
                    return
                if name == 'toolDock':
                    # The Workbench's TONE3000 button while its window is popped out: back into the view's frame.
                    place = workbench_panel(value)
                    if place is not None and preview is not None and preview.bounds_override is not None:
                        preview.place_over(place)
                        if preview.dock_tool():
                            workbench.set_raise(False)
                    return
                if name == 'toolFront':
                    # The chain's banner "Back to TONE3000" while the window is popped out: it comes forward.
                    if preview is not None:
                        preview.front_tool()
                    return
                if name == 'toolPlace':
                    # The Workbench was resized while a tool sits over its lower panel: the tool follows. hide: one of
                    # the page's top-bar menus is open over it (a window cannot be drawn under the page's menus, U5).
                    place = workbench_panel(value)
                    if place is not None and isinstance(value, dict) and value.get('hide') is True:
                        place = dict(place, visible=False)
                    if place is not None and preview is not None and preview.bounds_override is not None:
                        preview.place_over(place)
                    return
                if name == 'menuBar':
                    # The menu's "Show HX Edit's menu bar": kept in settings.json, the frame follows at once.
                    if isinstance(value, bool):
                        nam_catalog.save_setting(MENU_BAR, value)
                        frame_show()
                        workbench.show_options(menu_options())
                    return
                if name == 'layout':
                    # The logo menu's layout chooser (Batch 4): the page switches at once, the choice is kept in
                    # settings.json for the next launch (workbench.checked_layout). Classic is "menu" "classic" below.
                    choice = checked_layout(value)
                    if choice:
                        nam_catalog.save_setting(LAYOUT, choice)
                        workbench.show_options(menu_options())
                    return
                if name == 'scenePin':
                    # Rig on stage's pin (Reveal B11): one scene for the preset, or the picked block's; kept in settings.json
                    choice = checked_scene_pin(value)
                    if choice is not None:
                        nam_catalog.save_setting(SCENE_PIN, choice)
                        workbench.show_options(menu_options())
                    return
                if name == 'drawerWidth':
                    # The Captures drawer dragged to a new width: kept in settings.json, held to its range
                    choice = checked_drawer_width(value)
                    if choice is not None:
                        nam_catalog.save_setting(DRAWER_WIDTH, choice)
                        workbench.show_options(menu_options())
                    return
                if name == 'update':                     # (the update line's buttons and the menu's Check for updates)
                    if updates is not None:
                        updates.act(value)
                    return
                if name == 'firmware':                   # (the firmware line's buttons and the menu's Floor firmware)
                    if FLOOR_VERSION is not None and FLOOR_VERSION.act(value):
                        workbench.show_options(menu_options())
                    return
                if name == 'menu':
                    # The page's Editor | Focus switch and its Unbound menu. The tools are panels of HX Edit's own
                    # screen, which the pane would cover: the Workbench steps aside for them.
                    choice = workbench.checked_menu(value)
                    if choice == 'classic':
                        workbench_mode(False)
                    elif choice == 'focus':
                        focus_mode(True)
                    elif choice == 'checkSlots':         # (not a panel: the Workbench stays)
                        unbound_choice(choice)
                    elif choice == 'realNames':          # (a setting: the Workbench stays)
                        unbound_choice(choice)
                    elif choice:
                        workbench_mode(False)
                        unbound_choice(choice)
                elif name == 'failed':
                    workbench_mode(False, 'The Workbench could not start.', keep=False)
                elif name == 'costs':
                    # Each model's DSP as the Floor's meter measured it (workbench.py, dsp_costs.py): focus_view.js
                    # checks room with them in place of HX Edit's estimates. Taken from the driver's own record, not
                    # from the request (the page's own requests come this way too).
                    if not detached.is_set():
                        script.post({'type': 'focusCommand', 'payload': {'action': 'costs', 'costs': dict(workbench.costs.costs)}})
                else:
                    pane_request(workbench, workbench_on[0] and not focus_on[0], name, value)
            if focus is not None:
                focus.on_action = focus_action
            names_noted = [floor_names_now()]
            def settings_changed():
                # The Floor settings page again; Model Names changed there, or by a settings file put back, works on the
                # Floor at once, so HX Edit's names follow at once too
                names = floor_names_now(settings_change.values if settings_change is not None else None)
                if names is not None and names != names_noted[0]:
                    names_noted[0] = names
                    if note_floor_names(names, None if library is None else library.folder):
                        floor_refresh()
                workbench.show_options(menu_options())
                if metronome is not None:
                    metronome.show()                     # (the global beats and accent, Per Preset)
            if settings_change is not None:
                import floor_metronome
                if floor_metronome.supported(FLOOR_SETTINGS_READ):
                    # The metronome tile (metronome.js) in both panes. A change the Floor took marks the preset changed
                    # in HX Edit, so that its Save lights (settings.json "metronomeMarksPreset", on unless false)
                    def metronome_show(view):
                        for pane in floor_panes():
                            pane.show_metronome(view)
                    def metronome_mark(key):
                        if floor_metronome.marks_on(nam_catalog.load_settings()) and not detached.is_set():
                            script.post({'type': 'focusCommand', 'payload': {'action': 'markMetronome', 'key': key}})
                    metronome = floor_metronome.Metronome(settings_change, on_show=metronome_show, on_mark=metronome_mark,
                                                          trace=trace).start()
                    metronome_pane()
            if (workbench is not None and FLOOR_SETTINGS_READ is not None and FLOOR_SETTINGS_READ.table is not None
                    and isinstance(FLOOR_SETTINGS, dict) and FLOOR_SETTINGS.get('state') == 'read'):
                try:
                    import floor_unbound_files
                    unbound_files = floor_unbound_files.Files(
                        FLOOR_SETTINGS_READ, settings_change, trace=trace,
                        on_change=settings_changed)
                except Exception as error:
                    trace({'type': 'floorUnbound', 'event': 'unavailable', 'error': f'{type(error).__name__}'[:80]})
            if workbench is not None:
                workbench.on_action = workbench_action
                if updates is not None and nam_catalog.load_settings().get('updateCheck') is not False:
                    updates.check()
                workbench.show_options(menu_options())
                if settings_change is not None:
                    # (a change's steps and its end drawn on the page as they come)
                    settings_change.on_change = settings_changed
                from workbench import (LAYOUT, SCENE_PIN, DRAWER_WIDTH, checked_drawer_width, checked_scene_pin, LEVEL_COMMANDS, PINS, PREFS, UNSAVED, checked_unsaved, SESSION_PAGES, checked_chosen, checked_floor, checked_settings_chosen, checked_layout, checked_library, checked_store_remove, import_files,
                                       library_view, pinned, pins_after, prefs, prefs_after, previews_view, usage_view)
                workbench.show_pins(pinned(nam_catalog.load_settings()))
                workbench.show_prefs(prefs(nam_catalog.load_settings()))
                if memory is not None:
                    workbench.show_usage(usage_view(memory.presets()))
                    workbench.show_previews(previews_view(memory.previews(), memory.preview()))
                if preview is not None:
                    # the Workbench's own session (Levels): what it shows goes to the page; it says when it ends
                    preview.workbench_sink = workbench.show_session
                    preview.on_workbench_closed = lambda: workbench.show_session('closed', {})
                if library is not None:
                    # the NAM library for the Workbench's own view: now, and again whenever it changes
                    def library_changed():
                        try:
                            # (with what keeps it from being used, said in place of "No captures yet")
                            show_library(library_view(library, library_trouble(), library_store(live_store), shown=store_shown(), migration=migration_view(), amps=amps_view()))
                        except (OSError, ValueError) as error:
                            trace({'type': 'workbench', 'event': 'library-view-failed', 'error': str(error)})
                    library.subscribe(library_changed)
                    on_store_live.append(library_changed)
                    if lite_migration is not None:   # (its Review and Move redraw the page as they go)
                        lite_migration.changed_callback = library_changed
                    library_changed()
                workbench.show_look(nam_catalog.load_settings())
                floor_refresh()                          # (the Floor look's Art packs)
                if workbench_start:
                    # (the start-up cover, J4: HX Edit's window comes back once the Workbench's page is up, at most
                    # 8 s here; the script's own limit is 10 s)
                    covered = [True]
                    def uncover(why):
                        if covered[0] and not detached.is_set():
                            covered[0] = False
                            trace({'type': 'windowKeeper', 'event': 'cover-release', 'why': why, 'layout': layout_kept()})
                            script.post({'type': 'startCover', 'payload': {'on': False, 'why': why}})
                    # (the pane's own dark window first, J4: its page does not load while the cover is over it)
                    workbench.on_shown = lambda: uncover('pane-shown')
                    workbench.on_ready = lambda: uncover('page-ready')
                    after_resume.append(lambda: workbench_mode(True, keep=False))
                    after_resume.append(lambda: Timer(8.0, lambda: uncover('launcher-timeout')).start())
            ir_dots = [options.get('irDots') is not False]
            chain_art = [options.get('chainArt') is True]
            chain_options = {'chainLarge': options.get('chainLarge') is True, 'chainNames': options.get('chainNames') is not False,
                             'chainGlow': options.get('chainGlow') is True}
            meter = DspMeter(trace=trace, on_choice=unbound_choice, icons=exe.parent / 'res' / 'icons_models')
            meter.set_ir_dots(ir_dots[0])
            meter.set_chain_art(chain_art[0])
            meter.set_real_names(names_real())
            for name, on in chain_options.items():
                meter.set_chain_option(name, on)
            meter.set_chain_option('focusMode', False)

        def on_message(event, _data):
            if event['type'] == 'error':
                errors.append(event.get('description', 'IR import hook failed.'))
                trace({'type': 'nativeScriptError', 'description': errors[-1],
                       'stack': event.get('stack', ''), 'line': event.get('lineNumber')})
                ready.set()
                return
            payload = event.get('payload', {})
            if settings_change is not None:
                settings_change.note(payload)
            if metronome is not None:
                metronome.note(payload)
            if live_store is not None:
                live_store.note(payload)
                if payload.get('type') == 'floorStoreLive' and payload.get('event') in ('ready', 'unavailable'):
                    # (the page was drawn before this, its "Read the Floor's store" grey; nothing else drew it again on a
                    # PC whose library has few captures: a tester, 2026-12-29)
                    for step in on_store_live:
                        step()
                if (payload.get('type') == 'floorStoreLive' and payload.get('event') == 'ready' and library is not None
                        and os.environ.get('HX_UNBOUND_LIVE_SELF_CHECK') == '1'):
                    # one read-only LIST through HX Edit, compared with this start's (trace.log: self-check)
                    def checked():
                        line = live_store.self_check_result or {}
                        if workbench is not None:
                            workbench.notice(f"Live store self-check: {line.get('status')}, through HX Edit "
                                             f"{line.get('live')} of {line.get('total')}, at the start {line.get('start')}")
                    live_store.self_check(library, FLOOR_SEEN, getattr(FLOOR_STORE_SESSION, 'listed', None), checked)
            if memory:
                forgets = payload.get('type') == 'slotMemory' and payload.get('forget') is True
                before = remembered_captures(memory) if forgets else 0
                memory.receive(payload)
                # (the last remembered capture forgotten, as a slot check finds its slot empty: an emptied library is
                # no longer taken for a missing one (workbench.library_problem), so its views are drawn again)
                if forgets and before and not remembered_captures(memory) and library is not None:
                    library.changed()
                # (the Workbench's Floor slots: which presets use each slot, and our own previews in 128, as they change)
                if workbench is not None and payload.get('type') == 'presetUsage':
                    workbench.show_usage(usage_view(memory.presets()))
                if workbench is not None and payload.get('type') in ('previewOwned', 'tonePreviewState'):
                    workbench.show_previews(previews_view(memory.previews(), memory.preview()))
            if sidebar:
                sidebar.receive(payload)
            if meter:
                meter.receive(payload)
                if payload.get('type') == 'dspMeterLayout' and payload.get('visible') is True:
                    meter_seen[0] = True
                    for step in on_classic:
                        step()
            if focus:
                focus.receive(payload)
            if workbench:
                workbench.receive(payload)
                if payload.get('reason') == 'focus-view' and payload.get('stage') == 'unavailable':
                    focus_missing[0] = True
            if frame is not None and payload.get('type') == 'menuRow' and payload.get('event') in ('ready', 'unavailable'):
                # menu_row.js is in place (or its byte guard failed): only then may HX Edit's menu row be taken off
                frame.allow_menu(payload.get('event') == 'ready')
                frame_show()
                if workbench is not None:
                    workbench.show_options(menu_options())
            if frame is not None and payload.get('type') == 'focusBounds':
                # (HX Edit's window, as its script reports it with the pane's place: the frame follows what is shown)
                frame.set_window(payload.get('window'))
                frame_show()
            if host:
                host.receive(payload)
                if payload.get('type') == 'floorInventory':
                    preview.inventory_changed()
            if lite_migration is not None:
                # (a Check Floor slots asked from the migration's Review: its progress, then the Review again; after the
                # floorInventory above, which the page sends first when a check ends)
                if payload.get('type') == 'automaticSlotStatus':
                    lite_migration.slot_status(payload)
                elif (payload.get('type') == 'toneTrace' and payload.get('reason') == 'slot-check'
                        and payload.get('stage') == 'check-all-unavailable'):
                    lite_migration.slot_status({'state': 'check-all-unavailable'})
            if payload.get('type') == 'ready':
                ready.set()
            if navigation and payload.get('type') == 'presetRound':
                # (a save or a discard of the loaded preset: its look not saved yet is kept or dropped, preset_round)
                try:
                    preset_round(payload)
                except Exception as error:      # (the look only: never the session)
                    trace({'type': 'lookDraft', 'event': 'failed', 'error': str(error)[:200]})
            if navigation and payload.get('type') == 'toneTrace' and payload.get('stage') == 'preset-rename-ok':
                # (the Workbench's rename of a preset's stored copy, seen in HX Edit: the Floor's number kept under the
                # new name, note_preset_name)
                try:
                    import focus_view
                    key = f"{payload.get('setlist')}:{payload.get('number')}"
                    if note_preset_name(key, payload.get('name'), 'rename', True) and \
                            key in focus_view.preset_looks(nam_catalog.load_settings()):
                        floor_live_change()
                except Exception as error:      # (the look only: never the session)
                    trace({'type': 'presetNumbers', 'event': 'failed', 'error': str(error)[:200]})
            if navigation and payload.get('type') == 'lookFollow':
                # (HX Edit's Undo or Redo of a look mark: the draft parked, back, or dropped, follow_look)
                try:
                    follow_look(payload)
                except Exception as error:      # (the look only: never the session)
                    trace({'type': 'lookDraft', 'event': 'failed', 'error': str(error)[:200]})
            if payload.get('type') == 'versionRound':
                # (version slots at save time: what a save or a discard cleared, or kept and why, said on the page)
                trace({key: payload.get(key) for key in ('type', 'stage', 'kind', 'cleared', 'kept', 'slot', 'round', 'error')})
                if workbench is not None and payload.get('stage') == 'done' and isinstance(payload.get('text'), str) and payload['text']:
                    workbench.notice(payload['text'])
            if payload.get('type') in {'toneTrace', 'navigationBanner', 'automaticSlotStatus', 'floorInventoryPresentation',
                                       'focusBounds',
                                       'dspMeterLayout', 'windowKeeper', 'menuRow', 'menuDark', 'presetUsage', 'pickerSide', 'favoritesRemoved',
                                       'libraryConnectionGuard', 'librarySlotEvidenceResult'}:
                trace(payload)
            if payload.get('type') == 'irExportObservation' and payload.get('stage') in {'invalidated', 'discarded', 'slot-changed'}:
                # Structural diagnostics only: no capture names, paths or tokens.
                trace({'type': 'slotVerificationEvent', 'stage': payload.get('stage'),
                       'reason': payload.get('reason'), 'slot': payload.get('slot')})
            if payload.get('type') == 'floorInventory':
                trace({'type': 'floorInventory', 'epoch': payload.get('epoch'),
                       'state': payload.get('state'), 'verifiedSlots': len(payload.get('entries', []))})
            if payload.get('type') == 'sidebarWidth':
                try:
                    save_setting('sidebarWidth', int(payload['width']))
                except (OSError, TypeError, ValueError, KeyError) as error:
                    print(f'Could not save the sidebar width: {error}')
            if payload.get('type') in {'toneStart', 'toneBounds', 'toneReply', 'toneDismiss', 'toneTarget', 'toneFocus', 'toneAction'}:
                preview.receive(payload)
            if payload.get('type') in {'convert', 'validateImport', 'stageTone'}:
                try:
                    if payload['type'] == 'convert':
                        # (a Floor whose store holds its Lite captures: refused before anything is converted or added)
                        import floor_firmware
                        floor_firmware.refuse_store_import(FLOOR_SEEN, payload['files'])
                        # The Floor reference has only the original engine. A
                        # different editor's saved LT training preference must
                        # not silently alter this profile's imports.
                        files = list(payload['files']) if floor_reference else choose_and_train(payload, workspace)
                        result = {'cancelled': True} if files is None else \
                            {'files': convert_batch(files, workspace, CONVERTER)}
                        if floor_reference and files is not None:
                            validate_floor_capture_files(result['files'], floor_pedal, floor_lite16, floor_lite14)
                        for index, file in enumerate(payload['files'] if files is not None else []):
                            if file.lower().endswith('.nam'):
                                try:
                                    identity = library.add(file)
                                    if host:
                                        library.register_payload(identity, result['files'][index])
                                        host.metadata_changed()
                                except (OSError, ValueError) as error:
                                    print(f'Could not add {file} to the NAM library: {error}')
                    elif payload['type'] == 'stageTone':
                        if floor_reference:
                            validate_floor_capture_files([payload['file']], floor_pedal, floor_lite16, floor_lite14)
                        staged = stage_tone_import(payload['file'], workspace, audition=payload['audition'])
                        result = {'file': str(staged)}
                    else:
                        if floor_reference:
                            validate_floor_capture_files(payload['files'], floor_pedal, floor_lite16, floor_lite14)
                        imported = validate_import(payload['files'], payload['firstSlot'],
                                                   set(payload['occupied']), payload['namOnly'])
                        result = {'profiles': imported}
                except Exception as error:
                    result = {'error': str(error)}
                if not detached.is_set():
                    script.post({'type': 'converted', 'payload': result})

        script.on('message', on_message)
        script.load()
        if not ready.wait(5) or errors:
            raise RuntimeError(errors[0] if errors else 'HX Edit did not initialize the IR import hook.')
        if host:
            host.start()
        device.resume(pid)
        for step in after_resume:
            step()
        detached.wait()
        if preview.thread:
            preview.thread.join(timeout=2)
    except BaseException:
        try:
            device.kill(pid)
        except Exception:
            pass
        raise
    finally:
        live_stop.set()
        try:
            if host:
                host.close()
        finally:
            try:
                if sidebar:
                    sidebar.close()
                if meter:
                    meter.close()
                if focus:
                    focus.close()
                if workbench:
                    workbench.close()
            finally:
                try:
                    # (HX Edit still open: its title bar and menu row as it made them, even when a pane's close above
                    # failed; review of PR #7)
                    if frame is not None:
                        frame.restore()
                finally:
                    if preview:
                        preview.close_diagnostics()


FLOOR_READ_CAP = 6          # seconds a start-up reading of the Floor may take; a slower one is left for next time
# The start-up reading is floor_look.py status --json (hx-unbound-floor #47), run after floor_firmware.detect's own 0x4f
# question and before HX Edit takes the USB link. Not a second use of that 0x4f answer in the launcher: status asks 0x4f
# first too (one request, the manifest in its reply), falls back to the eMMC for builds whose reply has no manifest, and is
# the same reader as the close reading and Check the Floor again, so one adapter (floor_send.seen_from_status) reads every
# answer. Once HX Edit holds the link the editor cannot ask the Floor anything itself.


# One Floor job at a time in this process: the start-up work (the store queue, the reading, the look change) and the close's
# own run of them each hold FLOOR_JOB for their whole run, so two runs never talk to the Floor's USB link together (the
# send window is another process: floor_send.HANDED_OVER says it has the link). A run that cannot get it in
# FLOOR_JOB_WAIT leaves everything where it was: the queued rows stay queued and the next start runs them.
FLOOR_JOB = Lock()
FLOOR_JOB_WAIT = 5.0
# The close's Floor work is waited for this long at most (the launcher never hangs on it): the wait for the lock, HX Edit's
# release of the link (1.5 s), the store session with its lock-out wait (floor_capture_store.CLOSE_WATCHDOG + LOCK_JOIN),
# the look change (60 s), its paint (floor_send.PAINT_WAIT, 20 s) and the reading (20 s), with a little over. A job still
# running after it is left behind with the process; whatever it had not recorded stays queued.
CLOSE_BOUND = 190.0                 # (the 160 s of the work itself, plus CLICK_WAIT for a click's converter check or session)
CLICK_WAIT = 34.0                   # a click's converter check (25 s at the latest) or its session through HX Edit
                                    # (floor_store_live.LIVE_WATCHDOG: one HX Edit timeout and a second attempt fit in it)
CLICK_THREAD = 'floor-store-queue'  # floor_capture_store.queue_in_background's thread


def apply_floor_look(closing=False):
    """The Floor's jobs of the start or of the close, one at a time (FLOOR_JOB): see run_floor_jobs. A run that cannot get the
    link in FLOOR_JOB_WAIT does nothing (the queue waits for the next start). Never raises."""
    try:
        got = FLOOR_JOB.acquire(timeout=FLOOR_JOB_WAIT)
    except Exception:
        return
    if not got:
        trace({'type': 'floorLook', 'event': 'skipped', 'why': 'another Floor job has the link; the queue waits for the next start'})
        return
    try:
        run_floor_jobs(closing)
    finally:
        FLOOR_JOB.release()


def floor_close_work():
    """The close's Floor jobs (apply_floor_look(closing=True)) on a thread of their own, started; never run on the launch
    thread. The thread is a daemon: the process does not wait for it beyond close_floor_jobs's bound."""
    work = Thread(target=apply_floor_look, kwargs={'closing': True}, daemon=True, name='floor-close-work')
    work.start()
    return work


def wait_for_clicks(limit):
    """A Send / Remove clicked just before the editor closed is still converting on its own thread (queue_in_background): wait
    for it, at most `limit` seconds, so its catalog write is done before the close touches the catalog and the process cannot
    exit in the middle of it. A click that has not ended by then is left (its write is atomic and under the folder's lock)."""
    end = time.monotonic() + limit
    for thread in running_threads():
        if thread.name == CLICK_THREAD and thread.is_alive():
            thread.join(max(0.0, end - time.monotonic()))


def close_floor_jobs(bound=None):
    """Run the close's Floor jobs and wait for them at most `bound` seconds (CLOSE_BOUND): True when they finished. A click
    still converting is waited for first (CLICK_WAIT, inside the bound). Past the bound the launcher goes on and exits; the
    store session's own watchdog keeps a row queued when its time ran out, and a row it never recorded stays queued."""
    bound = CLOSE_BOUND if bound is None else bound
    started = time.monotonic()
    wait_for_clicks(min(CLICK_WAIT, bound))
    work = floor_close_work()
    work.join(max(0.0, bound - (time.monotonic() - started)))
    if work.is_alive():
        trace({'type': 'floorLook', 'event': 'close-timeout', 'why': 'the Floor jobs at the close ran out of time; queued rows stay queued'})
        return False
    return True


def run_floor_jobs(closing=False):
    """A look change made while HX Edit held the Floor's USB link goes to the Floor now, before HX Edit takes it again
    (floor_send.apply_look: only after a Send to Floor from this PC, only when the look changed; a few seconds), and the
    Floor is read for Floor look's Art packs (floor_send.read_floor, kept in floor-seen.json). Never stops a launch.
    closing: HX Edit Unbound is closing and HX Edit has let the link go, so a change made in Floor look reaches the Floor
    without a click, and the reading after it is what the next start shows first; not when Send to Floor, Apply now or
    Check the Floor again handed the link to the send window.
    The Floor's capture store goes first, at the start and at the close (run_launch_store_session: only when something is
    queued for it, so an empty queue opens no link; bounded as a whole, never raises). It uses the same USB link as the
    tools after it, so it finishes before they start. At the close it follows the same rules as they do (not when a send
    window took the link, after HX Edit let it go). When the watchdog cut its worker off, the close waits for the worker (its
    lock goes out, it closes its link); only a worker that is still running after that (it may still hold the link) leaves
    the tools after it for the next start, which runs them all again."""
    try:
        import floor_send
        if closing and (floor_send.HANDED_OVER or floor_send.window_work()):
            return
        if closing:
            time.sleep(1.5)                         # (HX Edit's process lets the USB interface go as it ends)
            report = run_launch_store_session(FLOOR_SEEN, closing=True)     # (before the look and the read: one link at a time)
            if report is not None and report.worker_alive:
                trace({'type': 'floorLook', 'event': 'skipped', 'why': 'the store session was cut off'})
                return
        else:
            run_launch_store_session(FLOOR_SEEN)    # (before the Floor read below: one link at a time)
        from floor_memory import FloorMemory
        from nam_library import Library
        library = Library()
        if not closing:
            read_floor(floor_send, library, FLOOR_READ_CAP)
        # (at the close a look that went to RAM is painted too: nothing else redraws Focus View, so a draft the live
        # look showed stayed on the Floor's screen after the saved look went back, E#71)
        event = floor_send.apply_look(library, FloorMemory(library.folder), timeout=60, paint=closing)
        if event is not None:
            trace({'type': 'floorLook', 'event': event.get('event'), 'ram': event.get('ram'),
                   'painted': event.get('painted'), 'message': event.get('message')})
        if closing:
            read_floor(floor_send, library, 20)
    except Exception as error:                  # a convenience: the launch goes on without it
        trace({'type': 'floorLook', 'event': 'failed', 'error': str(error)})


def read_floor(floor_send, library, cap):
    """What the Floor holds, for Art packs (only where the Floor tools can read it; a slow Floor keeps the last one)."""
    seen = floor_send.read_floor(library.folder, timeout=cap)
    trace({'type': 'floorLook', 'event': 'read', 'ok': None if seen is None else seen.get('ok'),
           'why': None if seen is None else seen.get('why')})


def drop_look_draft(why):
    """A preset's look not saved yet (focus_view.DRAFT_KEY) never outlives the session that made it: at the close HX Edit
    has let the preset go unsaved (a discard), and at the start one left by a crash is not mistaken for saved."""
    try:
        import focus_view
        import nam_catalog
        settings = nam_catalog.load_settings()
        if focus_view.look_draft(settings) is not None:
            nam_catalog.save_setting(focus_view.DRAFT_KEY, None)
            trace({'type': 'lookDraft', 'event': 'dropped', 'round': why})
        if focus_view.look_draft(settings, focus_view.PARKED_KEY) is not None:     # (one parked by HX Edit's Undo)
            nam_catalog.save_setting(focus_view.PARKED_KEY, None)
            trace({'type': 'lookDraft', 'event': 'unparked', 'round': why})
    except Exception as error:                  # (a convenience: never a failed launch)
        trace({'type': 'lookDraft', 'event': 'failed', 'error': str(error)[:200]})


def start_gear(floor_reference):
    """What HX Edit shows of the gear at this start (gear_follow): with a Floor, its names and pictures as the last
    reading for this library says them (floor_send.gear_shown), else Show gear as. None when it can't be worked out:
    the copy is then made from Show gear as alone, as before."""
    try:
        import floor_send
        import nam_catalog
        return floor_send.gear_shown(nam_catalog.load_settings(), floor=floor_reference)
    except Exception as error:                  # (a convenience: never a failed launch)
        trace({'type': 'gear', 'event': 'follow-failed', 'error': str(error)[:200]})
        return None


def gear_pictures(shown):
    """The real-gear pictures for the copy, or None for the 3D renders."""
    import floor_send
    import nam_catalog
    if shown is None:
        return nam_catalog.real_gear_art(nam_catalog.load_settings())
    return floor_send.shown_folder(shown['pictures'], nam_catalog.load_settings())


def name_gear(resources, shown):
    """The copy's model names as shown (nam_catalog.name_copy). Returns what the copy shows (SHOWN), or None."""
    import nam_catalog
    nam_catalog.name_copy(resources, nam_catalog.real_names_on() if shown is None else shown['names'] == 'real')
    if shown is None:
        return None
    trace({'type': 'gear', 'event': 'shown', 'names': shown['names'], 'pictures': shown['pictures'],
           'follows': shown.get('follows'), 'waiting': [w['what'] for w in shown.get('waiting') or []],
           'missing': shown.get('missing')})
    return dict(shown)


def floor_start_work():
    """The Floor's capture store queue, then the start-up reading and look change, on their own thread while the launcher
    prepares HX Edit's copy, so nobody waits for them (joined before HX Edit starts: it takes the Floor's link)."""
    work = Thread(target=apply_floor_look, daemon=True)
    work.start()
    return work


def start_updates(on_change):
    """An installed editor's update line (app_update.Updates), kept in UPDATES for the close; None in a clone."""
    global UPDATES
    if INSTALLED is None:
        return None
    import app_update
    import floor_send
    app_update.drop_setups(INSTALLED['version'])
    UPDATES = app_update.Updates(INSTALLED, on_change, floor_send.close_hx_edit, trace=trace)
    return UPDATES


def prepared_workspace():
    """Where this launch's HX Edit copy is prepared: a new temporary folder under build/, or with HX_EDIT_COPY_DIR set
    (test launches) that one fixed folder, emptied first. A fixed folder keeps HX Edit's path the same from launch to
    launch, so a screen-control grant (computer use) given for one test launch still holds for the next."""
    fixed = os.environ.get('HX_EDIT_COPY_DIR')
    if not fixed:
        (ROOT / 'build').mkdir(exist_ok=True)
        return tempfile.TemporaryDirectory(prefix='nam-', dir=ROOT / 'build', ignore_cleanup_errors=True)
    import contextlib
    import shutil

    @contextlib.contextmanager
    def fixed_folder(path):
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
        yield str(path)

    return fixed_folder(Path(fixed).resolve())


def main():
    global FLOOR_SEEN, FLOOR_VERSION, FLOOR_SETTINGS, FLOOR_SETTINGS_READ, FLOOR_SETTINGS_KEEP, SHOWN, SIM_STORE, INSTALLED
    if not claim_launch():
        # A second start while one is running or still starting: show that one instead of starting another.
        show_running_editor()
        return
    # An installed editor (app_install): its first start's window, and the versions two updates back are deleted.
    import app_install
    app_install.trust_as_windows_does()         # (before anything downloads)
    INSTALLED = app_install.installed()
    if INSTALLED is not None:
        import first_start
        if first_start.needed(INSTALLED) and not first_start.run(INSTALLED):
            return
        dropped = app_install.drop_old_versions(INSTALLED)
        trace({'type': 'startup', 'event': 'installed', 'version': INSTALLED['version'], 'dropped': dropped})
        gone = app_install.missing_parts(INSTALLED)
        if gone is not None:                    # (an antivirus took one of the windows' own programs)
            words, starts = gone
            trace({'type': 'startup', 'event': 'parts-missing', 'starts': starts, 'said': words})
            message(words, 0x30 if starts else 0x10)     # MB_ICONWARNING, MB_ICONERROR
            if not starts:
                return
    drop_look_draft('start')                    # (left by a session that ended without its close: not saved)
    import frida
    from nam_catalog import prepare_copy
    from nam_inventory import HX_NAM_DEVICES, scan_profiles
    from floor_reference import require_plain_catalog, startup_profiles

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lt-nam', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--hx-nam', choices=HX_NAM_DEVICES, help='Confirm the device runs NAM A2 Lite on preset ID 555.')
    parser.add_argument('--floor-reference', action='store_true',
                        help='Original Floor A2 Lite profile: native editor USB only and preview slot 128 reserved.')
    parser.add_argument('--tone-window', choices=('embedded', 'floating'), default='embedded',
                        help='TONE3000 browser presentation; floating leaves the native controls visible.')
    parser.add_argument('--navigation', action='store_true',
                        help='Experimental Floor header browser and verified native slot discovery.')
    parser.add_argument('--nam-category', action='store_true',
                        help='NAM Amp / Amp + cab / Pedal / Other categories in the block selector and the 3D gear '
                             'pictures (on with --navigation; kept so older commands still run).')
    parser.add_argument('--no-nam-category', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--unbound', action='store_true',
                        help='Everything on for a Floor with HX Unbound firmware: the same as --floor-reference '
                             '--navigation --nam-category (start.ps1 uses it).')
    args = parser.parse_args()
    # One launch with everything on (install check 2026-11-25: the documented --floor-reference --navigation left out
    # the NAM categories and the 3D gear set, so the Workbench showed HX Edit's own icons).
    if args.unbound:
        args.floor_reference = args.navigation = True
    if args.navigation and not args.no_nam_category:
        args.nam_category = True

    # The link bridge's proxy WinUSB.dll, for test launches only (link_proxy: refused unless HX_EDIT_COPY_DIR and the
    # DLL's expected SHA-256 are set too); checked first, so a refused setting stops the launch before anything happens.
    # The everyday switch, settings.json "linkBridge" (off unless true): this editor's own pinned link-bridge/WinUSB.dll
    # goes into this launch's copy, so the Floor tools can share HX Edit's link (docs/LINK_SHARING.md). Without the
    # right file the launch goes on as always, with no proxy; the test setting above wins when both are there.
    import link_proxy
    proxy, proxy_by, proxy_skipped = link_proxy.requested(), 'test', None
    if proxy is None:
        from nam_catalog import load_settings
        proxy, proxy_skipped = link_proxy.from_setting(load_settings())
        proxy_by = 'setting'
    if args.navigation and not args.floor_reference:
        parser.error('--navigation requires --floor-reference')
    if args.nam_category and not args.navigation:
        parser.error('--nam-category requires --navigation')

    if args.floor_reference:
        from nam_catalog import nam_layers, nam_pedal
        require_plain_catalog(layers=nam_layers(), pedal=nam_pedal())
        if args.hx_nam:
            parser.error('--floor-reference and --hx-nam are mutually exclusive')

    device = frida.get_local_device()
    if any(p.name.lower() in {'hx edit.exe', 'hx edit nam.exe'} for p in device.enumerate_processes()):
        raise RuntimeError('Close the open HX Edit window, then start HX Edit Unbound again.')
    # (no HX Edit runs, so no proxy has its log open: the log is tidied now and after HX Edit closes, link_proxy.tidy_log)
    tidied = link_proxy.tidy_log()
    if tidied:
        trace(tidied)
    if not CONVERTER.is_file():
        raise FileNotFoundError('Keep the helix-lt-nam checkout next to this editor\'s folder for the built-in converter.')

    profiles, scan_error = startup_profiles(floor_reference=args.floor_reference,
        scan=scan_profiles, converter_directory=CONVERTER.parent, hx_nam=args.hx_nam)

    firmware = 'plain' if args.hx_nam or args.floor_reference else ask_firmware()
    (ROOT / 'build').mkdir(exist_ok=True)
    with prepared_workspace() as workspace:
        floor = None
        if args.floor_reference:
            import floor_firmware
            floor = floor_firmware.profile()
            # Ask the Floor itself (editor command 0x4f); without an answer, a profile set by hand, its last answer,
            # else the basic NAM firmware (floor_firmware.detect). "floorFirmwareAsk": false skips asking.
            # (kept for run_editor: what the Floor runs, where it came from for trace.log, and the Workbench's notice when
            # it did not answer; it was never set before v0.7.2, so run_editor always fell back to the copy's record)
            # (and on the same channel, right after a 0x4f answer, the read-only settings request for the Workbench's
            # Floor settings page: floor_settings.Reading, its own time limit; kept in memory for this launch only)
            settings_read = None
            try:
                import floor_settings
                settings_read = floor_settings.Reading()
            except Exception as error:
                trace({'type': 'floorSettings', 'event': 'unavailable', 'error': f'{type(error).__name__}: {error}'[:200]})
            import floor_version
            FLOOR_VERSION = floor_version.Check()
            FLOOR_SEEN = floor = floor_firmware.detect(CONVERTER.parent, then=settings_read.take if settings_read else None,
                                                       said=FLOOR_VERSION.said)
            trace({'type': 'startup', 'event': 'floor-firmware', 'state': FLOOR_VERSION.settle(floor)})
            SIM_STORE = dev_sim_store()
            if SIM_STORE is not None:          # (developer only: a Floor with the version region, simulated)
                FLOOR_SEEN = floor = SIM_STORE.firmware(floor)
            FLOOR_SETTINGS = floor_settings_view(settings_read)
            FLOOR_SETTINGS_READ = settings_read
            snapshot_edits_follow(FLOOR_SETTINGS)
            # (the names it shows now, should the reading for Art packs below not reach it: they can change without a flash)
            note_floor_names(floor_names_now())
            # (the kept copy after a firmware install: read and kept only with changing on and a page read; floor_settings_keep)
            FLOOR_SETTINGS_KEEP = floor_settings_kept()
            print(f'Floor firmware: {floor.describe()} ({floor.source})')
            import focus_view                  # (a Lite-store Floor: no IR slot on a Lite block from the start; its LIST comes later)
            focus_view.set_store_captures(floor_firmware.lite_store(floor), pedal=floor_firmware.pedal_store(floor))
            # (the store's LIST for the look, until HX Edit's live one is in place: this launch's start session's, read
            # before the start's look is written; none read yet: a look clears no number it has not heard about)
            import floor_store
            floor_store.set_store_list(lambda: getattr(FLOOR_STORE_SESSION, 'listed', None))
            # (after that question, which uses the same link: the capture store's queue, then the Floor read for Art packs
            # and a waiting look change, one after the other on this thread, so nobody waits for them and only one of
            # them holds the Floor's link at a time; apply_floor_look)
            floor_work = floor_start_work()
        exe = prepare_copy(workspace, scan_error, hx_nam=args.hx_nam, floor=floor, names=False)
        if proxy:
            placed = link_proxy.place(exe.parent, proxy)
            print(f'Link bridge proxy ({"test launch" if proxy_by == "test" else "Share the Floor link"}): {placed} ({proxy[1]})')
            trace(link_proxy.describe(placed, proxy[1], by=proxy_by))
        else:
            link_proxy.check_clean(exe.parent)
            if proxy_skipped:
                trace({'type': 'startup', 'event': 'winusb-proxy-skipped', 'why': proxy_skipped})
        if args.navigation:
            from nav_resources import patch_navigation_resources, patch_library_navigation
            patch_navigation_resources(exe.parent)
            patch_library_navigation(exe.parent)
        # Look sync (gear_follow, docs/LIVE_LOOK.md): HX Edit shows gear the way the Floor has it, its names from its
        # firmware and its pictures from its manifest, as the last reading for this library says (floor-seen.json); the
        # library's Show gear as where the Floor's side is not known. The pictures go in now, from the last reading, and
        # again only if this start's reading (on its own thread) says otherwise; the names once it is in (a quick rename).
        shown = start_gear(args.floor_reference)
        if args.nam_category:
            from nam_catalog import choose_model_art, load_settings, patch_model_art, patch_nam_category
            patch_nam_category(exe.parent / 'res')
            # "Chain pictures" (Classic's chooser, Reveal B12): HX Edit's own icons unless "3D gear" was chosen
            # (settings.json "chainModelArt": true). HX Edit's block list and grid show the same set: it reads them from
            # its own picture files, so the chosen set goes into this launch's copy (both are kept there,
            # patch_model_art); a choice made while HX Edit runs changes the signal chain at once and the block list at
            # the next start. The Workbench and Focus Mode keep the 3D set either way (icons_models_3d). With real-gear
            # pictures shown (start_gear) and their pack on this PC, they stand in for the renders they have, made at HX
            # Edit's sizes in this copy only.
            patch_model_art(exe.parent / 'res', gear_pictures(shown))
            choose_model_art(exe.parent / 'res', load_settings().get('chainModelArt') is True)
        if args.floor_reference:
            floor_work.join()                       # (the read is capped; a look change takes seconds)
            fresh = start_gear(True)
            if args.nam_category and fresh is not None and shown is not None and fresh['pictures'] != shown['pictures']:
                patch_model_art(exe.parent / 'res', gear_pictures(fresh))
                choose_model_art(exe.parent / 'res', load_settings().get('chainModelArt') is True)
            shown = fresh if fresh is not None else shown
        SHOWN = name_gear(exe.parent / 'res', shown)
        run_editor(exe, workspace, device, profiles, firmware, floor_reference=args.floor_reference,
                   tone_window=args.tone_window, navigation=args.navigation)
    tidied = link_proxy.tidy_log()          # (the proxy's log, as at the start: HX Edit has closed)
    if tidied:
        trace(tidied)
    # (HX Edit closed: a preset left unsaved is a discard. The close's look then puts the saved look back on the Floor's
    # screen when the live look had put a draft there: floor_send.note_draft)
    drop_look_draft('close')
    if args.floor_reference:
        close_floor_jobs()
    if UPDATES is not None:                     # (an update the player asked for: its setup file, now that all is done)
        UPDATES.run_setup()


if __name__ == '__main__':
    try:
        main()
    except ModuleNotFoundError as error:
        message(f'{error}\n\nInstall the launcher dependencies with: python -m pip install frida msgpack', 0x10)
    except Exception as error:
        message(error, 0x10)
