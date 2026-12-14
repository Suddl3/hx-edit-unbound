"""Mac phase 2, slice 2-4: unconfirmed uploads and the connection, as tone_view.js does them in navigation mode
(pendingTransfer, orphanTransfer, quarantined, connectionChanged on toneDeviceChange, queuedClose). A device change or
an upload HX Edit does not confirm holds the session (no new edit until End or Close); a Close that arrives while
another step runs is run after it. On the Mac a preview whose connection changed is released by name, as recovery
does it, never through its transfer: with the Floor gone the IR list reads empty, and after a replug the IR controller
may be a new one."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from threading import Event
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'tone_view.js').read_text(encoding='utf-8').replace("\\'", "'")


def body_of(name, source=TONE):
    """The text of a function inside installToneMac, from its line to the next function at the same indent."""
    start = source.index(name)
    following = source.find('\n  function ', start + len(name))
    following_async = source.find('\n  async function ', start + len(name))
    ends = [value for value in (following, following_async) if value > 0]
    return source[start:min(ends) if ends else len(source)]


@unittest.skipUnless(NODE, 'node is not installed')
class ThePieces(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    # --- toneDeviceChange (tone_view.js connectionChanged) ---
    def test_a_newer_generation_invalidates_and_holds_a_preview(self):
        result = self.run_js(r'''
const last = {generation: 3, present: true};
result.old = toneConnectionChange(last, {generation: 3, ready: true, present: true}, null);
result.bad = toneConnectionChange(last, {generation: 'x'}, null);
result.none = toneConnectionChange(last, null, null);
result.gone = toneConnectionChange(last, {generation: 4, ready: true, present: false}, {trial: null, orphan: null});
result.back = toneConnectionChange(last, {generation: 4, ready: true, present: true}, {trial: null, orphan: null});
result.notReady = toneConnectionChange(last, {generation: 4, ready: false, present: false}, null);
result.preview = toneConnectionChange(last, {generation: 4, ready: true, present: false}, {trial: {slot: 128}, orphan: null});
result.orphan = toneConnectionChange(last, {generation: 4, ready: true, present: true}, {trial: null, orphan: {slot: 128}});
''')
        self.assertEqual((result['old'], result['bad'], result['none']), ({'kind': 'ignore'},) * 3)
        self.assertEqual(result['gone'], {'kind': 'changed', 'present': False, 'quarantine': False,
                                          'note': 'Device unavailable. Browsing is still available.'})
        self.assertEqual(result['back'], {'kind': 'changed', 'present': True, 'quarantine': False,
                                          'note': 'Connection refreshed. Select a NAM block to audition.'})
        self.assertFalse(result['notReady']['present'])
        self.assertEqual(result['preview'], {'kind': 'changed', 'present': False, 'quarantine': True, 'note': ''})
        self.assertTrue(result['orphan']['quarantine'])
        for note in (result['gone']['note'], result['back']['note']):
            self.assertIn(note, VIEW)

    def test_generation_zero_is_the_start_baseline(self):
        result = self.run_js(r'''
result.first = toneConnectionChange({generation: -1, present: true}, {generation: 0, ready: true, present: true}, {trial: {slot: 128}});
result.down = toneConnectionChange({generation: -1, present: true}, {generation: 0, ready: false}, null);
''')
        self.assertEqual(result['first'], {'kind': 'baseline', 'present': True})
        self.assertEqual(result['down'], {'kind': 'baseline', 'present': False})
        self.assertIn('let connectionGeneration = -1;', VIEW)   # (Windows' listener starts there; the Mac's baseline)

    # --- End / Close of a preview whose connection changed: by name, as recovery ---
    def test_the_connection_end_goes_by_name(self):
        result = self.run_js(r'''
const record = {dsp: 0, block: 'block4', originalSlot: 3};
const seen = extra => Object.assign({offline: false, read: true, holds: true, empty: false, record,
  selected: {dsp: 0, block: 'block4', slot: 128}}, extra);
result.offline = toneConnectionEndStep(seen({offline: true, read: false, holds: false, empty: true}));
result.unread = toneConnectionEndStep(seen({read: false, holds: false, empty: true}));
result.gone = toneConnectionEndStep(seen({holds: false, empty: true}));
result.taken = toneConnectionEndStep(seen({holds: false, empty: false}));
result.restore = toneConnectionEndStep(seen({}));
result.moved = toneConnectionEndStep(seen({selected: {dsp: 0, block: 'block4', slot: 9}}));
result.other = toneConnectionEndStep(seen({selected: {dsp: 1, block: 'block4', slot: 128}}));
result.none = toneConnectionEndStep(seen({selected: null}));
''')
        self.assertEqual(result['offline'], {'kind': 'offline'})
        self.assertEqual(result['unread'], {'kind': 'unread'})
        self.assertEqual(result['gone'], {'kind': 'gone'})
        self.assertEqual(result['taken']['kind'], 'taken')
        self.assertIn(result['taken']['notice'], VIEW)
        self.assertEqual(result['restore'], {'kind': 'restore'})
        self.assertEqual(result['moved'], {'kind': 'release'})
        self.assertEqual((result['other'], result['none']), ({'kind': 'away'}, {'kind': 'away'}))

    # --- the list-read guard: an empty IR list is not "the preview is gone" ---
    def test_an_unread_list_never_ends_a_preview(self):
        result = self.run_js(r'''
result.giveBack = toneGiveBack({ours: false, empty: true, unread: true, same: true, slot: 128, preview: 128, original: 3});
result.giveBackRead = toneGiveBack({ours: false, empty: true, unread: false, same: true, slot: 128, preview: 128, original: 3});
result.detachedWait = toneDetachedStep({ours: false, empty: true, unread: true, expired: false});
result.detachedLate = toneDetachedStep({ours: false, empty: true, unread: true, expired: true});
result.detachedAway = toneDetachedStep({ours: false, empty: true, unread: true, expired: true, away: true});
result.detachedRead = toneDetachedStep({ours: false, empty: true, unread: false, expired: true});
result.oursUnread = toneDetachedStep({ours: true, empty: false, unread: true, use: 'unused'});
''')
        self.assertEqual(result['giveBack']['kind'], 'stay')
        self.assertEqual(result['giveBack']['reason'], 'list-unread')
        self.assertEqual(result['giveBackRead']['kind'], 'gone')
        self.assertEqual(result['detachedWait'], {'kind': 'wait'})
        self.assertEqual((result['detachedLate']['kind'], result['detachedLate']['reason']), ('retained', 'list-unread'))
        self.assertEqual(result['detachedAway'], {'kind': 'away'})
        self.assertEqual(result['detachedRead'], {'kind': 'done'})
        self.assertEqual(result['oursUnread'], {'kind': 'clear'})   # (a name read is a list read)

    # --- an upload HX Edit did not confirm (orphanTransfer) ---
    def test_the_orphan_notices(self):
        result = self.run_js(r'''
result.own = toneOrphanNotice({slot: 128, holds: true, empty: false, ended: false});
result.empty128 = toneOrphanNotice({slot: 128, holds: false, empty: true, ended: false});
result.other128 = toneOrphanNotice({slot: 128, holds: false, empty: false, ended: false});
result.kept = toneOrphanNotice({slot: 11, holds: true, empty: false, ended: false});
result.keptEnded = toneOrphanNotice({slot: 11, holds: true, empty: false, ended: true});
result.empty11 = toneOrphanNotice({slot: 11, holds: false, empty: true, ended: false});
result.other11 = toneOrphanNotice({slot: 11, holds: false, empty: false, ended: true});
''')
        self.assertEqual(result['own'], 'User IR 128 holds the preview HX Edit did not confirm. It is marked as ours, so the next preview replaces it.')
        self.assertEqual(result['empty128'], "HX Edit did not finish the preview's upload: User IR 128 is empty.")
        self.assertEqual(result['other128'], 'User IR 128 holds something else now, so it was left as it is.')
        # (Windows' words, tone_view.js restoreBoundPreview and run's End)
        self.assertEqual(result['kept'], 'No preview is active. The completed library upload remains in User IR 11.')
        self.assertEqual(result['keptEnded'], 'Preview ended. The completed library upload remains in User IR 11.')
        self.assertIn('No preview is active. The completed library upload remains in User IR ${slot}.', VIEW)
        self.assertIn('Preview ended. The completed library upload remains in User IR ${permanent}.', VIEW)
        self.assertEqual(result['empty11'], 'HX Edit did not finish the upload to User IR 11: it is empty.')
        self.assertEqual(result['other11'], 'User IR 11 holds something else now, so it was left as it is.')

    # --- what the page is told ---
    def test_the_page_shows_the_quarantine(self):
        result = self.run_js(r'''
const state = extra => Object.assign({id: 1, version: 5, bound: true, label: 'L', blockSlot: 3, ends: 0}, extra);
result.offline = toneLibraryTarget(state({trial: {slot: 128, byName: true}, quarantine: true, offline: true}));
result.back = toneLibraryTarget(state({trial: {slot: 128, byName: true}, quarantine: true, offline: false}));
result.orphan = toneLibraryTarget(state({orphan: {slot: 128}, quarantine: true}));
result.retained = toneLibraryTarget(state({trial: {slot: 128}, retained: 'Kept.'}));
result.note = toneLibraryTarget(state({bound: false, connectionNote: 'Device unavailable. Browsing is still available.'}));
result.plain = toneLibraryTarget(state({bound: false}));
''')
        for key in ('offline', 'back', 'orphan', 'retained'):
            self.assertTrue(result[key]['quarantined'], key)
            self.assertFalse(result[key]['bound'], key)
            self.assertTrue(result[key]['preview'], key)
        self.assertEqual(result['offline']['text'], 'The Floor was disconnected while this preview was playing. '
                         'Reconnect it, then press Close: the block gets its own capture back.')
        self.assertEqual(result['back']['text'], "The Floor's connection changed while this preview was playing. "
                         'Press Close: the block gets its own capture back.')
        self.assertEqual(result['orphan']['text'], 'Preview cleanup needs attention. No new block will be changed.')
        self.assertIn(result['orphan']['text'], VIEW)
        self.assertEqual(result['retained']['text'], 'Kept.')
        self.assertEqual(result['note']['text'], 'Device unavailable. Browsing is still available.')
        self.assertFalse(result['note']['quarantined'])
        self.assertEqual(result['plain']['text'], 'Select a NAM block to audition.')

    def test_the_busy_sentence_is_windows(self):
        self.assertIn("'HX Edit is still finishing the previous preview step. Try again in a moment.'", VIEW)
        self.assertIn("'HX Edit is still finishing the previous preview step. Try again in a moment.'", TONE)


class TheWiring(unittest.TestCase):
    def test_the_device_change_touches_no_native_call(self):
        listen = body_of('function listenConnection(')
        self.assertIn("recv('toneDeviceChange'", listen)
        self.assertIn('toneConnectionChange(connection,', listen)
        self.assertIn('contextVersion++', listen)
        self.assertIn('selectedController = NULL', listen)
        self.assertIn('connectionLost(', listen)
        # (Frida's message thread: JS state only, as connectionChanged says on Windows)
        for native in ('main(', 'nam.', 'readSelected(', 'bounds(', 'undoIndex('):
            self.assertNotIn(native, listen)
        lost = body_of('function connectionLost(')
        for native in ('main(', 'nam.', 'readSelected(', 'undoIndex('):
            self.assertNotIn(native, lost)
        self.assertIn('\n  listenConnection();\n  listenCommands();', TONE)

    def test_hx_edits_device_change_quarantines_a_preview(self):
        notified = body_of('macAttach(at(\'__ZN27HXModelSelectViewController23handleEdLibNotification')
        self.assertIn("event === 'EditBuffer_TargetDeviceChanged'", notified)
        self.assertLess(notified.index("'EditBuffer_TargetDeviceChanged'"), notified.index('requestCleanup(state, event'))
        self.assertIn('connectionLost(state', notified)

    def test_no_automatic_end_while_quarantined(self):
        watch = body_of('function watchPreview(')
        self.assertIn('state.quarantine', watch.split('\n')[1])
        lost = body_of('function connectionLost(')
        self.assertIn('state.cleanup = null', lost)
        self.assertIn('byName = true', lost)

    def test_new_edits_are_refused_while_quarantined(self):
        operate = body_of('async function operate(')
        self.assertIn('state.quarantine', operate)
        self.assertIn('toneQuarantineText(state)', operate)

    def test_a_preview_whose_connection_changed_is_released_by_name(self):
        restore = body_of('async function restore(')
        self.assertIn('trial.byName', restore)
        self.assertIn('releaseByName(state, request, trial)', restore)
        by_name = body_of('async function releaseByName(')
        self.assertIn('toneConnectionEndStep(', by_name)
        self.assertIn('nam.releaseLeftoverPreview(', by_name)
        self.assertIn('nam.slotName(AUDITION_SLOT)', by_name)
        self.assertNotIn('nam.previewName(', by_name)          # (never through the transfer)
        self.assertIn('endTrial(state, true)', by_name)         # (away: the record stays for recovery)
        end = body_of('function endTrial(')
        self.assertIn('if (!keepRecord) forgetPreview()', end)

    def test_the_list_read_guard_is_fed(self):
        self.assertIn('unread', body_of('async function restore('))
        self.assertIn('unread', body_of('async function releaseDetached('))
        self.assertIn('nam.slotName(state.originalSlot)', body_of('async function restore('))

    def test_an_unconfirmed_upload_is_kept_as_an_orphan(self):
        upload = body_of('async function upload(')
        self.assertIn('state.orphan = {slot, transfer}', upload)
        self.assertIn('state.quarantine = true', upload)
        self.assertIn('`HX Edit did not confirm the import. Check User IR ${slot} before retrying.`', upload)
        unconfirmed = upload[upload.index('if (loaded)'):]
        self.assertLess(unconfirmed.index('nam.release(transfer)'), unconfirmed.index('state.orphan'))   # (finishTransfer)
        self.assertNotIn('if (!audition) await main(() => nam.release(transfer));', upload)
        operate = body_of('async function operate(')
        self.assertIn('settleOrphan(state', operate)
        settle = body_of('function settleOrphan(')
        self.assertIn('toneOrphanNotice(', settle)
        self.assertIn('ownPreview(', settle)

    def test_a_close_during_another_step_runs_after_it(self):
        listen = body_of('function listenCommands(')
        self.assertIn("request.action === 'close' && !active.queuedClose", listen)
        self.assertIn('active.queuedClose = request', listen)
        self.assertIn("error: TONE_BUSY", listen)
        self.assertIn("'This TONE3000 selection is no longer active.'", listen)
        self.assertIn('runQueued(state)', body_of('async function operate('))
        self.assertIn('runQueued(state)', body_of('async function autoEnd('))
        queued = body_of('function runQueued(')
        self.assertIn('state.busy = true', queued)
        self.assertIn('operate(state, request)', queued)

    def test_the_traces_carry_no_names(self):
        for reason in ('connection-change', 'preview-quarantine', 'close-queued'):
            self.assertIn(f"reason: '{reason}'", TONE)
        for line in TONE.splitlines():
            if any(f"reason: '{reason}'" in line for reason in ('connection-change', 'preview-quarantine', 'close-queued')):
                self.assertNotIn('name', line.replace('reason', ''))


class TheHost(unittest.TestCase):
    def test_the_mac_host_posts_tone_device_changes(self):
        import sys
        sys.path.insert(0, str(SRC))
        import floor_host_macos
        library = Mock()
        library.folder = ROOT / 'tests'
        host = floor_host_macos.MacFloorHost.__new__(floor_host_macos.MacFloorHost)
        host.workspace, host.library, host.watch_factory = ROOT / 'tests', library, Mock()
        host.navigation = None
        script = Mock()
        host.attach(script, Event())
        host.navigation.connection_changed({'generation': 1, 'ready': True, 'present': False})
        self.assertEqual([call.args[0]['type'] for call in script.post.call_args_list],
                         ['toneDeviceChange', 'hostDeviceChange'])


if __name__ == '__main__':
    unittest.main()
