"""The Lite migration on the Mac (the .pyw's lite_migration): on a Floor whose capture store holds its Lite captures, the
Lite captures still in User IR slots are said on the Workbench's library page and moved into the store only on the
player's Review and Move. MacLayouts makes it from this launch's store and Floor host, as the Windows launcher does; the
migration itself (lite_migration_ui.LiteMigration) is the shared one. No HX Edit, no device."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))

import floor_firmware  # noqa: E402
import lite_migration_ui  # noqa: E402
import workbench  # noqa: E402
import workbench_macos  # noqa: E402


class View:
    """The Workbench's driver as the migration's parts use it: its last reading, and the library page drawn."""
    def __init__(self):
        self.state = None
        self.libraries = []
        self.notices = []

    def show_library(self, view):
        self.libraries.append(view)

    def notice(self, text):
        self.notices.append(text)


class Migration:
    """lite_migration_ui.LiteMigration as recorded: what it was made with and what it was asked."""
    made = []

    def __init__(self, library, live, firmware, **options):
        self.library, self.live, self.firmware, self.options = library, live, firmware, options
        self.changed_callback = None
        self.acts, self.statuses = [], []
        Migration.made.append(self)

    def view(self):
        return {'count': 3}

    def act(self, command):
        self.acts.append(command)

    def slot_status(self, value):
        self.statuses.append(value)


class Store:
    floor = object()
    live = object()
    session = 'the session'

    def library_store(self):
        return ('ready', '')

    def shown(self):
        return True

    def amps_view(self, library):
        return None


class Service:
    def payload_wavs(self):
        return {'c1': b'wav'}


class Host:
    navigation = type('Navigation', (), {'service': Service()})()


class Library:
    def subscribe(self, _callback):
        pass

    def entries(self):
        return {}


class TheMigrationOnTheMac(unittest.TestCase):
    def setUp(self):
        Migration.made.clear()
        self.posted, self.traced = [], []
        self.view = View()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.view, None, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None)
        for patcher in (patch.object(lite_migration_ui, 'LiteMigration', Migration),
                        patch.object(floor_firmware, 'lite_store', lambda floor: floor is Store.floor)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_it_is_made_from_this_launchs_store_and_floor_host_on_a_lite_store_floor(self):
        library = Library()
        made = self.layouts.attach_migration(Store(), Host(), library)
        self.assertIs(made, Migration.made[0])
        self.assertIs(self.layouts.migration, made)
        self.assertEqual((made.library, made.live, made.firmware), (library, Store.live, Store.floor))
        self.assertEqual(made.options['session'](), 'the session')
        self.assertEqual(made.options['payloads'](), {'c1': b'wav'})
        self.assertEqual(made.changed_callback, self.layouts._library_changed)

    def test_no_migration_on_another_floor_without_a_store_or_a_library(self):
        other = type('Other', (Store,), {'floor': object()})()
        self.assertIsNone(self.layouts.attach_migration(other, Host(), Library()))
        self.assertIsNone(self.layouts.attach_migration(None, Host(), Library()))
        self.assertIsNone(self.layouts.attach_migration(Store(), Host(), None))
        self.assertEqual((Migration.made, self.layouts.migration), ([], None))

    def test_the_library_page_draws_its_part(self):
        seen = []
        with patch.object(workbench, 'library_view', lambda *args, **kwargs: seen.append(kwargs) or {}), \
                patch.object(workbench, 'library_problem', lambda library: None):
            self.layouts.store = Store()
            self.layouts.library_view(Library())
            self.layouts.attach_migration(Store(), Host(), Library())
            self.layouts.library_view(Library())
        self.assertEqual([kwargs['migration'] for kwargs in seen], [None, {'count': 3}])

    def test_review_and_move_go_to_the_migration_only_as_the_page_may_ask_them(self):
        self.layouts.library = Library()
        migration = self.layouts.attach_migration(Store(), Host(), self.layouts.library)
        for command in ('review', 'move', 'shutdown'):
            self.layouts._library_request({'do': 'liteMigration', 'value': command}, True)
        allowed = [c for c in ('review', 'move', 'shutdown') if c in lite_migration_ui.COMMANDS]
        self.assertEqual(migration.acts, allowed)
        self.assertNotIn('shutdown', migration.acts)

    def test_a_slot_check_asked_from_the_review_hears_its_progress(self):
        migration = self.layouts.attach_migration(Store(), Host(), Library())
        self.layouts.migration_note({'type': 'automaticSlotStatus', 'state': 'complete'})
        self.layouts.migration_note({'type': 'toneTrace', 'reason': 'slot-check', 'stage': 'check-all-unavailable'})
        self.layouts.migration_note({'type': 'toneTrace', 'reason': 'slot-check', 'stage': 'held'})
        self.assertEqual(migration.statuses, [{'type': 'automaticSlotStatus', 'state': 'complete'},
                                              {'state': 'check-all-unavailable'}])
        self.assertTrue(migration.options['check_slots']())
        self.assertEqual(self.posted[-1], ('checkSlots', {}))

    def test_slot_names_and_total_come_from_the_workbenchs_last_reading(self):
        migration = self.layouts.attach_migration(Store(), Host(), Library())
        self.view.state = {'captures': [{'slot': 7, 'name': 'Plexi'}], 'otherCaptures': [{'slot': 9, 'name': 'X'}],
                           'irs': [{'slot': 12}, {'slot': 128}]}
        self.assertEqual(migration.options['names'](), {7: 'Plexi', 9: 'X'})
        self.assertEqual(migration.options['slot_total'](), 3)
        self.view.state = None
        self.assertEqual((migration.options['names'](), migration.options['slot_total']()), ({}, None))


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.source = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')

    def test_the_migration_is_attached_before_the_library_view(self):
        self.assertLess(self.source.index('layouts.attach_migration(store_now, floor, floor.library)'),
                        self.source.index('layouts.attach_library(floor.library)'))

    def test_every_message_reaches_it_after_the_floor_host(self):
        host = self.source.index('floor_handled = floor is not None and floor.receive(payload)')
        note = self.source.index('layouts.migration_note(payload)')
        self.assertLess(host, note)
        self.assertLess(note, self.source.index('if floor_handled and kind not in TRACED:'))


if __name__ == '__main__':
    unittest.main()
