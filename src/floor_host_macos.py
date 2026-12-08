"""The slot check's host on macOS (slice 6-1): what start-hx-edit-nam.pyw's navigation mode gives nam_view.js and the
slot check, minus what only tone_view.js, the Workbench or Focus Mode read. Floor memory (floor_memory.py) is read at
launch and kept from the view's messages; NavigationHost prepares the export files, checks what comes back and posts
hostDeviceChange (and, since slice 2-4, toneDeviceChange) from IOKit's connection watch (device_watch_macos.py). All
device I/O stays in HX Edit."""
from uuid import uuid4

from device_connection_watch import ConnectionWatch
import device_watch_macos
from floor_memory import FloorMemory
from navigation_host import NavigationHost

# The slot check as the Windows navigation mode connects it (plus a fresh `request` per launch).
SLOT_CHECK_CONFIG = {'repeat': True, 'automatic': True, 'requireHostMonitor': True}
# Recorded in trace.log as they come (structural fields; names and paths are dropped), as the .pyw records them.
TRACED = {'automaticSlotStatus', 'floorInventoryPresentation', 'libraryConnectionGuard', 'librarySlotEvidenceResult'}
PRIVATE = {'name', 'names', 'path', 'paths', 'file', 'files', 'text', 'entries', 'contentId', 'token', 'request'}


def mac_watch(deliver, presence):
    return ConnectionWatch(deliver, api=device_watch_macos.MacNotifications(), presence=presence)


class MacFloorHost:
    def __init__(self, workspace, *, library=None, record=None, watch_factory=mac_watch):
        if library is None:
            from nam_library import Library
            library = Library()
        self.workspace, self.library = workspace, library
        self.memory = FloorMemory(library.folder)
        self.record = record or (lambda _line: None)
        self.watch_factory = watch_factory
        self.navigation = None

    def view_options(self):
        """What nam_view.js reads from its launch options for the slot check and Floor memory."""
        return {'nativeDiscovery': True, 'payloadMetadata': self.library.payload_metadata(),
                'rememberedSlots': self.memory.slots(), 'presetUsage': self.memory.presets(),
                'favoriteSlots': self.memory.favorites()}

    def tone_options(self):
        """What tone_macos.js reads at launch: the names of the previews this editor put in User IR 128, so one found
        there is replaced without asking (slice 2-2; the .pyw's ownPreviews), and the preview left on a block by a quit
        or crash, which the next launch puts back (slice 2-3; the .pyw's leftoverPreview)."""
        return {'ownPreviews': list(self.memory.previews()), 'leftoverPreview': self.memory.preview()}

    def slot_usage(self):
        """The presets this editor has seen use each IR slot, for the library page's "On the Floor: slot 11 · 3 presets"
        (the .pyw's slot_usage)."""
        from workbench import usage_view
        return usage_view(self.memory.presets())

    def payloads_changed(self, _metadata=None):
        """TonePreview registered a capture's payload: the slot check gets the library's new metadata."""
        if self.navigation is not None:
            self.navigation.metadata_changed()

    def slot_check_config(self):
        return dict(SLOT_CHECK_CONFIG, request=uuid4().hex)

    def attach(self, script, detached):
        """Before the script loads: its messages may ask the host from the first instant. tone_macos.js listens for
        toneDeviceChange since slice 2-4 (a preview held after the Floor's connection changes)."""
        self.navigation = NavigationHost(script, self.workspace, self.library, detached,
                                         watch_factory=self.watch_factory,
                                         presence=device_watch_macos.floor_presence, tone_events=True)

    def start(self):
        """Once the hooks are in: the watch posts the first hostDeviceChange, and the slot check may start."""
        return self.navigation.start()

    def receive(self, payload):
        """A message of the view or the slot check. True when it was one of the host's."""
        kind = payload.get('type')
        handled = False
        try:
            handled = self.memory.receive(payload) or handled
            if self.navigation is not None:
                handled = self.navigation.receive(payload) or handled
        except Exception as error:     # (never raised into Frida's message thread)
            self.record({'type': 'startup', 'event': 'floor-host-failed', 'kind': kind, 'error': str(error)[:200]})
            return True
        if kind in TRACED:
            self.record({key: value for key, value in payload.items() if key not in PRIVATE})
            handled = True
        elif kind == 'floorInventory':
            self.record({'type': 'floorInventory', 'epoch': payload.get('epoch'), 'state': payload.get('state'),
                         'verifiedSlots': len(payload.get('entries') or [])})
        elif kind == 'irExportObservation':
            if payload.get('stage') in {'invalidated', 'discarded', 'slot-changed'}:
                self.record({'type': 'slotVerificationEvent', 'stage': payload.get('stage'),
                             'reason': payload.get('reason'), 'slot': payload.get('slot')})
            handled = True
        return handled

    def close(self):
        if self.navigation is not None:
            self.navigation.close()
