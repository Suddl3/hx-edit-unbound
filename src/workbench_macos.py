"""The Workbench and Focus Mode on the Mac (slice 3-5, docs/MAC-PLAN.md).

The shared drivers (focus_view.FocusView, workbench.WorkbenchView) run as they are on Windows. Where Windows starts
FocusView.exe (focus_view.cs, a WebView2 window over HX Edit's), the Mac's pane is a WKWebView inside HX Edit's own
process (pane_host_macos.m), reached through the script (pane_macos.js): MacPaneProcess stands in for the process,
handed to the drivers as their process_factory. MacLayouts is the Mac launcher's share of what the Windows launcher
does for the panes: which one is shown, what the pages ask of HX Edit, the layout kept. Mac-only."""

import json
from pathlib import Path
from queue import Queue
import re
import subprocess
import tempfile
from threading import Event, Lock, Thread, Timer
import time
import uuid

import focus_view
import workbench

# (the drivers' exe: given, so focus_view.prepare_focus never builds FocusView.exe; never run)
PANE_EXE = Path('mac-pane')
# The pages the panes show, by the kind of pane pane_host_macos.m gives each (one of each at a time).
PAGES = {'workbench.html': 'workbench', 'focus_view.html': 'focus'}
PAGE_ADDRESS = re.compile(r'^https://app\.focus\.example/(workbench\.html|focus_view\.html)$')
# WebView2's virtual hosts (focus_view.HOSTS) are https; the Mac pane serves the same names on its own scheme.
HTTPS_HOST = re.compile(r'https://([a-z]+)\.focus\.example/')
NOT_HERE = 'Not on this Mac yet.'
# The library page's capture store actions (floor_store_macos.STORE_ACTIONS, slice 8-4)
STORE_ACTIONS = ('storeSend', 'storeRemove', 'storeList', 'storeRemoveNumber')
# settings.json, once a start has seen it: Save keeps a preset's look on this Mac (drop_look_draft)
DRAFTS_KEPT = 'macLookDraftsKept'


def drop_look_draft(why, trace, load_settings=None, save_setting=None):
    """The .pyw's drop_look_draft: a preset's look not saved yet never outlives the session that made it (why: 'close',
    or 'start' for one a crash left). Mac builds before this one never saw a save, so the draft they left is what the
    player last chose for that preset: kept as its saved look at the first start, once."""
    try:
        if load_settings is None or save_setting is None:
            import nam_catalog
            load_settings, save_setting = nam_catalog.load_settings, nam_catalog.save_setting
        settings = load_settings()
        draft = focus_view.look_draft(settings)
        first = why == 'start' and settings.get(DRAFTS_KEPT) is not True
        if draft is not None:
            changed = focus_view.draft_saved(settings, draft[0]) if first else {focus_view.DRAFT_KEY: None}
            for key, kept in changed.items():
                save_setting(key, kept)
            trace({'type': 'lookDraft', 'event': 'saved' if first else 'dropped', 'round': why, 'key': draft[0]})
        if focus_view.look_draft(settings, focus_view.PARKED_KEY) is not None:     # (one parked by HX Edit's Undo)
            save_setting(focus_view.PARKED_KEY, None)
            trace({'type': 'lookDraft', 'event': 'unparked', 'round': why})
        if first:
            save_setting(DRAFTS_KEPT, True)
    except Exception as error:                  # (a convenience: never a failed launch)
        trace({'type': 'lookDraft', 'event': 'failed', 'error': str(error)[:200]})


def mac_address(text):
    """The text with every https://<name>.focus.example/ as the Mac pane serves it: hxpane://<name>.focus.example/."""
    return HTTPS_HOST.sub(r'hxpane://\1.focus.example/', text)



# The chain pictures' size choices (slice 4-15b), as Windows' first launch has them: large, with block names, no glow.
CHAIN_CHOICES = ('chainLarge', 'chainNames', 'chainGlow')


def chain_choices(settings):
    """{chainLarge, chainNames, chainGlow} from settings.json (the .pyw's own defaults)."""
    return {'chainLarge': settings.get('chainLarge') is not False, 'chainNames': settings.get('chainNames') is not False,
            'chainGlow': settings.get('chainGlow') is True}

class MacPaneProcess:
    """One pane as FocusView sees its process: lines in ("P <json>" for the page, "C <json>" for the pane), JSON lines
    out ({type: ready | shown | action | error}), poll / wait / kill. Each line in is a command to pane_host_macos.m
    under this pane's session; the pane's events for that session come back as lines out."""

    def __init__(self, panes, kind, session):
        self.panes, self.kind, self.session = panes, kind, session
        self.stdin = self.stdout = self
        self._lines = Queue()
        self._lock = Lock()
        self.closed = False
        # The window's backing scale as the pane host last said it with an action (slice 3-6): the page measures a
        # tool's frame in device pixels (workbench.html frameRect), HX Edit's places are points.
        self.scale = 1

    def _command(self, kind, **fields):
        self.panes.post({'pane': self.kind, 'type': kind, 'session': self.session, **fields})

    # -- in (FocusView._write) ------------------------------------------------------------------------------------
    def write(self, line):
        if self.closed:
            raise OSError('The pane has closed.')
        line = line.rstrip('\n')
        if len(line) < 3 or line[1] != ' ':
            return
        kind, body = line[0], line[2:]
        if kind == 'P':
            try:
                message = json.loads(mac_address(body))
            except ValueError:
                return
            self._command('post', message=message)
        elif kind == 'C':
            try:
                value = json.loads(body)
            except ValueError:
                return
            if not isinstance(value, dict):
                return
            if value.get('close') is True:
                self.close()
                return
            place = {}
            if all(isinstance(value.get(key), (int, float)) and not isinstance(value.get(key), bool) for key in 'xywh'):
                place = {key: int(value[key]) for key in 'xywh'}
            # ("raise" has no Mac meaning: the pane is above HX Edit's layers by zPosition, always)
            self._command('bounds', visible=value.get('visible') is True, **place)

    def flush(self):
        pass

    # -- out (FocusView._read) -------------------------------------------------------------------------------------
    def __iter__(self):
        return iter(self._lines.get, None)

    def event(self, event):
        """An event of this pane's session from pane_host_macos.m."""
        kind = event.get('type')
        if kind in ('ready', 'shown'):
            line = {'type': kind}
        elif kind == 'action' and isinstance(event.get('name'), str):
            scale = event.get('scale')
            if isinstance(scale, (int, float)) and not isinstance(scale, bool) and 1 <= scale <= 4:
                self.scale = scale
            line = {'type': 'action', 'name': event['name'], 'value': event.get('value')}
        elif kind == 'error':
            line = {'type': 'error', 'text': str(event.get('value') or 'The pane failed.')}
        else:
            return
        self._lines.put(json.dumps(line) + '\n')
        if kind == 'error':                  # (as focus_view.cs: an error, then the pane is gone)
            self.close()

    # -- the process -----------------------------------------------------------------------------------------------
    def close(self):
        with self._lock:
            if self.closed:
                return
            self.closed = True
        self._command('close')
        self.panes.forget(self.session)
        self._lines.put(None)

    def poll(self):
        return 0 if self.closed else None

    def wait(self, timeout=None):
        self.close()
        return 0

    def kill(self):
        self.close()


class MacPanes:
    """The process_factory for the drivers, and the router of the panes' events to their stand-ins.
    post(command): one command for pane_host_macos.m (the launcher posts it to the script as 'paneCommand')."""

    def __init__(self, post):
        self.post = post
        self._open = {}
        self._next = 0
        self._lock = Lock()

    def factory(self, command, **_options):
        """FocusView's process_factory: the command is focus_view.pane_command's (exe, parent, profile, page,
        host=folder...); only the page and the folders matter here."""
        command = [str(part) for part in command]
        found = PAGE_ADDRESS.match(command[3]) if len(command) > 3 else None
        if not found:
            raise OSError('Not a page of the Mac panes.')
        hosts = {}
        for part in command[4:]:
            name, _, folder = part.partition('=')
            if name and folder:
                hosts[name] = folder
        with self._lock:
            self._next += 1
            process = MacPaneProcess(self, PAGES[found.group(1)], self._next)
            self._open[process.session] = process
        self.post({'pane': process.kind, 'type': 'open', 'session': process.session,
                   'page': mac_address(command[3]), 'hosts': hosts, 'bounds': {'visible': False}})
        return process

    def receive(self, event):
        """An event from pane_host_macos.m ({session, type, ...}). True when one of the open panes had it."""
        if not isinstance(event, dict):
            return False
        with self._lock:
            process = self._open.get(event.get('session'))
        if process is None:
            return False
        process.event(event)
        return True

    def forget(self, session):
        with self._lock:
            self._open.pop(session, None)


# What the pages ask of HX Edit, each checked by the driver's own check before it is posted (the Windows launcher's
# pane_request).
CHECKS = {'set': 'checked_set', 'snapshot': 'checked_snapshot', 'preset': 'checked_preset', 'model': 'checked_model',
          'capture': 'checked_capture', 'version': 'checked_version', 'snapJob': 'checked_snap_job', 'add': 'checked_add', 'remove': 'checked_remove', 'move': 'checked_move',
          'moveSplit': 'checked_split', 'route': 'checked_route', 'assign': 'checked_assign',
          'endpoint': 'checked_endpoint', 'snapValue': 'checked_snap_value', 'splitType': 'checked_split_type',
          'ir': 'checked_ir', 'rename': 'checked_rename', 'snapColor': 'checked_snapshot_color',
          'setlist': 'checked_look', 'cabB': 'checked_cab_b', 'cabTab': 'checked_cab_tab'}
# Asked on the page, not on the Mac yet (each says so): the tools but TONE3000 (slice 3-6), the menu bar's own choice.
# (Setlists: slice 3-7b, checked as on Windows. A preset load by Program Change: slice 4-2. Floor look's own choices and
# its file left in slice 4-8b1: _look, _look_save. The library's file dialogs ("choose") and the Floor slots' Clear left
# in slice 4-9. Save and HX Edit's File > Export Preset / Setlist ("export") left in slice 4-10: _editor_menu)
NOT_ON_MAC = {'tool', 'menuBar'}
# Save and Export (slice 4-10): the page's asks and the HX Edit File menu item each names (pane_host_macos.m
# hx_editor_menu finds the item by these titles: HX Edit 3.82 Mac's MainMenu.nib and Floor run s68, MAC-PLAN.md). As
# focus_view.cs: "save" is its Ctrl+S (File > Save Preset), "export" only its Exports table's two.
EDITOR_MENU = {'save': 'Save Preset', 'preset': 'Export Preset...', 'setlist': 'Export Setlist...'}
EXPORTS = ('preset', 'setlist')
# The page's own bookkeeping of what the Mac does not have: left quietly. ("toolFront": the banner's "Back to
# TONE3000" for a popped-out window; the Mac's TONE3000 pane does not pop out. "floor" left it in slice 4-8a: Art packs'
# state is read on the Mac, see _floor. "chosen": Windows' pane process says it; on the Mac only the script's own panel
# names paths, slice 4-9's receive "chosen")
QUIET = {'unsavedNote', 'toolFront', 'chosen'}
# A capture's picture (slice 4-9): the library keeps PNGs of at most this many pixels a side (focus_view.cs Choose)
PICTURE_SIDE = 256
# Send to Floor / Apply now / Check the Floor again (slice 4-8b2): HX Edit is asked to quit this long after the send
# window started (floor_send.FloorActions' close_after on Windows), from inside (the script's editorQuit)
QUIT_AFTER = 1.5
# The send window to the front (asked 2026-12-12): HX Edit, the active app, hands activation to the window's process
# once it is an app (Tk up: 0.4 s warm, 2.6 s cold on this Mac); its Quit waits for that answer, at most this long after
# the window started (the host itself gives up after 5 s)
FORWARD_WAIT = 5.5
# The tools that open over the Workbench's lower panel on the Mac (slice 3-6): TONE3000 only.
TOOLS = {'tone'}
# The tray's TONE3000 block choice (the Windows launcher's check)
BLOCK_ID = re.compile(r'block\d{1,2}')


def _whole(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def tray_action(value):
    """The Workbench tray's request as TonePreview.tone_action takes it (the Windows launcher's 'tray' checks), or None.
    TonePreview checks its shape again."""
    if not isinstance(value, dict):
        return None
    do, trial, slot = value.get('do'), value.get('trial'), value.get('slot')
    if do == 'end':
        return 'end'
    if do in ('preview', 'retry', 'source'):
        return {'preview': 'auditionSelected', 'retry': 'retry', 'source': 'source'}[do]
    if do == 'replace' and _whole(slot, 1, 128):
        return f'replace:{slot}'
    if do == 'profile' and _whole(value.get('id'), 1, 10 ** 12 - 1):
        return f"model:{value['id']}"
    if (do == 'target' and value.get('dsp') in (0, 1) and not isinstance(value.get('dsp'), bool)
            and isinstance(value.get('id'), str) and BLOCK_ID.fullmatch(value['id'])):
        return f"target:{value['dsp']}:{value['id']}"
    if _whole(trial, -2 ** 63, 2 ** 63):
        if do == 'keep':
            return f'keep:{trial}'
        if do == 'save' and _whole(slot, 1, 127):
            return f'save:{trial}:{slot}'
    return None



def picture_png(source, folder, side=PICTURE_SIDE):
    """A capture's picture as the library keeps it (slice 4-9; focus_view.cs Choose): the image made a PNG of at most side
    pixels a side, high-quality, in folder as workbench-picture-<hex>.png (workbench.checked_chosen's name). The path."""
    from PIL import Image
    made = Path(folder) / f'workbench-picture-{uuid.uuid4().hex}.png'
    with Image.open(source) as image:
        image.load()
        scale = min(1.0, side / max(image.size))
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        small = image.convert('RGBA') if image.mode not in ('RGB', 'RGBA') else image
        if size != small.size:
            small = small.resize(size, Image.Resampling.BICUBIC)
        small.save(made, 'PNG')
    return made


class MacLayouts:
    """Which pane is shown (the Unbound menu, the pages' own menu) and what the pages ask, for the Mac.
    post(kind, payload): a message to the script."""

    def __init__(self, post, workbench_view, focus=None, *, trace, load_settings, save_setting, timer=Timer,
                 load_preset=None, sleep=time.sleep, run_apart=None, open_page=None, relaunch=None):
        self.post, self.workbench, self.focus = post, workbench_view, focus
        self.trace, self.load_settings, self.save_setting, self.timer = trace, load_settings, save_setting, timer
        # A preset load by Program Change (slice 4-2): midi_macos.load_preset unless given; run on its own thread
        self.load_preset, self.sleep = load_preset, sleep
        self.run_apart = run_apart or (lambda run: Thread(target=run, daemon=True).start())
        # A capture's TONE3000 page in the player's browser (slice 4-7; the .pyw's os.startfile)
        self.open_page = open_page or (lambda url: subprocess.run(['/usr/bin/open', url], check=False))
        # The NAM library on this Mac (slice 4-7, attach_library), or None; library_view: what the page draws of it
        self.library = None
        self.library_view = self._library_view
        self.workbench_on = self.focus_on = False
        self._cover = None              # the start-up cover (slice 3-7c): None, armed, shown, off
        self.panes = None
        self._ring = None
        self._look_loaded = None     # (look sync: the preset loaded, "<setlist>:<preset>", as the rounds said it)
        # TONE3000 (tone_preview.TonePreview), handed in by the launcher once it exists (attach_preview): its window
        # over the Workbench's lower panel, the tray (slice 3-6)
        self.preview = None
        # The page's one line when the Floor did not say which firmware it runs this launch (slice 4-1,
        # workbench.firmware_notice), or None
        self.firmware_note = None
        # Floor look's Art packs (slices 4-8a, 4-8b1, 4-8b2): floor_send.FloorActions for the library, made when a page
        # first asks; _floor: (library, its actions, what they last said). relaunch: what the send window runs to open
        # the app again (floor_tools_macos.relaunch_command; [] opens nothing). close_after None: HX Edit is closed from
        # inside it here (_hand_over), not by Windows' WM_CLOSE.
        self.relaunch = [] if relaunch is None else list(relaunch)
        self.floor_actions = lambda library, say, post: __import__('floor_send').FloorActions(
            library, say=say, post=post, relaunch=self.relaunch, close_after=None)
        self._floor = None
        # The Classic DSP meter (slice 4-17, classic_meter_macos.ClassicMeter.set_classic): told whenever what HX Edit's
        # window shows may have changed, or None
        self.on_classic = None
        # The send window to the front: the process id asked for, and set once HX Edit answered (or none was asked)
        self._forward_pid = None
        self._forwarded = Event()
        self._forwarded.set()
        # The Floor settings page (slice 8-2, floor_settings_macos.FloorSettingsMac), handed in by the launcher, or None:
        # its page in the options, the page's floorSetting / floorSettingsBack to it
        self.floor_settings = None
        # The Floor's capture store (slice 8-4, floor_store_macos.FloorStoreMac), handed in by the launcher, or None: its
        # state on the library page, and the page's Send / Remove capture to Floor and the Floor view's store actions
        self.store = None
        # The Lite migration (lite_migration_ui.LiteMigration, the .pyw's lite_migration), or None: on a Floor whose store
        # holds its Lite captures, those still in User IR slots, said on the library page and moved on Review and Move
        self.migration = None

    def classic_shown(self):
        """Whether Classic is what HX Edit's window shows: no Workbench, no Focus Mode, no start-up cover; before
        start() has run, only when the Workbench is not the layout kept (it would cover the window)."""
        if self.workbench_on or self.focus_on or self._cover in ('armed', 'shown'):
            return False
        return self._cover is not None or not workbench.setting_on(self.load_settings())

    def _classic_said(self):
        if self.on_classic is not None:
            self.on_classic(self.classic_shown())

    def attach_preview(self, preview):
        """The launcher's TonePreview: what its session shows while it sits in the Workbench goes to the page (the
        Windows launcher's workbench_sink = show_session)."""
        self.preview = preview
        preview.workbench_sink = self.workbench.show_session
        # (slice 4-7: the page hears its session end, as the .pyw's on_workbench_closed)
        preview.on_workbench_closed = lambda: self.workbench.show_session('closed', {})
        self.workbench.show_options(self.options())     # (slice 4-5b: its Levels button, when Level is on)
        self._checked()                                 # (and the Unbound menu's Level presets…)

    def attach_library(self, library):
        """The Floor host's NAM library (slice 4-7): drawn on the page now and again whenever it changes, with what
        keeps it from being used said in place of "No captures yet"; with the pins and the Levels page's choices kept."""
        self.library = library
        if self.store is not None:
            self.store.migrate_amps(library)         # (slice 9-4: before the first view)
        settings = self.load_settings()
        self.workbench.show_pins(workbench.pinned(settings))
        self.workbench.show_prefs(workbench.prefs(settings))
        library.subscribe(self._library_changed)
        self._library_changed()

    def _library_view(self, library):
        """What the page draws of the library (the .pyw's library_view with library_store and store_shown): the store's
        parts only with this launch's store."""
        store = self.store
        return workbench.library_view(library, workbench.library_problem(library),
                                      store.library_store() if store is not None else None,
                                      shown=store.shown() if store is not None else False,
                                      migration=self._migration_view(),
                                      amps=store.amps_view(library) if store is not None else None)

    # -- the Lite migration (the .pyw's lite_migration: its view, its Review / Move, its Check Floor slots) -------------
    def attach_migration(self, store, host, library):
        """On a Floor whose capture store holds its Lite captures (floor_firmware.lite_store), the Lite captures still
        in User IR slots: found from what this launch knows, said on the library page, and moved into the store only on
        the player's Review and Move, as the .pyw makes it. store: FloorStoreMac (its Floor answer, live sender and
        session); host: MacFloorHost (the slot check's read-back WAVs). Returns the migration, or None on any other Floor."""
        import floor_firmware
        floor = getattr(store, 'floor', None)
        if store is None or library is None or not floor_firmware.lite_store(floor):
            return None
        from lite_migration_ui import LiteMigration
        service = getattr(getattr(host, 'navigation', None), 'service', None)
        self.migration = LiteMigration(library, store.live, floor, session=lambda: store.session,
                                       payloads=service.payload_wavs if service is not None else None,
                                       names=self._migration_names, check_slots=self._migration_check,
                                       slot_total=self._migration_slot_total)
        self.migration.changed_callback = self._library_changed     # (its Review and Move redraw the page as they go)
        return self.migration

    def _seen(self):
        seen = getattr(self.workbench, 'state', None)
        return seen if isinstance(seen, dict) else {}

    def _migration_names(self):
        """Each slot's name as HX Edit's IR list gives it, the Workbench's reading (the store file's name when the
        library does not know the capture)."""
        seen = self._seen()
        return {c['slot']: c.get('name') for key in ('captures', 'otherCaptures', 'versionCaptures')
                for c in seen.get(key) or [] if isinstance(c, dict) and isinstance(c.get('slot'), int)}

    def _migration_slot_total(self):
        """The check's "of N": the permanent IR slots that hold something, as the Workbench last read them."""
        seen = self._seen()
        used = {c.get('slot') for key in ('captures', 'irs', 'otherCaptures') for c in seen.get(key) or []
                if isinstance(c, dict) and isinstance(c.get('slot'), int) and 1 <= c['slot'] <= 127}
        return len(used) or None

    def _migration_check(self):
        """Check Floor slots asked from the migration's Review; False when it cannot start."""
        try:
            self._check_slots()
        except Exception as error:
            self.trace({'type': 'liteMigration', 'event': 'check-failed', 'error': f'{type(error).__name__}'})
            return False
        return True

    def _migration_view(self):
        """The migration's part of the library page; None on every other Floor."""
        try:
            return self.migration.view() if self.migration is not None else None
        except Exception as error:
            self.trace({'type': 'liteMigration', 'event': 'view-failed', 'error': f'{type(error).__name__}'})
            return None

    def migration_note(self, payload):
        """Every script message: a Check Floor slots asked from the migration's Review, its progress, then the Review
        again (the .pyw's, after the Floor host has taken the floorInventory the page sends first when a check ends)."""
        migration = self.migration
        if migration is None or not isinstance(payload, dict):
            return
        try:
            if payload.get('type') == 'automaticSlotStatus':
                migration.slot_status(payload)
            elif (payload.get('type') == 'toneTrace' and payload.get('reason') == 'slot-check'
                    and payload.get('stage') == 'check-all-unavailable'):
                migration.slot_status({'state': 'check-all-unavailable'})
        except Exception as error:     # (never raised into Frida's message thread)
            self.trace({'type': 'liteMigration', 'event': 'status-failed', 'error': f'{type(error).__name__}'})

    def _library_changed(self):
        try:
            self.workbench.show_library(self.library_view(self.library))
        except (OSError, ValueError) as error:
            self.trace({'type': 'workbench', 'event': 'library-view-failed', 'error': str(error)[:200]})

    def _library_request(self, value, shown):
        """The page's library edit (the .pyw's workbench_action 'library'): only what checked_library allows, of a
        capture in the library. Nothing else touches the Floor; the store's own actions go to the store (slice 8-4)."""
        library = self.library
        if library is None or not shown or not isinstance(value, dict):
            return
        if value.get('do') == 'view':
            self._library_changed()
            return
        if value.get('do') == 'liteMigration':
            # The Lite migration's Review / Not now / Move / Close / Check (lite_migration_ui.checked): nothing is sent
            # but by Move, after a Review
            from lite_migration_ui import checked as migration_command
            command = migration_command(value)
            if command is not None and self.migration is not None:
                self.trace({'type': 'liteMigration', 'event': command})
                self.migration.act(command)
            return
        if value.get('do') in STORE_ACTIONS:
            # (the capture store's, slice 8-4: Send / Remove capture to Floor, the Floor view's read and Remove by number,
            # as the .pyw routes them; nothing without this launch's store)
            if self.store is not None:
                self.store.library_action(value, library, self.workbench.notice, self._library_changed)
            return
        amp = workbench.checked_amp(value, library.entries())
        if amp is not None:
            # (one amp, one number, slice 9-4: Send / Take off / Change number / Cancel and who plays a number)
            if self.store is not None:
                self.store.amp_action(*amp, library, self.workbench.notice, self.workbench.show_session)
            return
        edit = workbench.checked_library(value, library.entries())
        if edit is None:
            return
        do, identity, choice = edit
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
            elif do == 'openSource':
                self.open_page(choice)               # (a TONE3000 page, checked: in the player's browser)
        except (OSError, ValueError, KeyError) as error:
            self.workbench.notice(f'Library: {error}')

    def _kept(self, name, value, shown):
        """The Levels page's choices (prefs) and pinned presets (pin), kept in settings.json and shown again."""
        if not shown:
            return
        if name == 'prefs':
            kept = workbench.prefs_after(self.load_settings(), value)
            if kept is not None:
                self.save_setting(workbench.PREFS, {'levels': kept['levels']})
                self.workbench.show_prefs(kept)
        else:
            pins = workbench.pins_after(self.load_settings(), value)
            if pins is not None:
                self.save_setting(workbench.PINS, pins)
                self.workbench.show_pins(pins)

    # -- what is shown ---------------------------------------------------------------------------------------------
    def options(self):
        """The page's Unbound menu state: what this Mac build has (Level when TonePreview has it, slice 4-5b; no menu
        row of HX Edit's)."""
        settings = self.load_settings()
        # (floorSettings: the Floor settings page read at this start, as the .pyw's menu_options; None: no page)
        page = None
        if self.floor_settings is not None:
            try:
                page = self.floor_settings.page()
            except Exception as error:
                self.trace({'type': 'floorSettings', 'event': 'page-failed', 'error': str(error)[:200]})
        return {'level': bool(getattr(self.preview, 'level', False)), 'menuRow': False, 'menuBar': True, 'layout': workbench.layout_of(settings),
                'firmwareNotice': self.firmware_note, 'realNames': settings.get('realNames') is True, 'scenePin': workbench.scene_pin_of(settings),
                'fillPictures': workbench.fill_pictures_of(settings), 'floorSettings': page}

    def floor_settings_changed(self):
        """A change's steps and its end, drawn on the page as they come (the .pyw's settings_change.on_change)."""
        self.workbench.show_options(self.options())

    def _checked(self):
        # (Level presets… is hidden unless Level is on: the menu is made at install, before the launcher knows)
        # (slice 4-13: the ticks of Mark NAM slots and Real gear names, as the settings say)
        settings = self.load_settings()
        self.post('unboundMenu', {'checked': 'focus' if self.focus_on else 'workbench' if self.workbench_on else 'classic',
                                  'hidden': [] if getattr(self.preview, 'level', False) else ['level'],
                                  'ticked': {'irDots': settings.get('irNamDots') is not False,
                                             'realNames': settings.get('realNames') is True,
                                             'chainArt': settings.get('chainModelArt') is True,
                                             **chain_choices(settings)}})
        self._classic_said()

    def _workbench_show(self):
        shown = self.workbench_on and not self.focus_on
        preview = self.preview
        if not shown and preview is not None and preview.bounds_override is not None:
            preview.place_over(None)             # (a tool over the Workbench goes back over HX Edit's own panel)
        if shown:                                # (the looks may have been changed in Focus Mode meanwhile)
            self.workbench.show_look(self.load_settings())
        self.workbench.set_on(shown)
        self.post('focusMode', {'pane': 'workbench', 'on': shown})

    def _workbench_mode(self, on):
        self.workbench_on = on
        self._workbench_show()
        self._checked()

    def _focus_mode(self, on):
        on = on and self.focus is not None
        self.focus_on = on
        if not on:
            self._workbench_show()               # (S3: the Workbench is back before Focus Mode goes)
        if self.focus is not None:
            if on:
                self.focus.show_look(self.load_settings())
            self.focus.set_on(on)
        self.post('focusMode', {'on': on})
        if on and not self.focus.page_ready:
            done = [False]

            def ready_then():                    # (once: the page's ready, or 4 s, whichever comes first)
                if self.focus_on and not done[0]:
                    done[0] = True
                    self._workbench_show()
            self.focus.on_ready = ready_then
            later = self.timer(4.0, ready_then)
            later.daemon = True
            later.start()
        elif on:
            self._workbench_show()               # (out of Focus Mode's way)
        self._checked()

    def menu(self, name):
        """A choice in the Unbound menu: "workbench", "focus" or "classic". The Workbench and Classic are kept for the
        next launch (settings.json "workbench", as Windows' workbench_mode); Focus Mode is not."""
        if name == 'workbench':
            if self.focus_on:
                self._focus_mode(False)
            self.save_setting(workbench.SETTING, True)
            self._workbench_mode(True)
        elif name == 'focus':
            self._focus_mode(True)
        elif name == 'classic':
            if self.focus_on:
                self._focus_mode(False)
            self.save_setting(workbench.SETTING, False)
            self._workbench_mode(False)
        elif name == 'level':
            # Level presets (slice 4-5b; Windows' HX Unbound > Level presets): the pane on the Level page over HX
            # Edit's own screen, as a Workbench tool without room opens there. The layout kept is not changed.
            if self.preview is None or not getattr(self.preview, 'level', False):
                return
            if self.focus_on:
                self._focus_mode(False)
            if self.workbench_on:
                self._workbench_mode(False)
            self._preview_free(lambda: self.post('toneOpen', {'page': 'level'}), keep_pane=True)
        elif name in ('library', 'look'):
            # NAM library… (slice 4-13; Windows' HX Unbound > NAM library…): the pane on the library page over HX Edit's
            # own screen, as Classic's ALL CAPTURES opens it. Floor look… (slice 4-14; Windows' HX Unbound > Floor
            # look…): TonePreview's Floor look page on the same session (its look_open). The layout kept is not changed.
            if self.preview is None:
                return
            if self.focus_on:
                self._focus_mode(False)
            if self.workbench_on:
                self._workbench_mode(False)
            self._preview_free(lambda: self.post('toneOpen', {'page': name}), keep_pane=True)
        elif name == 'checkSlots':
            self._check_slots()
        elif name == 'realNames':
            self._real_names()
            self._checked()
        elif name == 'irDots':
            # Mark NAM slots (slice 4-13; the .pyw's unbound_choice 'irDots'): on unless turned off, kept for the next
            # launch (settings "irNamDots"), and the marks in HX Edit's IR list redrawn now.
            on = self.load_settings().get('irNamDots') is False
            self.save_setting('irNamDots', on)
            self.trace({'type': 'workbench', 'event': 'ir-dots', 'on': on})
            self.post('irDots', {'on': on})
            self._checked()
        elif name == 'chainArt':
            # 3D pictures in the signal chain (slice 4-15a; the .pyw's unbound_choice 'chainArt'): off unless turned on,
            # kept for the next launch (settings "chainModelArt"), and HX Edit's chain drawn again now (chain_macos.js).
            on = self.load_settings().get('chainModelArt') is not True
            self.save_setting('chainModelArt', on)
            self.trace({'type': 'workbench', 'event': 'chain-art', 'on': on})
            self.post('chainArt', {'on': on})
            self._checked()
        elif name in CHAIN_CHOICES:
            # Large pictures, Block names, Glow behind them (slice 4-15b; the .pyw's unbound_choice of the same names):
            # kept for the next launch (settings of the same names), the chain drawn again now (chain_macos.js).
            self._chain_option(name, not chain_choices(self.load_settings())[name])

    def _chain_option(self, name, on):
        """One of Classic's chain switches set, from the menu bar or (Large pictures) the Workbench's Larger gear
        pictures: kept, HX Edit's chain drawn again, the menu bar's ticks and the Workbench's menu told."""
        self.save_setting(name, on)
        self.trace({'type': 'workbench', 'event': 'chain-option', 'option': name, 'on': on})
        self.post('chainOption', {'name': name, 'on': on})
        self._checked()
        if name == workbench.FILL_PICTURES:
            self.workbench.show_options(self.options())

    # -- the start-up (slice 3-7c) --------------------------------------------------------------------------------
    def start(self):
        """At launch, once the hooks are in: when the Workbench is the layout kept (workbench.setting_on, as Windows),
        the pane host covers HX Edit's window as soon as it is made; the Workbench opens once it is shown ("shown") and
        the cover comes off once its pane is over HX Edit or its page is up, or after 8 s (the host's own limit is 10 s). True when started."""
        if not workbench.setting_on(self.load_settings()):
            return False
        self._cover = 'armed'
        self.post('startCover', {'on': True})
        self._classic_said()
        return True

    def _uncover(self, why):
        if self._cover == 'shown':
            self._cover = 'off'
            self.trace({'type': 'workbench', 'event': 'cover-release', 'why': why})
            self.post('startCover', {'on': False, 'why': why})
            self._classic_said()

    def _cover_event(self, event):
        self.trace({'type': 'workbench', 'event': 'cover', 'cover': event})
        if event.get('event') == 'shown' and self._cover == 'armed':
            self._cover = 'shown'
            # (the pane's own view is opaque from its first show, as Windows' pane window: off then, or at the page's
            # ready, whichever comes first)
            self.workbench.on_shown = lambda: self._uncover('pane-shown')
            self.workbench.on_ready = lambda: self._uncover('page-ready')
            self.menu('workbench')
            later = self.timer(8.0, lambda: self._uncover('launcher-timeout'))
            later.daemon = True
            later.start()
        elif event.get('event') == 'off':
            self._cover = 'off'
            self._classic_said()

    # -- Floor look (slices 4-8a, 4-8b1, 4-8b2) ----------------------------------------------------------------------
    def _floor_panes(self):
        return [view for view in (self.workbench, self.focus) if view is not None]

    def _floor_actions_for(self, library):
        """One floor_send.FloorActions for the library, made with what it says and a download's progress going to both
        panes (the .pyw's floor_packs). close_after None: HX Edit is closed from inside it (_hand_over)."""
        if self._floor is None or self._floor[0] is not library:
            said = {'text': '', 'busy': False}

            def say(words, busy=False):
                said.update(text=str(words or ''), busy=bool(busy))

            def post(art):
                actions.art_event(art)
                self._show_floor(dict(actions.state(fresh=not art.get('running')), said=dict(said)))
            actions = self.floor_actions(library, say, post)
            self._floor = (library, actions, said)
        return self._floor[1]

    def _show_floor(self, state):
        for view in self._floor_panes():
            view.show_floor(state)

    def _floor_refresh(self):
        """Art packs' state again, read from files only (floor_send.packs_state), in both panes; off this thread."""
        library = self.library
        if library is None:
            return

        def run():
            try:
                actions = self._floor_actions_for(library)
                self._show_floor(dict(actions.state(), said=dict(self._floor[2])))
            except Exception as error:           # (Art packs only: never the launcher)
                self.trace({'type': 'floorLook', 'event': 'packs-state-failed', 'error': str(error)[:200]})
        self.run_apart(run)

    def _floor_ask(self, view, value, shown):
        """Art packs or its chip asking (focus_view.checked_floor_ask) in a pane that is shown: "refresh" (the page asks
        when it loads), the art downloads and their Stop, "restarted" (Done on "Restart your Floor"), then its state
        again. Send to Floor, Apply now and Check the Floor again hand the Floor's link to the send window and HX Edit
        quits (slice 4-8b2, _hand_over). Show gear as (slice 4-11): FloorActions.use, the .pyw's floor_ask; the
        settings it writes are read at the next start (the launcher's working_editor renames the copy's models, the
        panes take the real-gear pictures, focus_view.art_folders), so the page's switch is told at once."""
        asked = focus_view.checked_floor_ask(value)
        if asked is None or not shown or self.library is None:
            return
        do, argument = asked
        if do != 'refresh':
            try:
                actions = self._floor_actions_for(self.library)
                {'artGet': lambda: actions.art_get(argument), 'artStop': actions.art_stop,
                 'restarted': actions.restarted, 'send': lambda: self._hand_over(actions, do, view),
                 'apply': lambda: self._hand_over(actions, do, view),
                 'check': lambda: self._hand_over(actions, do, view),
                 'use': lambda: self._use(actions, argument)}[do]()
            except Exception as error:
                self.trace({'type': 'floorLook', 'event': 'packs-action-failed', 'do': do, 'error': str(error)[:200]})
        self._floor_refresh()

    def _use(self, actions, choice):
        """Show gear as: names and pictures in one choice (nam_catalog.save_gear_choice, through FloorActions.use);
        kept, the page's Real gear names switch follows (the .pyw's show_options(menu_options()))."""
        kept = bool(actions.use(choice))
        self.trace({'type': 'floorLook', 'event': 'use', 'choice': choice, 'kept': kept})
        if kept:
            self.workbench.show_options(self.options())

    def _check_slots(self):
        """Check Floor slots (slice 4-12; the .pyw's unbound_choice 'checkSlots'): every permanent slot read back by the
        script (tone_macos.js listenCheckSlotsMac), whatever this Mac remembers."""
        self.trace({'type': 'workbench', 'event': 'check-slots'})
        self.post('checkSlots', {})

    def _real_names(self):
        """The Workbench menu's Real gear names (the .pyw's unbound_choice 'realNames'): realNames alone, from the next
        start; with it off Show gear as is Helix names whatever showGearAs says (nam_catalog.gear_choice)."""
        on = self.load_settings().get('realNames') is not True
        self.save_setting('realNames', on)
        self.trace({'type': 'workbench', 'event': 'real-names', 'on': on})
        self.workbench.show_options(self.options())
        self._floor_refresh()

    def _hand_over(self, actions, kind, view=None):
        """The send window (FloorActions.hand_over: the store file, the window with the Mac's relaunch, HANDED_OVER),
        then, a moment later, HX Edit's own Quit from inside it (the script's editorQuit: it asks about unsaved changes
        itself). When the window did not start, why (what hand_over said) as a notice in view, the pane that asked (no
        page draws the state's said), and as the answer; None otherwise."""
        self._forwarded.set()                    # (set again by window_started while hand_over starts the window)
        self._forward_pid = None
        said = self._floor[2] if self._floor is not None else {}
        said['text'] = ''                        # (an older line is not the reason)
        if not actions.hand_over(kind):
            if said['text']:
                self.trace({'type': 'floorLook', 'event': 'hand-over-refused', 'do': kind, 'why': said['text'][:200]})
                if view is not None:
                    view.notice(said['text'])
            return said['text'] or None
        self.trace({'type': 'floorLook', 'event': 'handed-over', 'do': kind})
        later = self.timer(QUIT_AFTER, self._quit_after_forward)
        later.daemon = True
        later.start()
        return None

    def window_started(self, pid):
        """floor_tools_macos.bring_window_forward_with's callback: the send window's process started; HX Edit is asked to
        hand it activation before it quits."""
        self._forward_pid = pid
        self._forwarded.clear()
        self.trace({'type': 'floorLook', 'event': 'window-forward', 'stage': 'asked'})
        self.post('bringForward', {'pid': pid})

    def _quit_after_forward(self):
        # (HX Edit's Quit once the window is in front, or once FORWARD_WAIT has passed since it started)
        self._forwarded.wait(max(0.0, FORWARD_WAIT - QUIT_AFTER))
        self.post('editorQuit', {})

    def look_hand_over(self, kind):
        """Art packs' Send to Floor / Apply now / Check the Floor again on TonePreview's Floor look page (slice 4-14;
        MacToneBrowser hands them here): the Mac's way, as the Workbench's (_hand_over), never TonePreview's own
        FloorActions, whose defaults are Windows' (relaunch_command, WM_CLOSE). Answers why the window did not start, for
        that page's line, or None."""
        if kind not in ('send', 'apply', 'check') or self.library is None:
            return None
        self.trace({'type': 'floorLook', 'event': 'look-hand-over', 'do': kind})
        try:
            return self._hand_over(self._floor_actions_for(self.library), kind)
        except Exception as error:               # (Art packs only: never the launcher)
            self.trace({'type': 'floorLook', 'event': 'packs-action-failed', 'do': kind, 'error': str(error)[:200]})
            return None

    def _look(self, view, value, shown):
        """Floor look's choices (the Workbench's This block / This preset / Defaults, Focus Mode's Change look), checked
        by the pane (focus_view.look_change): saved in settings.json, shown, and Art packs told (a change of what the
        Floor shows waits for Apply now). Nothing goes to the Floor here."""
        if not shown:
            return
        before = self.load_settings()
        changed = view.changed_look(value, before) or {}
        for key, kept in changed.items():
            self.save_setting(key, kept)
        if changed:
            self._mark_look(view, before)
            view.show_look(self.load_settings())
            self._floor_refresh()

    def _mark_look(self, view, before):
        """The .pyw's mark_look (look sync, settings "lookMarksPreset", on unless false): a look draft made marks the
        preset unsaved in HX Edit, a draft gone on the same preset takes the mark back (focus_view.look_mark_step,
        focus_view.js lookMarkCommand)."""
        command = focus_view.look_mark_step(before, self.load_settings(), view.state)
        if command:
            self.post('focusCommand', command)
            self.trace({'type': 'lookDraft', 'event': 'mark', **command})

    def _show_looks(self):
        for view in self._floor_panes():
            view.show_look(self.load_settings())
        self._floor_refresh()

    def _preset_round(self, payload):
        """The .pyw's preset_round: HX Edit loaded, saved or left a preset (nam_view.js presetRound). A save of the
        draft's own preset keeps its look; anything else drops it (focus_view.draft_round)."""
        settings = self.load_settings()
        draft = focus_view.look_draft(settings)
        changed, self._look_loaded = focus_view.draft_round(settings, payload, self._look_loaded)
        if not changed:
            return
        for key, kept in changed.items():
            self.save_setting(key, kept)
        self.trace({'type': 'lookDraft', 'event': 'saved' if focus_view.LOOKS_KEY in changed else
                    'dropped' if focus_view.DRAFT_KEY in changed else 'unparked', 'round': payload.get('kind'),
                    'key': draft[0] if draft else None, 'to': payload.get('key') or payload.get('to'),
                    'from': payload.get('from')})
        self._show_looks()

    def _follow_look(self, payload):
        """The .pyw's follow_look: HX Edit's Undo took the look mark back (the draft parked, the saved look shown), its
        Redo brought it back, or it can't be redone any more (focus_view.look_follow)."""
        event = payload.get('event')
        changed = focus_view.look_follow(self.load_settings(), event, payload.get('key'))
        self.trace({'type': 'lookDraft', 'event': 'follow', 'follow': event, 'key': payload.get('key'), 'done': bool(changed)})
        for key, kept in changed.items():
            self.save_setting(key, kept)
        if focus_view.DRAFT_KEY in changed:
            self._show_looks()

    def _look_save(self, view, shown):
        """"Save for the Floor": the file the Floor's picture tool reads (floor_store.write_for), next to the library."""
        library = self.library
        if not shown or library is None:
            return

        def run():
            try:
                import floor_store
                from floor_memory import FloorMemory
                _, store = floor_store.write_for(library, FloorMemory(library.folder),
                                                 self.load_settings().get('floorLook'))
            except Exception as error:           # no library folder, a picture folder that has gone
                self.trace({'type': 'focusView', 'event': 'look-save-failed', 'error': str(error)[:200]})
                view.notice(f'The file for the Floor was not saved. {error}')
                return
            self.trace({'type': 'focusView', 'event': 'look-saved', 'slots': len(store['nam']['slots'])})
            view.notice(f"Saved for the Floor: the default backgrounds and {len(store['nam']['slots'])} capture pictures. "
                        "It goes onto the Floor with its next picture update.")
        self.run_apart(run)

    # -- what the pages ask --------------------------------------------------------------------------------------
    def _choose(self, value, shown):
        """The library's file dialogs (slice 4-9): the page's "choose" {kind, id}, checked as checked_chosen will check
        what comes back, asked of the script's own panel (pane_macos.js listenChoose, hx_choose). The Floor settings
        page's Back up and Restore (slice 9-6) ask no library, only a Floor that listed its settings."""
        if shown and isinstance(value, dict) and value.get('kind') in workbench.SETTINGS_CHOICES:
            if getattr(self.floor_settings, 'files', None) is not None:
                self.post('choose', {'kind': value['kind'], 'id': None})
            return
        if not shown or self.library is None or not isinstance(value, dict) or value.get('kind') not in workbench.CHOOSE:
            return
        kind, identity = value['kind'], value.get('id')
        if kind in ('picture', 'export'):
            if not isinstance(identity, str) or identity not in self.library.entries():
                return
        else:
            identity = None
        self.post('choose', {'kind': kind, 'id': identity})

    def _chosen(self, payload):
        """What the script's panel chose ({value: {kind, id, paths}} or {error}): a picture made the library's PNG in the
        temp folder first (focus_view.cs Choose's own step), then checked_chosen and the .pyw's run_chosen."""
        if isinstance(payload.get('error'), str):
            self.workbench.notice(payload['error'][:300])
            return
        value, library = payload.get('value'), self.library
        settings_file = workbench.checked_settings_chosen(value)
        if settings_file is not None:
            settings = self.floor_settings
            if settings is not None:
                self.run_apart(lambda: settings.chosen(*settings_file))
            return
        if library is None or not isinstance(value, dict):
            return
        temp = tempfile.gettempdir()
        if value.get('kind') == 'picture' and isinstance(value.get('paths'), list) and value['paths']:
            if not isinstance(value.get('id'), str) or value['id'] not in library.entries():
                return
            try:
                value = dict(value, paths=[str(picture_png(value['paths'][0], temp))])
            except (OSError, ValueError, TypeError) as error:
                self.workbench.notice(f'That file could not be read: {error}'[:300])
                return
        chosen = workbench.checked_chosen(value, library.entries(), temp)
        if chosen is None:
            return
        kind, identity, paths = chosen
        view = self.workbench

        def run():
            try:
                if kind in ('nam', 'namFolder'):
                    from tone_preview import import_summary
                    view.notice(import_summary(workbench.import_files(library, paths)))
                elif kind == 'picture':
                    library.set_icon(identity, library.add_picture(paths[0].read_bytes()))
                elif kind == 'export':
                    view.notice(f'Exported to {library.export(identity, paths[0])}')
            except (OSError, ValueError, KeyError) as error:
                view.notice(f'Library: {error}')
            finally:
                if kind == 'picture':
                    paths[0].unlink(missing_ok=True)
        self.run_apart(run)

    def _editor_menu(self, shown, name, value):
        """The page's Save and Export (slice 4-10): HX Edit's own File menu item, sent from inside by the script
        (editorMenu, hx_editor_menu), as focus_view.cs presses Ctrl+S or posts File > Export Preset / Setlist. Only
        those; out of sight nothing."""
        item = 'save' if name == 'save' else value if isinstance(value, str) and value in EXPORTS else None
        if shown and item:
            self.post('editorMenu', {'item': item})

    def _editor_menu_sent(self, payload):
        """How the script sent it: 'menu'; or HX Edit did not offer the item now ('disabled', 'missing'), said on
        the page (Windows' key or command then just does nothing)."""
        item, how = payload.get('item'), payload.get('how')
        self.trace({'type': 'workbench', 'event': 'editor-menu', 'item': str(item)[:16], 'how': str(how)[:16]})
        if how in ('disabled', 'missing') and item in EDITOR_MENU:
            view = self.focus if self.focus_on else self.workbench
            view.notice(f"HX Edit's File › {EDITOR_MENU[item]} is not available right now.")

    def _not_here(self, view, shown, name):
        if shown:
            view.notice(NOT_HERE)
        self.trace({'type': 'workbench', 'event': 'not-on-mac', 'name': str(name)[:32]})

    def _request(self, view, shown, name, value):
        if name == 'select':
            if shown and isinstance(value, dict) and value.get('dsp') in (0, 1) and isinstance(value.get('id'), str):
                self.post('focusCommand', {'action': 'select', 'dsp': value['dsp'], 'id': value['id'][:16]})
        elif name in CHECKS:
            command = getattr(view, CHECKS[name])(value) if shown else None
            if command:
                self.post('focusCommand', command)
        elif name in ('undo', 'redo'):
            if shown:
                self.post('focusCommand', {'action': name})
        elif name == 'load':
            # The preset is loaded as a footswitch loads it (a MIDI Program Change over USB, slice 4-2); HX Edit
            # follows on its own. Nothing is saved; what was not saved in the preset left behind is lost, as with HX
            # Edit's own preset list. (the .pyw's pane_request)
            if shown and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 127:
                self.run_apart(lambda: self._load(view, value))
        else:
            return False
        return True

    def _load(self, view, number):
        """The .pyw's focus_load: send, then wait up to 3 s for HX Edit's preset to follow in the pane that asked."""
        try:
            load_preset = self.load_preset
            if load_preset is None:
                import midi_macos
                load_preset = midi_macos.load_preset
            load_preset(number)
        except Exception as error:               # no MIDI destination, or the send failed: said in the pane
            self.trace({'type': 'focusView', 'event': 'preset-load-failed', 'number': number, 'error': str(error)})
            view.notice(f'Preset {number:03d} did not load. {error}')
            return
        for _ in range(30):                      # HX Edit follows within a moment when the Floor took it
            self.sleep(.1)
            preset = (view.state or {}).get('preset') if isinstance(view.state, dict) else None
            if isinstance(preset, dict) and preset.get('number') == number:
                return
        if view.on:
            self.trace({'type': 'focusView', 'event': 'preset-load-unseen', 'number': number})
            view.notice(f'The Floor did not load preset {number:03d}. Check MIDI PC Receive in its Global Settings.')

    # -- TONE3000 over the Workbench (slice 3-6; the Windows launcher's workbench_panel, tool, tray, toolClose, ...) --
    def workbench_panel(self, value):
        """The Workbench's lower panel as the page measured it (its device pixels), in HX Edit's window points: where
        TONE3000 goes instead of HX Edit's own panel ("over": above the layout panes). None when it is not a sensible
        rectangle."""
        pane = self.workbench.bounds if isinstance(getattr(self.workbench, 'bounds', None), dict) else None
        if not pane or not isinstance(value, dict):
            return None
        found = [value.get(key) for key in ('x', 'y', 'w', 'h')]
        if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in found):
            return None
        scale = getattr(getattr(self.workbench, 'process', None), 'scale', 1)
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 1 <= scale <= 4:
            scale = 1
        x, y, w, h = (int(round(n / scale)) for n in found)
        w, h = min(w, int(pane['w']) - x), min(h, int(pane['h']) - y)
        if x < 0 or y < 0 or w < 200 or h < 120:
            return None
        return {'visible': True, 'x': int(pane['x']) + x, 'y': int(pane['y']) + y, 'w': w, 'h': h, 'over': True}

    def _tool_closed(self):
        self.workbench.tool_closed()             # (the page closes the frame it sat in)

    def _tool(self, value, shown):
        place = self.workbench_panel(value)
        self.trace({'type': 'workbench', 'event': 'tool', 'name': value['name'], 'place': place,
                    'pane': getattr(self.workbench, 'bounds', None)})
        preview = self.preview
        if preview is None or place is None:
            self._workbench_mode(False)          # (as Windows: the tool opens on HX Edit's own screen)
            self.post('toneOpen', {'page': 'catalog'})
            return
        preview.on_browser_closed = self._tool_closed
        preview.on_presentation = None           # (no pop out on the Mac)
        preview.place_over(place)
        # (placed over the Workbench's frame: the script needs no HX Edit panel for it, toneOpen's bounds)
        self.post('toneOpen', {'page': 'catalog', 'bounds': place})

    def _preview_free(self, then, keep_pane=False):
        """TonePreview runs one session at a time (the script allows one): the one open closes first, as its own Close
        does, then `then` runs, apart (the .pyw's preview_free). keep_pane: an open pane is kept (the script turns it to
        the page asked for)."""
        preview = self.preview

        def wait():
            thread = getattr(preview, 'thread', None)
            alive = thread is not None and thread.is_alive()
            if alive and not (keep_pane and not getattr(preview, 'workbench', False)):
                preview.close_window('workbench')
                deadline = time.monotonic() + 8
                while getattr(preview, 'thread', None) is not None and preview.thread.is_alive() and \
                        time.monotonic() < deadline:
                    self.sleep(.05)
            then()
        self.run_apart(wait)

    def _levels(self, value, shown):
        """The Workbench's own Levels page (slice 4-5b; the .pyw's workbench_action 'levels'): open or close its
        windowless session (TonePreview.WorkbenchSession), or one of its Level commands, checked as Windows checks
        them. The NAM library's Floor actions in it come with 4-7."""
        preview = self.preview
        if preview is None or not getattr(preview, 'level', False) or not shown or not isinstance(value, dict):
            return
        do, argument = value.get('do'), value.get('arg')
        page = value.get('page') if value.get('page') in workbench.SESSION_PAGES else 'level'
        if do == 'open':
            if preview.workbench_open():
                preview.workbench_action('levelOpen' if page == 'level' else 'library')
            else:
                self._preview_free(lambda: self.post('toneOpen', {'workbench': page}))
        elif do == 'close':
            if preview.workbench_open():
                preview.close_window('workbench')
        elif do in workbench.LEVEL_COMMANDS and (argument is None or (isinstance(argument, str) and len(argument) <= 20000)):
            preview.workbench_action(do + (':' + argument if argument else ''))
        elif self.library is not None and (action := workbench.checked_floor(value, self.library.entries())):
            preview.workbench_action(action)        # (slice 4-7: the library page's Floor actions, in its session)

    def _placed(self):
        return self.preview is not None and self.preview.bounds_override is not None

    def _tool_request(self, name, value, shown):
        """The tool's own requests; True when the name was one of them."""
        if name == 'tool' and isinstance(value, dict) and value.get('name') in TOOLS:
            if shown:
                self._tool(value, shown)
        elif name == 'tray':
            action = tray_action(value)
            if action and self.preview is not None:
                self.preview.tone_action(action)
        elif name == 'toolClose':
            # The Workbench closed the frame TONE3000 sat in (Close, Back to the chain, Esc, another tool): its pane
            # closes as its own Close does. (why: the view gave up waiting for it)
            if isinstance(value, dict) and value.get('why') == 'tone-not-open':
                self.trace({'type': 'workbench', 'event': 'tool-not-open', 'name': 'tone'})
            if self._placed():
                self.preview.close_window('workbench')
        elif name in ('toolPlace', 'toolDock'):
            # The Workbench resized, or its frame back (toolDock: the Mac's pane never pops out): the tool follows.
            # hide: one of the page's top-bar menus is open over it.
            place = self.workbench_panel(value)
            if place is not None and name == 'toolPlace' and value.get('hide') is True:
                place = dict(place, visible=False)
            if place is not None and self._placed():
                self.preview.place_over(place)
        else:
            return False
        return True

    def workbench_action(self, name, value):
        shown = self.workbench_on and not self.focus_on
        if name in ('floorSetting', 'floorSettingsBack'):
            # (the Floor settings page's pick and its Put back / Leave them: floor_settings_macos, slice 8-2)
            if self.floor_settings is not None:
                self.floor_settings.action(name, value)
            return
        if name == 'menu':
            choice = workbench.WorkbenchView.checked_menu(value)
            if choice == 'classic':
                self._workbench_mode(False)
            elif choice == 'focus':
                self._focus_mode(True)
            elif choice == 'realNames':          # (a setting: the Workbench stays; the menu bar's tick follows)
                self._real_names()
                self._checked()
            elif choice == 'checkSlots':         # (not a panel: the Workbench stays; slice 4-12)
                if shown:
                    self._check_slots()
            elif choice:
                self._not_here(self.workbench, shown, choice)
        elif name == 'failed':
            self.trace({'type': 'workbench', 'event': 'failed', 'error': str(value)[:200]})
            self._workbench_mode(False)
        elif name == 'costs':
            # (from the driver's own record, not from the request: the page's own requests come this way too)
            self.post('focusCommand', {'action': 'costs', 'costs': dict(self.workbench.costs.costs)})
        elif name == 'layout':
            choice = workbench.checked_layout(value)
            if choice:
                self.save_setting(workbench.LAYOUT, choice)
                self.workbench.show_options(self.options())
        elif name == 'scenePin':
            choice = workbench.checked_scene_pin(value)
            if choice is not None:
                self.save_setting(workbench.SCENE_PIN, choice)
                self.workbench.show_options(self.options())
        elif name == 'fillPictures':
            # (Larger gear pictures: one switch with Classic's Large pictures, workbench.FILL_PICTURES; HX Edit's chain
            # under the Workbench is drawn again with it, and the menu bar's tick follows)
            choice = workbench.checked_fill_pictures(value)
            if choice is not None:
                self._chain_option(workbench.FILL_PICTURES, choice)
        elif name == 'notice':
            self.workbench.notice(value if isinstance(value, str) else '')
        elif name == 'levels':
            self._levels(value, shown)
        elif name == 'library':
            self._library_request(value, shown)
        elif name in ('prefs', 'pin'):
            self._kept(name, value, shown)
        elif name == 'floor':
            self._floor_ask(self.workbench, value, shown)
        elif name == 'look':
            self._look(self.workbench, value, shown)
        elif name == 'lookSave':
            self._look_save(self.workbench, shown)
        elif name == 'choose':
            self._choose(value, shown)
        elif name == 'clear':
            # The Floor slots' Clear, asked of the player on the page first (the .pyw's 'clear'): checked_clear, then
            # focus_view.js clears them as HX Edit's own Clear does, and checks that again.
            command = self.workbench.checked_clear(value) if shown else None
            if command:
                self.post('focusCommand', command)
        elif name in ('save', 'export'):
            self._editor_menu(shown, name, value)
        elif name in QUIET:
            pass
        elif self._tool_request(name, value, shown):
            pass
        elif self._request(self.workbench, shown, name, value):
            pass
        elif name in NOT_ON_MAC:
            self._not_here(self.workbench, shown, name)

    def focus_action(self, name, value):
        if name == 'exit':
            self._focus_mode(False)
        elif name == 'failed':
            self.trace({'type': 'focusView', 'event': 'failed', 'error': str(value)[:200]})
            self._focus_mode(False)
        elif self._request(self.focus, self.focus_on, name, value):
            pass
        elif name == 'floor':                    # (Change look's Art packs, slices 4-8a, 4-8b1)
            self._floor_ask(self.focus, value, self.focus_on)
        elif name == 'look':
            self._look(self.focus, value, self.focus_on)
        elif name == 'lookSave':
            self._look_save(self.focus, self.focus_on)
        elif name in ('save', 'export'):              # (Focus Mode's page asks neither; one pane process answers both)
            self._editor_menu(self.focus_on, name, value)
        elif name in NOT_ON_MAC:
            self._not_here(self.focus, self.focus_on, name)

    # -- the script's messages -----------------------------------------------------------------------------------
    def receive(self, payload):
        """A message from the script. True when it was the panes'."""
        kind = payload.get('type')
        if kind == 'paneEvent':
            if self.panes is not None:
                self.panes.receive(payload.get('event'))
            return True
        if kind == 'unboundMenu':
            self.menu(payload.get('name'))
            return True
        if kind == 'chosen':
            self._chosen(payload)
            return True
        if kind in ('presetRound', 'lookFollow'):
            try:
                (self._preset_round if kind == 'presetRound' else self._follow_look)(payload)
            except Exception as error:           # (the look only: never the session)
                self.trace({'type': 'lookDraft', 'event': 'failed', 'error': str(error)[:200]})
            return True
        if kind == 'toneFree':
            # (after Floor run s48: Classic's ALL CAPTURES or TONE3000 row, or Level presets, found the Workbench's
            # windowless session open: it closes first, as its own Close does, then the pane opens on that page)
            page = payload.get('page')
            if page in ('library', 'catalog', 'level', 'look') and self.preview is not None:
                self.trace({'type': 'workbench', 'event': 'session-freed', 'page': page})
                self._preview_free(lambda: self.post('toneOpen', {'page': page}))
            return True
        if kind == 'editorMenu':
            self._editor_menu_sent(payload)
            return True
        if kind == 'bringForward':
            # (the send window to the front: how HX Edit's hand-over of activation went)
            if payload.get('pid') == self._forward_pid:
                self.trace({'type': 'floorLook', 'event': 'window-forward', 'stage': str(payload.get('how'))[:16]})
                self._forwarded.set()
            return True
        if kind == 'editorQuit':
            # (slice 4-8b2: how the script asked HX Edit to quit: its own Quit item, "menu", or "terminate")
            self.trace({'type': 'workbench', 'event': 'editor-quit', 'how': str(payload.get('how'))[:16]})
            return True
        if kind == 'startCover':
            event = payload.get('event')
            if isinstance(event, dict):
                self._cover_event(event)
            return True
        if kind == 'focusState':
            state = payload.get('state') if isinstance(payload.get('state'), dict) else {}
            size = state.get('undoSize')
            if isinstance(size, int) and not isinstance(size, bool) and size != self._ring:
                # (HX Edit's undo ring as focus_view.js reads it, editor +0x3f8: 33 by the disassembly, MAC_FOCUS_EVIDENCE)
                self._ring = size
                self.trace({'type': 'workbench', 'event': 'undo-ring', 'size': size, 'at': state.get('undoAt')})
        handled = False
        for view in (self.workbench, self.focus):
            if view is not None and view.receive(payload):
                handled = True
        return handled

    def close(self):
        for view in (self.workbench, self.focus):
            if view is not None:
                view.close()


def mac_layouts(resources, post, trace, *, load_settings=None, save_setting=None, firmware=None):
    """The Workbench and Focus Mode for the Mac copy of HX Edit (its Resources), their panes through the script.
    post(kind, payload): a message to the script. firmware: the Floor's profile for this launch (slice 4-1), for the
    DSP costs it measures and the page's notice when the Floor did not answer."""
    if load_settings is None or save_setting is None:
        import nam_catalog
        load_settings = load_settings or nam_catalog.load_settings
        save_setting = save_setting or nam_catalog.save_setting
    panes = MacPanes(lambda command: post('paneCommand', command))
    settings = load_settings()
    focus = focus_view.FocusView(resources, settings=settings, trace=trace, process_factory=panes.factory, exe=PANE_EXE)
    import dsp_costs
    import floor_firmware
    import floor_tools_macos
    bench = workbench.WorkbenchView(resources, settings=settings, trace=trace, process_factory=panes.factory, exe=PANE_EXE,
                                    firmware=dsp_costs.firmware_of(firmware))
    layouts = MacLayouts(post, bench, focus, trace=trace, load_settings=load_settings, save_setting=save_setting,
                         relaunch=floor_tools_macos.relaunch_command())
    if firmware is not None:
        layouts.firmware_note = workbench.firmware_notice(firmware, floor_firmware.asking(settings))
    layouts.panes = panes
    focus.on_action = layouts.focus_action
    bench.on_action = layouts.workbench_action
    bench.show_options(layouts.options())
    return layouts


def frida_options(layouts):
    """What focus_view.js reads for each model, as the Windows launcher gives it (FocusView.frida_options)."""
    return layouts.focus.frida_options()
