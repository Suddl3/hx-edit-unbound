"""The Workbench's Floor settings page on the Mac (docs/MAC-PLAN.md, slice 8-2), as the .pyw has it.

The .pyw reads the Floor's settings on the 0x4f question's channel before HX Edit starts (floor_settings.Reading.take as
floor_firmware.ask_floor's `then`), puts the page in the Workbench's options ("floorSettings", floor_settings.page_view),
and, with settings.json "floorSettingsChange": true and a page read from this Floor, changes a setting through HX Edit
(floor_settings_change.Changes over floor_settings_live.js) and puts settings back after a firmware install
(floor_settings_keep.Keep). This is the same, for the Mac launcher: its question is floor_firmware_macos.detect and its
sender floor_link_macos.js. Nothing here raises into the launch: whatever fails is a line in trace.log and the page says
what it can.
"""

from threading import Lock

# The scripts the link needs in HX Edit, after native_mac.js: Windows' two for their pure parts (the exports, the
# settings' params), then the Mac's sender
LINK_SCRIPTS = ('floor_store_live.js', 'floor_settings_live.js', 'floor_link_macos.js')
# The link through HX Edit, made once namView is (its editor-librarian): one sender through it at a time, the capture
# store's (floor_store_macos, slice 8-4) or the settings' (floorLinkGate). floorLinkFault: why the link is not there,
# said by whichever sender could not be installed.
LINK_HEAD = (
    "const floorLinkGate = {owner: ''};\n"
    "let floorLinkMac = null, floorLinkFault = '';\n"
    "try { floorLinkMac = createFloorLinkMac({editors: () => namView.floorStoreEditors()}); }"
    " catch (error) { floorLinkFault = 'the link: ' + String(error.message); }\n")
# The settings' sender, after LINK_HEAD, with the exports the launcher calls (floor_settings_change:
# floor_setting_status / floor_setting_request).
SETTINGS_BODY = (
    "let floorSettingsLive = null;\n"
    "try { floorSettingsLive = installFloorSettingsLiveMac({link: floorLinkMac, gate: floorLinkGate});"
    " send({type: 'floorSettingsLive', event: 'ready'}); }"
    " catch (error) { send({type: 'floorSettingsLive', event: 'unavailable',"
    " error: floorLinkFault || String(error.message)}); }\n"
    "if (typeof rpc !== 'undefined') rpc.exports = Object.assign(rpc.exports || {},"
    " floorSettingsLiveExports(() => floorSettingsLive));\n")
SETTINGS_INSTALL = LINK_HEAD + SETTINGS_BODY


def usb_name(device):
    """A pyusb device as Windows' device path names it ("vid_0e41&pid_4248"); a path or anything else as it is."""
    product = getattr(device, 'idProduct', None)
    if isinstance(product, int) and not isinstance(product, bool):
        return f'usb#vid_{getattr(device, "idVendor", 0x0E41) or 0x0E41:04x}&pid_{product:04x}'
    return device


class FloorSettingsMac:
    """This launch's Floor settings: made before the question (then), told after it (after_question), attached once
    HX Edit's script runs (attach). trace: launch_core.trace's kind; load_settings: settings.json."""

    def __init__(self, *, trace, load_settings=None):
        if load_settings is None:
            from nam_catalog import load_settings
        self.trace, self.load_settings = trace, load_settings
        self.reading = None
        self.view = None            # the page as read at this start (floor_settings.page_view), None: not a Floor
        self.keep = None            # floor_settings_keep.Keep, only when changing
        self.changes = None         # floor_settings_change.Changes, once attached and changing
        self.files = None           # floor_unbound_files.Files: Back up and Restore, on a build that lists its settings
        self.job = Lock()           # (the .pyw's FLOOR_JOB: one Floor job at a time while HX Edit runs)
        try:
            import floor_settings
            self.reading = floor_settings.Reading()
        except Exception as error:
            self._trace({'type': 'floorSettings', 'event': 'unavailable', 'error': f'{type(error).__name__}: {error}'[:200]})

    def _trace(self, line):
        try:
            self.trace(line)
        except Exception:
            pass

    @property
    def then(self):
        """The question's `then`: the settings request on its channel, right after a 0x4f answer; None without a reading.
        The Mac's question gives the pyusb device where Windows gives a device path, and the reading knows a Floor by
        its path (floor_settings.is_floor): the device is named by its product id, as Windows' path spells it."""
        return self._take if self.reading is not None else None

    def _take(self, channel, device, identity):
        reading = self.reading
        if reading is not None:
            reading.take(channel, usb_name(device), identity)

    def after_question(self):
        """Once the question is done: the page (the .pyw's floor_settings_view) and, when changing, the kept copy
        (floor_settings_kept)."""
        try:
            import floor_firmware
            import floor_settings
            line = self.reading.trace_line() if self.reading is not None else None
            if line:
                self._trace(line)
            self.view = floor_settings.page_view(self.reading, asked=floor_firmware.asking(self.load_settings()))
        except Exception as error:
            self.view = None
            self._trace({'type': 'floorSettings', 'event': 'view-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        self._follow(self.view)
        self.keep = None
        if self.changing():
            try:
                import floor_settings_keep
                self.keep = floor_settings_keep.Keep(self.reading, trace=self._trace)
                self.keep.at_start()
            except Exception as error:
                self.keep = None
                self._trace({'type': 'floorSettingsKeep', 'event': 'unavailable', 'error': f'{type(error).__name__}'[:80]})

    def _follow(self, view):
        """The version rule's Snapshot Edits (focus_view.SNAPSHOT_EDITS) from a page view: at the start and after each
        change on the page (the .pyw's snapshot_edits_follow, slice 9-5). Never stops anything."""
        try:
            import focus_view
            focus_view.set_snapshot_edits(view)
        except Exception as error:
            self._trace({'type': 'floorSettings', 'event': 'snapshot-edits-failed', 'error': f'{type(error).__name__}'})

    def changing(self):
        """Whether changing a setting is offered this launch: the switch is exactly true and the page was read from
        this Floor (the .pyw's floor_settings_changing). Never raises. (Windows' switch is on unless false since #81;
        the Mac's stays off until the player sets it: the Unbound settings' words, which that page now writes too, have
        not gone through the Mac's link on a Floor yet. docs/MAC-PLAN.md, "Main merged again")"""
        try:
            import floor_settings_change
            settings = self.load_settings()
            return (isinstance(settings, dict) and settings.get(floor_settings_change.SWITCH) is True
                    and floor_settings_change.switch_on(settings) and isinstance(self.view, dict)
                    and self.view.get('state') == 'read' and self.reading is not None)
        except Exception:
            return False

    # ---- HX Edit's script

    def script_files(self):
        return LINK_SCRIPTS if self.changing() else ()

    def script_install(self):
        return SETTINGS_INSTALL if self.changing() else ''

    def script_link(self, root):
        """What compose_script adds (floor_link): the scripts' texts and their install, or None when not changing."""
        if not self.changing():
            return None
        from pathlib import Path
        return {'texts': [(Path(root) / name).read_text(encoding='utf-8') for name in LINK_SCRIPTS],
                'install': SETTINGS_INSTALL}

    def attach(self, exports, detached, *, on_change=None):
        """The script runs: Changes over its exports (exports(name, *args), the .pyw's exports_sync call), and the
        kept copy's put-back through them. Without changing, nothing."""
        if not self.changing():
            return None
        try:
            import floor_settings_change
            self.changes = floor_settings_change.Changes(self.reading, exports, detached, job_lock=self.job,
                                                         trace=self._trace, on_change=on_change)
            if self.keep is not None:
                self.keep.attach(self.changes)
        except Exception as error:
            self.changes = None
            self._trace({'type': 'floorSettingsLive', 'event': 'attach-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        return self.changes

    def attach_files(self, on_change=None):
        """Back up and Restore of the build's Unbound settings (slice 9-6), once the changes are there or known not to
        be: only when the page was read and the Floor listed its settings. Backing up only reads."""
        try:
            if (getattr(self.reading, 'table', None) is not None and isinstance(self.view, dict)
                    and self.view.get('state') == 'read'):
                import floor_unbound_files
                self.files = floor_unbound_files.Files(self.reading, self.changes, trace=self._trace, on_change=on_change)
        except Exception as error:
            self._trace({'type': 'floorUnbound', 'event': 'unavailable', 'error': f'{type(error).__name__}'[:80]})
        return self.files

    def chosen(self, kind, path):
        """The settings file the panel chose (workbench.checked_settings_chosen): written, or read and asked about."""
        if self.files is not None:
            (self.files.save if kind == 'settingsSave' else self.files.load)(path)

    def note(self, payload):
        """Every script message: the sender's own word on its install (Changes.note)."""
        if self.changes is not None:
            self.changes.note(payload)

    # ---- the page

    def page(self):
        """The page as this launch's changes leave it (the .pyw's settings_page), or as read."""
        if self.changes is None and self.files is None:
            return self.view
        try:
            import floor_settings
            view = floor_settings.page_view(self.reading, change=self.changes) or self.view
            self._follow(view)
            if self.files is not None and isinstance(view, dict) and view.get('state') == 'read':
                view = dict(view, files={'restore': self.files.restoring, 'notice': self.files.notice})
            back = self.keep.view() if self.keep is not None and self.changes is not None else None
            if back is not None and isinstance(view, dict) and view.get('state') == 'read':
                view = dict(view, putBack=back)
            return view
        except Exception:
            return self.view

    def action(self, name, value):
        """The page's floorSetting (a pick: {id, to, from}) and floorSettingsBack (Put back / Leave them); True when the
        name was one of them, whether or not anything could be done."""
        if name == 'floorSetting':
            if self.changes is not None:
                self.changes.ask(value)
            return True
        if name == 'floorSettingsBack':
            # (first the answer to a settings file's "Restore these?": {do: 'restore' | 'cancel', seq})
            if self.files is not None and self.files.answer(value):
                return True
            if self.changes is not None and self.keep is not None:
                self.keep.message(value)
            return True
        return False
