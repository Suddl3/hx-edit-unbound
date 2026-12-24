"""The Floor's capture store on the Mac (docs/MAC-PLAN.md, slice 8-4), as the .pyw has it.

The .pyw runs the store's queue before HX Edit starts and again once it has closed (run_launch_store_session, on the
Floor's USB link, one link at a time), shows the store's state on the library pages (library_store, store_shown), and,
while HX Edit is open, sends and removes captures at once through HX Edit's own link (floor_store_live.LiveStore over
floor_store_live.js). This is the same for the Mac launcher: its USB link is the libusb one the firmware question uses
(floor_firmware_macos.find_floor / open_link), and its sender floor_link_macos.js's installFloorStoreLiveMac, behind the
same exports. Nothing here raises into the launch: whatever fails is a line in trace.log.
"""

import os
from pathlib import Path
import threading
import time

from floor_settings_macos import LINK_HEAD, LINK_SCRIPTS, SETTINGS_BODY

LET_GO = 1.5            # (the .pyw's wait at the close: HX Edit's process lets the USB interface go as it ends)
CLICK_WAIT = 34.0       # (the .pyw's: a click's converter check or its session through HX Edit, waited for at the close)
FLOOR_JOB_WAIT = 5.0    # (the .pyw's: the close's store session waits this long for another Floor job)
STORE_ACTIONS = ('storeSend', 'storeRemove', 'storeList', 'storeRemoveNumber')

# The store's sender through HX Edit's link (after LINK_HEAD: floorLinkGate, floorLinkMac, floorLinkFault), with the
# exports LiveStore calls (floor_store_status / _request / _pause / _users) as the .pyw installs them: a Remove's
# presets from namView.storeUsers with the edit buffer's reader (targetBinding.peekValue, when the binding is in).
STORE_INSTALL = (
    "let floorStoreLive = null;\n"
    "try { floorStoreLive = installFloorStoreLiveMac({link: floorLinkMac, busy: () => namView.floorStoreBusy(),"
    " pause: (on, seconds) => namView.setFloorStorePause(on, seconds), gate: floorLinkGate});"
    " send({type: 'floorStoreLive', event: 'ready'}); }"
    " catch (error) { send({type: 'floorStoreLive', event: 'unavailable',"
    " error: floorLinkFault || String(error.message)}); }\n"
    "if (typeof rpc !== 'undefined') rpc.exports = Object.assign(rpc.exports || {},"
    " floorStoreLiveExports(() => floorStoreLive, (number, variant) => namView.storeUsers(number, variant,"
    " targetBinding ? (dsp, place, key) => targetBinding.peekValue(namView.editBuffer(), dsp, place, key) : null)));\n")
# A Floor without a store this editor writes: nothing is installed, the exports answer "unavailable" (the .pyw's)
STORE_ABSENT = (
    "let floorStoreLive = null;"
    " send({type: 'floorStoreLive', event: 'unavailable', error: 'no capture store on this Floor'});\n"
    "if (typeof rpc !== 'undefined') rpc.exports = Object.assign(rpc.exports || {},"
    " floorStoreLiveExports(() => floorStoreLive));\n")


def link_script(root, store=None, settings=None):
    """What compose_script adds (floor_link): the link's scripts and one install of the link, with the store's sender
    (store: a FloorStoreMac) and the settings' (settings: a FloorSettingsMac, when changing); None when neither."""
    store_part = store.script_install() if store is not None else ''
    settings_part = SETTINGS_BODY if settings is not None and settings.changing() else ''
    if not store_part and not settings_part:
        return None
    return {'texts': [(Path(root) / name).read_text(encoding='utf-8') for name in LINK_SCRIPTS],
            'install': LINK_HEAD + store_part + settings_part}


class FloorStoreMac:
    """This launch's capture store. floor: the Floor's answer (floor_firmware_macos.detect), or None; libusb: the copy's
    libusb, as the question used it; firmware_tools: CONVERTER.parent; trace: launch_core.trace's kind; job: the one
    Floor job lock while HX Edit runs (the .pyw's FLOOR_JOB, shared with the Floor settings' changes)."""

    def __init__(self, floor, *, libusb, firmware_tools, trace, job=None, transport_factory=None, sleep=time.sleep):
        self.floor, self.libusb, self.firmware_tools = floor, libusb, firmware_tools
        self.trace, self.sleep = trace, sleep
        self.job = job or threading.Lock()
        self.transport_factory = transport_factory or self.transport
        self.session = None             # this launch's store session (floor_capture_store.SessionReport), when one ran
        self.live = None                # floor_store_live.LiveStore, once HX Edit's script runs
        self.library = self.notice = None   # (for the self-check's line on the page: attach)

    def _trace(self, line):
        try:
            self.trace(line)
        except Exception:
            pass

    # -- the store sessions before and after HX Edit -----------------------------------------------------------------
    def transport(self):
        """The Floor's librarian service on the Mac's libusb link, opened at the first request (a session with nothing
        to do opens nothing)."""
        import floor_capture_store
        import floor_firmware_macos
        libusb = self.libusb
        return floor_capture_store.PrelaunchTransport(
            self.firmware_tools, find=lambda: floor_firmware_macos.find_floor(libusb),
            opener=floor_firmware_macos.open_link, link_timeout=floor_capture_store.SESSION_LINK_TIMEOUT)

    def launch_session(self, library=None, closing=False, run=None):
        """The .pyw's run_launch_store_session on the Mac's link: only when something is queued (or, on a Floor whose
        store holds Lite or Pedal captures, its LIST at every start); kept in self.session and traced without names.
        Never raises (but KeyboardInterrupt / SystemExit); returns the session's report or None."""
        floor = self.floor
        try:
            from floor_reference import store_session_wanted
            if not store_session_wanted(floor_reference=True, firmware=floor):
                return None
            if library is None:
                from nam_library import Library
                library = Library()
            if run is None:
                from floor_capture_store import run_store_session as run
            import floor_firmware
            tools, transport = self.firmware_tools, self.transport_factory()
            if closing:
                from floor_capture_store import CLOSE_WATCHDOG
                report = run(floor, library, firmware_tools=tools, watchdog=CLOSE_WATCHDOG, transport=transport)
            elif os.environ.get('HX_UNBOUND_LIVE_SELF_CHECK') == '1':
                report = run(floor, library, firmware_tools=tools, read_anyway=True, requeue=False, transport=transport)
            elif floor_firmware.lite_store(floor) or floor_firmware.pedal_store(floor):
                report = run(floor, library, firmware_tools=tools, read_anyway=True, transport=transport)
            else:
                report = run(floor, library, firmware_tools=tools, transport=transport)
            if report is None:
                return None
            self.session = report
            counts = {}
            for _, _, status in report.results:
                counts[status] = counts.get(status, 0) + 1
            self._trace({'type': 'startup', 'event': 'floor-store-close' if closing else 'floor-store', 'results': counts,
                         'listed': None if report.listed is None else len(report.listed), 'watchdog': report.watchdog,
                         'seconds': round(report.seconds, 1), 'requests': report.requests, 'arms': report.arms,
                         'lockUnconfirmed': report.lock_unconfirmed, 'workerAlive': report.worker_alive})
            return report
        except BaseException as error:
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
            self._trace({'type': 'startup', 'event': 'floor-store-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
            return None

    def close(self, library=None):
        """Once HX Edit has closed (the .pyw's close_floor_jobs and run_floor_jobs(closing=True)): a click still running is
        waited for (CLICK_WAIT), nothing when a send window has the link, then HX Edit's link let go and the queue run
        once more under the Floor job lock. Returns the session's report, or None. Never raises."""
        try:
            if getattr(self.floor, 'store', None) is None and getattr(self.floor, 'store_update', None) is None:
                return None
            import floor_capture_store
            end = time.monotonic() + CLICK_WAIT
            for thread in threading.enumerate():
                if thread.name == floor_capture_store.QUEUE_THREAD and thread.is_alive() and thread is not threading.current_thread():
                    thread.join(max(0.0, end - time.monotonic()))
            import floor_send
            if floor_send.HANDED_OVER or floor_send.window_running():
                return None
            if not self.job.acquire(timeout=FLOOR_JOB_WAIT):
                self._trace({'type': 'floorLook', 'event': 'skipped',
                             'why': 'another Floor job has the link; the queue waits for the next start'})
                return None
            try:
                self.sleep(LET_GO)
                return self.launch_session(library, closing=True)
            finally:
                self.job.release()
        except Exception as error:
            self._trace({'type': 'startup', 'event': 'floor-store-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
            return None

    # -- the library pages ---------------------------------------------------------------------------------------------
    def shown(self):
        """Whether the library pages show the store's parts (the .pyw's store_shown)."""
        import floor_firmware
        return floor_firmware.store_shown(self.floor)

    def library_store(self):
        """The .pyw's library_store(live_store): (state, words); with the live sender, whether Send / Remove go at once,
        the store with its last LIST, and on a Lite-store Floor each Lite version's state and blocks."""
        import floor_firmware
        floor, live = self.floor, self.live
        state, words = floor_firmware.store_status(floor)
        if live is None:
            return (state, words)
        listed, source = live.listing(self.session)
        lite = floor_firmware.lite_store(floor)
        import focus_view
        focus_view.set_store_captures(lite, listed, pedal=floor_firmware.pedal_store(floor))
        shown = getattr(floor, 'store', None) if state == 'ready' or lite else None
        result = (state, words, bool(live.offered), (shown, listed, source, getattr(live, 'list_problem', None)))
        if lite:
            result += ({variant: (*floor_firmware.lite_store_status(floor, variant),
                                  list(floor_firmware.store_blocks(floor, variant)))
                        for variant in ('original', 'light16', 'light14', 'pedal')},)
        return result

    # -- one amp, one number (slice 9-4): only on a Floor whose 0x4f says its store keeps every version ------------------
    def migrate_amps(self, library):
        """v0.10.0 copies give their amp its number, once this launch's store session is over (the .pyw's, at its start)."""
        try:
            import floor_firmware
            if library is not None and floor_firmware.version_store(self.floor):
                import floor_amps
                self._trace({'type': 'amps', 'event': 'migrated', 'rows': floor_amps.migrate(library)})
        except Exception as error:
            self._trace({'type': 'amps', 'event': 'migrate-failed', 'error': f'{type(error).__name__}'})

    def amps_view(self, library):
        """The .pyw's amps_view: the library page's amps, and the numbers the Version row's rule goes by (unread: refused);
        None on every other Floor, whose page stays as it was."""
        try:
            import floor_firmware
            import focus_view
            focus_view.set_version_captures(None)
            if library is None or not floor_firmware.version_store(self.floor):
                return None
            import floor_amps
            live, session = self.live, self.session
            summary = getattr(live, 'summary', None)
            if summary is None:
                summary = getattr(session, 'summary', None)
            focus_view.set_version_captures(summary, version_floor=True)
            listed = live.listing(session)[0] if live is not None else getattr(session, 'listed', None)
            names = {**(getattr(session, 'amp_names', None) or {}), **(getattr(live, 'amp_names', None) or {})}
            return floor_amps.amps_view(library, self.floor, summary, listed, names=names)
        except Exception as error:
            self._trace({'type': 'amps', 'event': 'view-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
            return None

    def amp_action(self, do, identity, request, library, notice, tell):
        """The amp page's asks as workbench.checked_amp let them through (the .pyw's amp_action): Send, Take off, Change
        number at once through HX Edit's link, else queued for the close or the next start; Cancel; who plays a number.
        notice(words): the page's line; tell(kind, data): its send dialog (workbench.show_session)."""
        import floor_firmware
        if not floor_firmware.version_store(self.floor):
            return
        import floor_amps
        import floor_store_live
        live = self.live if self.live is not None and self.live.installed is True else None
        if do == 'ampUsers':
            def ask():
                users = (floor_store_live.AmpSender(live).users(request['num'], self.floor) if live is not None
                         else {'state': 'unknown', 'presets': []})
                tell('ampUsers', {'num': request['num'], **users})
            threading.Thread(target=ask, daemon=True, name='amp-users').start()
            return
        if do == 'ampCancel':
            floor_amps.cancel(library, identity)
            return
        outcome = lambda said: tell('ampDone', {'id': identity, **said})
        asked = {'do': {'ampSend': 'send', 'ampOff': 'off', 'ampMove': 'move'}[do], **request}
        if live is not None:
            floor_store_live.AmpSender(live).click(library, identity, asked, self.floor, notice, outcome=outcome)
        else:
            floor_store_live.amp_queued(self.live, library, identity, asked, self.floor, notice, outcome)

    def view_options(self):
        """What nam_view.js reads of the store (the .pyw's storeShown, and storeModels on a Floor with a store: the record
        of opened presets keeps the store numbers they play, and a Remove can say which use it)."""
        import floor_firmware
        options = {'storeShown': self.shown()}
        if floor_firmware.lite_store(self.floor):
            # (slice 9-2, the .pyw's: a NAM block's Model is a store number there, never a User IR slot; and the blocks
            # that play each version, smallest first)
            options['liteStore'] = True
            options['storeBlocks'] = {variant: list(floor_firmware.store_blocks(self.floor, variant))
                                      for variant in ('original', 'light16', 'light14', 'pedal')}
        elif floor_firmware.pedal_store(self.floor):
            options['pedalStore'] = True             # (the NAM Pedal block's only; the Lite blocks keep User IR slots)
        if floor_firmware.store_models(self.floor):
            options['storeModels'] = list(floor_firmware.store_models(self.floor))
        return options

    def tell_panes(self):
        """The Workbench's and Focus Mode's captures are store numbers on such a Floor from the start (the .pyw's
        set_store_captures right after the question; slice 9-2): before their options are made. Its LIST comes later
        (library_store)."""
        import floor_firmware
        import focus_view
        focus_view.set_store_captures(floor_firmware.lite_store(self.floor), pedal=floor_firmware.pedal_store(self.floor))

    # -- while HX Edit is open -----------------------------------------------------------------------------------------
    def script_install(self):
        """The sender's install: only on a Floor that reported a store this editor writes (the .pyw's condition)."""
        floor = self.floor
        if getattr(floor, 'source', None) == 'floor' and getattr(floor, 'store', None) is not None:
            return STORE_INSTALL
        return STORE_ABSENT

    def attach(self, exports, detached, *, library=None, notice=None):
        """The script runs: LiveStore over its exports (exports(name, *args)), as the .pyw makes it. None without a
        Floor (an HX Stomp launch)."""
        if self.floor is None:
            return None
        self.library, self.notice = library, notice
        try:
            from floor_store_live import LiveStore
            self.live = LiveStore(exports, detached, job_lock=self.job, trace=self._trace)
        except Exception as error:
            self.live = None
            self._trace({'type': 'floorStoreLive', 'event': 'attach-failed', 'error': f'{type(error).__name__}: {error}'[:200]})
        return self.live

    def attach_preview(self, preview):
        """TONE3000's card (TonePreview, slice 8-5): its Put on Floor through the live sender, and the store's last whole
        LIST for its "→ Model N" and the look's names (floor_store.set_store_list), as the .pyw hands them. Without the
        live sender the preview stays as it was (its Put on Floor queues for the close, as a launch without the script)."""
        live = self.live
        if live is None or preview is None:
            return
        listing = lambda: live.listing(self.session)[0]
        preview.live_store = live
        preview.store_listing = listing
        try:
            import floor_store
            floor_store.set_store_list(listing)
        except Exception as error:
            self._trace({'type': 'floorStoreLive', 'event': 'store-list-unavailable', 'error': f'{type(error).__name__}'[:80]})

    def note(self, payload):
        """Every script message: the sender's word on its install (LiveStore.note), and the self-check the .pyw runs on
        its ready when HX_UNBOUND_LIVE_SELF_CHECK=1."""
        live = self.live
        if live is None or not isinstance(payload, dict):
            return
        live.note(payload)
        if (payload.get('type') == 'floorStoreLive' and payload.get('event') == 'ready' and self.library is not None
                and os.environ.get('HX_UNBOUND_LIVE_SELF_CHECK') == '1'):
            def checked():
                line = live.self_check_result or {}
                if self.notice is not None:
                    self.notice(f"Live store self-check: {line.get('status')}, through HX Edit "
                                f"{line.get('live')} of {line.get('total')}, at the start {line.get('start')}")
            live.self_check(self.library, self.floor, getattr(self.session, 'listed', None), checked)

    def library_action(self, value, library, notice, redraw):
        """The library page's store actions, as the .pyw's workbench_action 'library' routes them: Send / Remove capture to
        Floor (at once through HX Edit, else queued: floor_store_live.click), the Floor view's store read and its Remove
        by number. notice(words): the page's line; redraw(): the page drawn again. True when the action was the store's
        (handled or refused), False for the library's own."""
        do = value.get('do') if isinstance(value, dict) else None
        if do not in STORE_ACTIONS:
            return False
        import floor_store_live
        import workbench
        if do == 'storeList':
            if self.live is not None:
                self.live.read_list(library, self.floor, done=redraw)
            return True
        if do == 'storeRemoveNumber':
            number = workbench.checked_store_remove(value)
            if number is not None:
                floor_store_live.remove_number(self.live, library, *number, self.floor, notice, done=redraw)
            return True
        edit = workbench.checked_library(value, library.entries())
        if edit is None:
            return True
        do, identity, choice = edit
        import nam_library
        floor_store_live.click(self.live, library, nam_library.store_key(identity, choice or 'full'),
                               'send' if do == 'storeSend' else 'remove', self.floor, notice)
        return True
