"""Mac phase 3, slice 3-5: the Workbench and Focus Mode on the Mac. The shared drivers (focus_view.FocusView,
workbench.WorkbenchView) run as they are, with a Mac stand-in for their pane's process (workbench_macos.MacPaneProcess:
the WKWebView pane in HX Edit's own process, reached through the script), and the Mac launcher's share of what the
Windows launcher does for the panes (workbench_macos.MacLayouts). No HX Edit, no device."""
import inspect
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
import workbench  # noqa: E402
import workbench_macos  # noqa: E402
from test_focus_view import resources  # noqa: E402


def setUpModule():
    local = patch.object(focus_view, 'LOCAL_ART', {})
    local.start()
    unittest.addModuleCleanup(local.stop)


def wait(test, seconds=3):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if test():
            return True
        time.sleep(.01)
    return False


COMMAND = ['mac-pane', '0', '/profile/Workbench WebView', 'https://app.focus.example/workbench.html',
           'app.focus.example=/app', 'models.focus.example=/models']


class TheStandIn(unittest.TestCase):
    def setUp(self):
        self.posted = []
        self.panes = workbench_macos.MacPanes(self.posted.append)

    def commands(self, kind=None):
        return [c for c in self.posted if kind is None or c['type'] == kind]

    def test_it_opens_the_page_from_the_windows_command_in_the_mac_scheme(self):
        process = self.panes.factory(COMMAND, stdin=-1, stdout=-1, encoding='utf-8', errors='replace', creationflags=0)
        self.assertEqual(self.posted, [{'pane': 'workbench', 'type': 'open', 'session': process.session,
                                        'page': 'hxpane://app.focus.example/workbench.html',
                                        'hosts': {'app.focus.example': '/app', 'models.focus.example': '/models'},
                                        'bounds': {'visible': False}}])
        self.assertIsNone(process.poll())

    def test_focus_modes_page_is_its_own_kind(self):
        command = [*COMMAND[:3], 'https://app.focus.example/focus_view.html', *COMMAND[4:]]
        self.panes.factory(command)
        self.assertEqual(self.posted[0]['pane'], 'focus')

    def test_any_other_page_is_refused(self):
        for page in ('https://app.focus.example/other.html', 'https://example.com/workbench.html', 'file:///workbench.html'):
            with self.assertRaises(OSError):
                self.panes.factory([*COMMAND[:3], page, *COMMAND[4:]])
        self.assertEqual(self.posted, [])

    def test_lines_to_the_page_carry_the_mac_scheme(self):
        process = self.panes.factory(COMMAND)
        catalog = {'models': {'HD2_X': {'picture': 'https://models.focus.example/X%20Y.png'}},
                   'captures': {'pictures': ['https://captures.focus.example/{icon}.png']},
                   'note': 'https://example.com/ stays'}
        process.stdin.write('P ' + json.dumps({'type': 'catalog', 'catalog': catalog}) + '\n')
        process.stdin.flush()
        sent = self.commands('post')[0]
        self.assertEqual((sent['pane'], sent['session']), ('workbench', process.session))
        self.assertEqual(sent['message']['catalog']['models']['HD2_X']['picture'], 'hxpane://models.focus.example/X%20Y.png')
        self.assertEqual(sent['message']['catalog']['captures']['pictures'], ['hxpane://captures.focus.example/{icon}.png'])
        self.assertEqual(sent['message']['catalog']['note'], 'https://example.com/ stays')

    def test_the_panes_place_and_close(self):
        process = self.panes.factory(COMMAND)
        process.stdin.write('C {"visible":true,"raise":true,"x":0,"y":24,"w":1456,"h":760}\n')
        process.stdin.write('C {"visible":false,"raise":false}\n')
        self.assertEqual(self.commands('bounds'), [
            {'pane': 'workbench', 'type': 'bounds', 'session': process.session, 'visible': True, 'x': 0, 'y': 24, 'w': 1456, 'h': 760},
            {'pane': 'workbench', 'type': 'bounds', 'session': process.session, 'visible': False}])
        process.stdin.write('C {"close":true}\n')
        self.assertEqual(self.commands('close'), [{'pane': 'workbench', 'type': 'close', 'session': process.session}])
        self.assertEqual(process.poll(), 0)
        self.assertEqual(list(process.stdout), [])
        with self.assertRaises(OSError):                      # (FocusView._write takes it as a pane gone)
            process.stdin.write('P {}\n')

    def test_unreadable_lines_are_dropped(self):
        process = self.panes.factory(COMMAND)
        for line in ('X {}\n', 'P not json\n', 'C [1]\n', '\n'):
            process.stdin.write(line)
        self.assertEqual(len(self.posted), 1)                 # (the open only)

    def test_events_reach_only_their_own_session_as_the_panes_lines(self):
        one, two = self.panes.factory(COMMAND), self.panes.factory(COMMAND)
        self.assertNotEqual(one.session, two.session)
        self.assertTrue(self.panes.receive({'session': one.session, 'type': 'ready'}))
        self.assertTrue(self.panes.receive({'session': two.session, 'type': 'action', 'name': 'select', 'value': {'dsp': 0}}))
        self.assertFalse(self.panes.receive({'session': 999, 'type': 'ready'}))
        self.assertFalse(self.panes.receive({'type': 'ready'}))
        one.stdin.write('C {"close":true}\n'), two.stdin.write('C {"close":true}\n')
        self.assertEqual([json.loads(line) for line in one.stdout], [{'type': 'ready'}])
        self.assertEqual([json.loads(line) for line in two.stdout], [{'type': 'action', 'name': 'select', 'value': {'dsp': 0}}])

    def test_an_error_ends_the_pane_as_the_windows_process_does(self):
        process = self.panes.factory(COMMAND)
        self.panes.receive({'session': process.session, 'type': 'error', 'value': 'The HX Edit window is unavailable.'})
        self.assertEqual([json.loads(line) for line in process.stdout],
                         [{'type': 'error', 'text': 'The HX Edit window is unavailable.'}])
        self.assertEqual(process.poll(), 0)
        self.assertEqual(self.commands('close')[-1]['session'], process.session)

    def test_the_panes_scale_is_kept_from_its_actions(self):
        # (slice 3-6: the page measures its frame in device pixels; the pane host says the window's scale with each
        # action, so the launcher can place a tool in HX Edit's points)
        process = self.panes.factory(COMMAND)
        self.assertEqual(process.scale, 1)
        self.panes.receive({'session': process.session, 'type': 'action', 'name': 'tool', 'value': {}, 'scale': 2})
        self.assertEqual(process.scale, 2)
        self.panes.receive({'session': process.session, 'type': 'action', 'name': 'tool', 'value': {}, 'scale': 'x'})
        self.panes.receive({'session': process.session, 'type': 'action', 'name': 'tool', 'value': {}, 'scale': 9})
        self.assertEqual(process.scale, 2)                     # (only 1-4 taken)
        process.stdin.write('C {"close":true}\n')
        self.assertEqual([json.loads(line)['type'] for line in process.stdout], ['action'] * 3)

    def test_wait_and_kill_close_it(self):
        process = self.panes.factory(COMMAND)
        self.assertEqual(process.wait(timeout=0.01), 0)
        process.kill()
        self.assertEqual(len(self.commands('close')), 1)      # (closed once)


class TheWorkbenchOnTheStandIn(unittest.TestCase):
    """The shared driver as it is, its process the Mac stand-in."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.posted, self.actions = [], []
        self.panes = workbench_macos.MacPanes(self.posted.append)
        self.view = workbench.WorkbenchView(resources(folder.name), process_factory=self.panes.factory,
                                            exe=workbench_macos.PANE_EXE, costs_file=None,
                                            on_action=lambda name, value: self.actions.append((name, value)))
        self.addCleanup(self.view.close)

    def of(self, kind):
        return [c for c in self.posted if c['type'] == kind]

    def test_on_and_a_place_open_the_pane_there(self):
        self.view.set_on(True)
        self.view.receive({'type': 'focusBounds', 'window': 4242, 'bounds': {'x': 0, 'y': 24, 'w': 1456, 'h': 760}})
        self.assertTrue(wait(lambda: self.of('bounds')))
        opened = self.of('open')[0]
        self.assertEqual((opened['pane'], opened['page']), ('workbench', 'hxpane://app.focus.example/workbench.html'))
        self.assertIn('app.focus.example', opened['hosts'])
        self.assertEqual(self.of('bounds')[-1], {'pane': 'workbench', 'type': 'bounds', 'session': opened['session'],
                                                 'visible': True, 'x': 0, 'y': 24, 'w': 1456, 'h': 760})

    def test_once_ready_the_page_gets_its_catalog_in_the_mac_scheme(self):
        self.view.set_on(True)
        self.view.receive({'type': 'focusBounds', 'window': 4242, 'bounds': {'x': 0, 'y': 24, 'w': 1456, 'h': 760}})
        self.assertTrue(wait(lambda: self.of('open')))
        self.panes.receive({'session': self.of('open')[0]['session'], 'type': 'ready'})
        self.assertTrue(wait(lambda: any(c['message'].get('type') == 'catalog' for c in self.of('post'))))
        catalog = next(c['message']['catalog'] for c in self.of('post') if c['message'].get('type') == 'catalog')
        text = json.dumps(catalog)
        self.assertIn('hxpane://models.focus.example/', text)
        self.assertNotIn('https://', text)                    # (no https host left)

    def test_a_click_on_the_page_comes_to_the_launcher(self):
        self.view.set_on(True)
        self.view.receive({'type': 'focusBounds', 'window': 4242, 'bounds': {'x': 0, 'y': 24, 'w': 1456, 'h': 760}})
        self.assertTrue(wait(lambda: self.of('open')))
        self.panes.receive({'session': self.of('open')[0]['session'], 'type': 'action', 'name': 'undo', 'value': None})
        self.assertTrue(wait(lambda: self.actions))
        self.assertEqual(self.actions, [('undo', None)])


class FakeView:
    """A pane's driver as MacLayouts uses it."""
    def __init__(self):
        self.calls = []
        self.page_ready = True
        self.on_ready = None
        self.costs = type('Costs', (), {'costs': {'HD2_X': 12.5}})()
        self.received = []

    def __getattr__(self, name):
        if name.startswith('checked_'):
            return lambda value: {'action': name[len('checked_'):], 'value': value} if value != 'bad' else None
        return lambda *args: self.calls.append((name, *args))

    def receive(self, value):
        self.received.append(value)
        return value.get('type') in ('focusBounds', 'focusState')


class TheLayouts(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__)

    def calls(self, view, name):
        return [call[1:] for call in view.calls if call[0] == name]

    def test_the_menus_workbench_shows_it_and_tells_the_script(self):
        self.layouts.menu('workbench')
        self.assertEqual(self.calls(self.workbench, 'set_on'), [(True,)])
        self.assertIn(('focusMode', {'pane': 'workbench', 'on': True}), self.posted)
        self.assertIn(('unboundMenu', {'checked': 'workbench', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}}), self.posted)

    def test_classic_hides_every_pane(self):
        self.layouts.menu('workbench')
        self.layouts.menu('classic')
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (False,))
        self.assertEqual(self.posted[-2:], [('focusMode', {'pane': 'workbench', 'on': False}),
                                            ('unboundMenu', {'checked': 'classic', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}})])

    def test_the_pages_own_menu_goes_back_to_classic_or_to_focus_mode(self):
        self.layouts.menu('workbench')
        self.focus.page_ready = False                         # (its first use: the page loads first)
        self.layouts.workbench_action('menu', 'focus')
        self.assertEqual(self.calls(self.workbench, 'set_on'), [(True,)])   # (still shown meanwhile, S3)
        self.assertEqual(self.calls(self.focus, 'set_on'), [(True,)])
        self.assertIn(('focusMode', {'on': True}), self.posted)
        self.focus.on_ready()                                 # (Focus Mode's page is up: the Workbench steps aside)
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (False,))
        self.layouts.focus_action('exit', None)
        self.assertEqual(self.calls(self.focus, 'set_on')[-1], (False,))
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (True,))
        self.layouts.workbench_action('menu', 'classic')
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (False,))
        self.assertEqual(self.posted[-1], ('unboundMenu', {'checked': 'classic', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}}))

    def test_a_checked_request_is_posted_and_an_unchecked_one_is_not(self):
        self.layouts.menu('workbench')
        self.layouts.workbench_action('set', {'dsp': 0, 'id': 'block0'})
        self.layouts.workbench_action('add', 'bad')
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'],
                         [{'action': 'set', 'value': {'dsp': 0, 'id': 'block0'}}])

    def test_a_snapshots_colour_goes_to_the_script(self):
        # (the page's colour list asks 'snapColor'; it was left out here, so a pick went nowhere. With the driver's own
        # check: a colour this preset's snapshot does not have now)
        self.layouts.menu('workbench')
        self.workbench.state = {'snapshots': ['Clean', 'Lead'], 'snapshotColors': [0, 2]}
        self.workbench.SNAPSHOT_COLORS = 12
        self.workbench.checked_snapshot_color = lambda value: focus_view.FocusView.checked_snapshot_color(self.workbench, value)
        for value in ({'index': 1, 'color': 8}, {'index': 1, 'color': 2}, {'index': 2, 'color': 8}, {'index': 0, 'color': 12}):
            self.layouts.workbench_action('snapColor', value)
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'], [{'action': 'snapColor', 'index': 1, 'color': 8}])

    def test_every_request_windows_checks_is_checked_here(self):
        source = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        start = source.index("elif name in ('set', 'snapshot', 'preset',")
        names = re.findall(r"'(\w+)'", source[start:source.index('):', start)])
        self.assertIn('snapColor', names)
        # (Amp per snapshot and the Version row are not on the Mac yet: docs/MAC-PLAN.md "The snapshot amps". Its page
        # offers neither: both need the library's amps, and the Mac's _library_view gives none)
        self.assertEqual(set(names) - set(workbench_macos.CHECKS), {'version', 'snapJob'})
        self.assertNotIn('amps=', inspect.getsource(workbench_macos.MacLayouts._library_view))
        for check in workbench_macos.CHECKS.values():
            self.assertTrue(callable(getattr(workbench.WorkbenchView, check, None)), check)

    def test_requests_count_only_while_their_pane_is_shown(self):
        self.layouts.workbench_action('set', {'dsp': 0})
        self.layouts.workbench_action('undo', None)
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'], [])

    def test_select_undo_and_redo_go_to_the_script(self):
        self.layouts.menu('workbench')
        self.layouts.workbench_action('select', {'dsp': 1, 'id': 'block3'})
        self.layouts.workbench_action('undo', None)
        self.layouts.workbench_action('redo', None)
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'],
                         [{'action': 'select', 'dsp': 1, 'id': 'block3'}, {'action': 'undo'}, {'action': 'redo'}])

    def test_what_the_mac_cannot_do_yet_says_so_on_the_page(self):
        self.layouts.menu('workbench')
        # (slice 4-7: 'pin' is kept now; 4-8b1: Floor look's 'look' and 'lookSave', tests/test_mac_floor_look.py;
        # 4-9: the library's 'choose' and the slots' 'clear', tests/test_mac_library_files.py; 4-10: 'save' and
        # 'export', HX Edit's own File menu items, tests/test_mac_save_export.py; 4-12: the menu's 'checkSlots',
        # tests/test_mac_check_slots.py; the launcher menu's own tools, which the page does not show, stay)
        for name in ('tool', 'menuBar'):
            self.layouts.workbench_action(name, {})
        self.layouts.workbench_action('menu', 'library')
        notices = self.calls(self.workbench, 'notice')
        self.assertEqual(len(notices), 3)
        self.assertTrue(all(text == (workbench_macos.NOT_HERE,) for text in notices))
        self.assertEqual([p for k, p in self.posted if k == 'focusCommand'], [])

    # -- slice 4-2: a preset loaded by Program Change (the .pyw's focus_load) ---------------------------------------
    def loading(self, sent=None, error=None, follows=None):
        """The layouts with a stand-in Program Change and a synchronous thread; follows: the preset number HX Edit
        shows after the send (None: it never follows)."""
        sent = [] if sent is None else sent
        threads, slept = [], []
        for view in (self.workbench, self.focus):
            view.state, view.on = {'preset': {'number': 1}}, True

        def load_preset(number):
            if error:
                raise RuntimeError(error)
            sent.append(number)

        def sleep(seconds):
            slept.append(seconds)
            if follows is not None and len(slept) == 2:
                for view in (self.workbench, self.focus):
                    view.state = {'preset': {'number': follows}}
        self.layouts.load_preset, self.layouts.sleep = load_preset, sleep
        self.layouts.run_apart = lambda run: (threads.append(run), run())
        return sent, threads, slept

    def test_a_load_from_the_workbench_is_sent_off_its_thread_and_hx_edit_following_ends_it(self):
        sent, threads, slept = self.loading(follows=6)
        self.layouts.menu('workbench')
        self.layouts.workbench_action('load', 6)
        self.assertEqual((sent, len(threads), slept), ([6], 1, [.1, .1]))
        self.assertEqual(self.calls(self.workbench, 'notice'), [])
        self.assertFalse([line for line in self.traced if str(line.get('event', '')).startswith('preset-load')])

    def test_focus_modes_footswitches_load_the_same_way(self):
        sent, threads, _ = self.loading(follows=3)
        self.layouts.menu('focus')
        self.layouts.focus_action('load', 3)
        self.assertEqual(sent, [3])
        self.assertEqual(self.calls(self.focus, 'notice'), [])

    def test_a_load_counts_only_from_a_shown_pane_and_for_a_preset_number(self):
        sent, threads, _ = self.loading(follows=0)
        self.layouts.workbench_action('load', 4)                 # (hidden)
        self.layouts.menu('workbench')
        for value in (-1, 128, True, 2.0, '5', None):
            self.layouts.workbench_action('load', value)
        self.assertEqual((sent, threads), ([], []))
        self.assertEqual(self.calls(self.workbench, 'notice'), [])

    def test_a_failed_send_says_why_on_the_page(self):
        sent, _, slept = self.loading(error="The Floor's MIDI port was not found (is it connected over USB?).")
        self.layouts.menu('workbench')
        self.layouts.workbench_action('load', 12)
        self.assertEqual(self.calls(self.workbench, 'notice'),
                         [("Preset 012 did not load. The Floor's MIDI port was not found (is it connected over USB?).",)])
        self.assertEqual(slept, [])
        self.assertEqual([line['event'] for line in self.traced if line.get('event', '').startswith('preset-load')],
                         ['preset-load-failed'])

    def test_hx_edit_not_following_points_at_midi_pc_receive(self):
        sent, _, slept = self.loading()
        self.layouts.menu('workbench')
        self.layouts.workbench_action('load', 9)
        self.assertEqual((sent, len(slept)), ([9], 30))
        self.assertEqual(self.calls(self.workbench, 'notice'),
                         [('The Floor did not load preset 009. Check MIDI PC Receive in its Global Settings.',)])
        self.assertEqual([line['event'] for line in self.traced if line.get('event', '').startswith('preset-load')],
                         ['preset-load-unseen'])

    def test_a_pane_closed_meanwhile_gets_no_notice(self):
        self.loading()
        self.layouts.menu('workbench')
        self.workbench.on = False
        self.layouts.workbench_action('load', 9)
        self.assertEqual(self.calls(self.workbench, 'notice'), [])

    def test_the_pages_own_bookkeeping_is_left_quietly(self):
        self.layouts.menu('workbench')
        for name in ('unsavedNote', 'prefs', 'toolClose', 'toolPlace', 'toolDock', 'toolFront', 'chosen', 'floor'):
            self.layouts.workbench_action(name, {})
        self.assertEqual(self.calls(self.workbench, 'notice'), [])

    def test_the_layout_and_the_scene_pin_are_kept(self):
        self.layouts.menu('workbench')
        self.layouts.workbench_action('layout', 'stage')
        self.layouts.workbench_action('layout', 'nonsense')
        self.layouts.workbench_action('scenePin', False)
        self.assertEqual(self.settings, {workbench.SETTING: True, workbench.LAYOUT: 'stage', workbench.SCENE_PIN: False})   # (the Workbench kept, 3-7c)
        self.assertEqual(self.calls(self.workbench, 'show_options')[-1][0]['layout'], 'stage')
        self.assertFalse(self.calls(self.workbench, 'show_options')[-1][0]['scenePin'])

    def test_the_menus_state_says_what_the_mac_has(self):
        options = self.layouts.options()
        self.assertEqual({key: options[key] for key in ('level', 'menuRow', 'layout', 'scenePin', 'realNames')},
                         {'level': False, 'menuRow': False, 'layout': 'workbench', 'scenePin': True, 'realNames': False})

    def test_the_firmware_notice_is_shown_when_the_floor_did_not_answer(self):
        # (slice 4-1: as the .pyw's workbench.firmware_notice; None when it answered or asking is off)
        from floor_firmware import FloorFirmware
        self.assertIsNone(self.layouts.options()['firmwareNotice'])
        self.layouts.firmware_note = workbench.firmware_notice(FloorFirmware(source='assumed'))
        self.assertIn('did not answer', self.layouts.options()['firmwareNotice'])

    def test_measured_costs_go_to_the_script_from_the_drivers_record(self):
        self.layouts.workbench_action('costs', {'HD2_Y': 99})
        self.assertEqual(self.posted[-1], ('focusCommand', {'action': 'costs', 'costs': {'HD2_X': 12.5}}))

    def test_a_pane_that_failed_goes_back_to_classic(self):
        self.layouts.menu('workbench')
        self.layouts.workbench_action('failed', 'The pane could not be set up.')
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (False,))
        self.assertEqual(self.posted[-1], ('unboundMenu', {'checked': 'classic', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}}))
        self.assertTrue(any(t.get('event') == 'failed' for t in self.traced))

    def test_the_scripts_messages_reach_both_drivers_and_the_pane_events_the_panes(self):
        panes = []
        self.layouts.panes = type('Panes', (), {'receive': lambda _, event: panes.append(event) or True})()
        self.assertTrue(self.layouts.receive({'type': 'focusBounds', 'bounds': None}))
        self.assertEqual((len(self.workbench.received), len(self.focus.received)), (1, 1))
        self.assertTrue(self.layouts.receive({'type': 'paneEvent', 'event': {'session': 3, 'type': 'ready'}}))
        self.assertEqual(panes, [{'session': 3, 'type': 'ready'}])
        self.assertTrue(self.layouts.receive({'type': 'unboundMenu', 'name': 'workbench'}))
        self.assertEqual(self.calls(self.workbench, 'set_on'), [(True,)])
        self.assertFalse(self.layouts.receive({'type': 'toneTrace'}))

    def test_the_undo_rings_size_is_traced_once(self):
        state = {'undoAt': 0, 'undoSize': 33, 'blocks': []}
        self.layouts.receive({'type': 'focusState', 'state': state})
        self.layouts.receive({'type': 'focusState', 'state': state})
        self.assertEqual([t for t in self.traced if t.get('event') == 'undo-ring'],
                         [{'type': 'workbench', 'event': 'undo-ring', 'size': 33, 'at': 0}])


class FakePreview:
    """TonePreview as MacLayouts uses it (the shared driver's own checks are its tests')."""
    def __init__(self):
        self.bounds_override = None
        self.on_browser_closed = self.on_presentation = self.workbench_sink = None
        self.placed, self.actions, self.closed = [], [], []

    def place_over(self, bounds):
        self.bounds_override = dict(bounds) if isinstance(bounds, dict) else None
        self.placed.append(bounds)

    def tone_action(self, action):
        self.actions.append(action)
        return True

    def close_window(self, reason='workbench'):
        self.closed.append(reason)
        return True


class FakeTimer:
    """threading.Timer as MacLayouts uses it: started, fired by the test."""
    made = []

    def __init__(self, seconds, run):
        self.seconds, self.run, self.started, self.daemon = seconds, run, False, False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True


class TheStart(unittest.TestCase):
    """Slice 3-7c: the Workbench remembered across launches, shown at start-up under a cover until its page is up."""
    def setUp(self):
        FakeTimer.made = []
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__, timer=FakeTimer)

    def calls(self, view, name):
        return [call[1:] for call in view.calls if call[0] == name]

    def cover(self, event, **fields):
        return self.layouts.receive({'type': 'startCover', 'event': {'event': event, **fields}})

    def test_the_menu_keeps_the_workbench_or_classic_as_windows_does(self):
        self.layouts.menu('workbench')
        self.assertIs(self.settings[workbench.SETTING], True)
        self.layouts.menu('focus')
        self.assertIs(self.settings[workbench.SETTING], True)       # (Focus Mode keeps nothing)
        self.layouts.menu('classic')
        self.assertIs(self.settings[workbench.SETTING], False)

    def test_a_first_launch_starts_covered_and_classic_saved_does_not(self):
        self.assertTrue(self.layouts.start())
        self.assertEqual(self.posted, [('startCover', {'on': True})])
        self.settings[workbench.SETTING] = False
        self.posted.clear()
        self.assertFalse(self.layouts.start())
        self.assertEqual(self.posted, [])

    def test_the_workbench_opens_once_hx_edits_window_is_shown(self):
        self.layouts.start()
        self.assertTrue(self.cover('on'))
        self.assertEqual(self.calls(self.workbench, 'set_on'), [])  # (no window to open over yet)
        self.assertTrue(self.cover('shown', window=56449))
        self.assertEqual(self.calls(self.workbench, 'set_on'), [(True,)])
        self.assertIn(('unboundMenu', {'checked': 'workbench', 'hidden': ['level'], 'ticked': {'irDots': True, 'realNames': False, 'chainArt': False, 'chainLarge': True, 'chainNames': True, 'chainGlow': False}}), self.posted)
        self.cover('shown', window=56449)                           # (said once; a second is not a second open)
        self.assertEqual(self.calls(self.workbench, 'set_on'), [(True,)])

    def test_the_cover_comes_off_when_the_page_is_up_once(self):
        self.layouts.start()
        self.cover('shown', window=1)
        self.workbench.on_ready()
        self.assertEqual(self.posted[-1], ('startCover', {'on': False, 'why': 'page-ready'}))
        timer = FakeTimer.made[-1]
        self.assertEqual(timer.seconds, 8.0)
        self.assertTrue(timer.started)
        timer.run()                                                 # (the launcher's limit, after the page: nothing)
        self.assertEqual([p for k, p in self.posted if k == 'startCover'].count({'on': False, 'why': 'launcher-timeout'}), 0)
        self.assertIn({'type': 'workbench', 'event': 'cover-release', 'why': 'page-ready'}, self.traced)

    def test_the_cover_comes_off_once_the_panes_own_dark_view_is_over_hx_edit(self):
        # (as Windows' on_shown: the pane is opaque from its first show; Floor run s37c-2 showed the page's ready 8.4 s
        # after the window, past the launcher's limit, while the pane had been over HX Edit for 1.3 s)
        self.layouts.start()
        self.cover('shown', window=1)
        self.workbench.on_shown()
        self.assertEqual(self.posted[-1], ('startCover', {'on': False, 'why': 'pane-shown'}))
        self.workbench.on_ready()
        self.assertEqual([p for k, p in self.posted if k == 'startCover' and not p['on']], [{'on': False, 'why': 'pane-shown'}])

    def test_the_launchers_limit_takes_it_off_when_the_page_never_says(self):
        self.layouts.start()
        self.assertEqual(FakeTimer.made, [])                       # (counted from the window's show, as Windows)
        self.cover('shown', window=1)
        FakeTimer.made[-1].run()
        self.assertEqual(self.posted[-1], ('startCover', {'on': False, 'why': 'launcher-timeout'}))

    def test_a_shown_without_a_start_opens_nothing(self):
        self.cover('shown', window=1)
        self.assertEqual(self.calls(self.workbench, 'set_on'), [])

    def test_the_hosts_own_events_are_traced(self):
        self.layouts.start()
        self.assertTrue(self.cover('off', why='timeout'))
        self.assertIn({'type': 'workbench', 'event': 'cover', 'cover': {'event': 'off', 'why': 'timeout'}}, self.traced)


class TheTool(unittest.TestCase):
    """Slice 3-6: TONE3000 over the Workbench's lower panel, its tray, and the frame it sits in (the Windows launcher's
    workbench_action 'tool', 'tray', 'toolClose', 'toolPlace', 'toolDock', workbench_panel, workbench_show)."""

    def setUp(self):
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.workbench.bounds = {'visible': True, 'x': 0, 'y': 0, 'w': 1512, 'h': 700}
        self.workbench.process = type('Process', (), {'scale': 2})()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None)
        self.preview = FakePreview()
        self.layouts.attach_preview(self.preview)
        self.layouts.menu('workbench')

    def opened(self):
        return [p for k, p in self.posted if k == 'toneOpen']

    def calls(self, view, name):
        return [call[1:] for call in view.calls if call[0] == name]

    def test_the_tray_and_the_sessions_words_go_to_the_page(self):
        self.preview.workbench_sink('tone', {'tray': []})
        self.assertEqual(self.calls(self.workbench, 'show_session'), [('tone', {'tray': []})])

    def test_tone3000_opens_over_the_lower_panel_in_points(self):
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 20, 'y': 800, 'w': 2000, 'h': 500})
        place = {'visible': True, 'x': 10, 'y': 400, 'w': 1000, 'h': 250, 'over': True}
        self.assertEqual(self.preview.placed, [place])
        self.assertEqual(self.opened(), [{'page': 'catalog', 'bounds': place}])
        self.assertIsNone(self.preview.on_presentation)        # (no pop out on the Mac)
        self.preview.on_browser_closed()                        # (closed from itself: the page closes its frame)
        self.assertEqual(self.calls(self.workbench, 'tool_closed'), [()])
        self.assertEqual(self.calls(self.workbench, 'notice'), [])
        self.assertTrue(any(t.get('event') == 'tool' and t.get('name') == 'tone' for t in self.traced))

    def test_the_place_stays_inside_the_workbench(self):
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 20, 'y': 800, 'w': 9000, 'h': 9000})
        self.assertEqual(self.preview.placed[-1], {'visible': True, 'x': 10, 'y': 400, 'w': 1502, 'h': 300, 'over': True})

    def test_no_room_opens_it_over_hx_edits_own_panel_as_windows_does(self):
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 0, 'y': 0, 'w': 100, 'h': 50})
        self.assertEqual(self.preview.placed, [])
        self.assertEqual(self.opened(), [{'page': 'catalog'}])
        self.assertEqual(self.calls(self.workbench, 'set_on')[-1], (False,))   # (back to Classic)

    def test_the_other_tools_are_not_on_this_mac_yet(self):
        for name in ('level', 'library', 'look'):
            self.layouts.workbench_action('tool', {'name': name, 'x': 0, 'y': 400, 'w': 1000, 'h': 500})
        self.assertEqual(self.calls(self.workbench, 'notice'), [(workbench_macos.NOT_HERE,)] * 3)
        self.assertEqual(self.opened(), [])

    def test_the_trays_requests_as_windows_checks_them(self):
        for value in ({'do': 'end', 'trial': 4}, {'do': 'preview'}, {'do': 'retry'}, {'do': 'source'},
                      {'do': 'replace', 'slot': 128}, {'do': 'replace', 'slot': 129}, {'do': 'replace', 'slot': True},
                      {'do': 'profile', 'id': 77}, {'do': 'profile', 'id': 0},
                      {'do': 'target', 'dsp': 1, 'id': 'block3'}, {'do': 'target', 'dsp': 2, 'id': 'block3'},
                      {'do': 'target', 'dsp': 0, 'id': 'input'}, {'do': 'keep', 'trial': 4},
                      {'do': 'save', 'trial': 4, 'slot': 11}, {'do': 'save', 'trial': 4, 'slot': 128},
                      {'do': 'save', 'trial': True, 'slot': 11}, 'nonsense'):
            self.layouts.workbench_action('tray', value)
        self.assertEqual(self.preview.actions, ['end', 'auditionSelected', 'retry', 'source', 'replace:128',
                                                'model:77', 'target:1:block3', 'keep:4', 'save:4:11'])

    def test_the_frames_close_closes_its_window(self):
        self.layouts.workbench_action('toolClose', {})            # (nothing over the Workbench: nothing to close)
        self.assertEqual(self.preview.closed, [])
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 0, 'y': 800, 'w': 2000, 'h': 500})
        self.layouts.workbench_action('toolClose', {'why': 'tone-not-open'})
        self.assertEqual(self.preview.closed, ['workbench'])
        self.assertTrue(any(t.get('event') == 'tool-not-open' for t in self.traced))

    def test_the_tool_follows_its_frame_and_steps_aside_for_a_menu(self):
        self.layouts.workbench_action('toolPlace', {'x': 0, 'y': 800, 'w': 2000, 'h': 500})   # (nothing placed yet)
        self.assertEqual(self.preview.placed, [])
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 0, 'y': 800, 'w': 2000, 'h': 500})
        self.layouts.workbench_action('toolPlace', {'x': 0, 'y': 600, 'w': 2000, 'h': 700})
        self.layouts.workbench_action('toolPlace', {'x': 0, 'y': 600, 'w': 2000, 'h': 700, 'hide': True})
        self.layouts.workbench_action('toolDock', {'x': 0, 'y': 600, 'w': 2000, 'h': 700})
        self.assertEqual(self.preview.placed[1:], [
            {'visible': True, 'x': 0, 'y': 300, 'w': 1000, 'h': 350, 'over': True},
            {'visible': False, 'x': 0, 'y': 300, 'w': 1000, 'h': 350, 'over': True},
            {'visible': True, 'x': 0, 'y': 300, 'w': 1000, 'h': 350, 'over': True}])
        self.layouts.workbench_action('toolFront', {})               # (no pop out on the Mac: quiet)
        self.assertEqual(self.calls(self.workbench, 'notice'), [])

    def test_classic_puts_the_tool_back_over_hx_edits_panel(self):
        self.layouts.workbench_action('tool', {'name': 'tone', 'x': 0, 'y': 800, 'w': 2000, 'h': 500})
        self.layouts.menu('classic')
        self.assertIsNone(self.preview.placed[-1])
        self.assertIsNone(self.preview.bounds_override)

    def test_without_tone3000_the_tray_is_left_quietly(self):
        layouts = workbench_macos.MacLayouts(lambda *_: None, self.workbench, None, trace=self.traced.append,
                                             load_settings=dict, save_setting=lambda *_: None)
        layouts.menu('workbench')
        layouts.workbench_action('tray', {'do': 'end'})
        layouts.workbench_action('toolClose', {})
        self.assertEqual(self.preview.actions, [])


class TheBuild(unittest.TestCase):
    def test_the_mac_build_ships_the_pages_and_their_folders(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_macos_35', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        for name in ('focus_view.js', 'pane_macos.js', 'workbench.html', 'focus_view.html', 'pane_controls.js',
                     'workbench_layout.js', 'floor_packs.js'):
            self.assertIn(name, build.DATA_FILES)
        self.assertIn('focus_backgrounds', build.DATA_FOLDERS)
        self.assertIn('helix_model_icons/icons.json', build.DATA_FILES)
        # (slice 3-6: TonePreview reads the tray's side page when it sits in the Workbench; Floor run s36-1 failed
        # each session at its start without it)
        self.assertIn('tone_side.html', build.DATA_FILES)
        modules = build.local_imports(build.ENTRY_MODULES)
        for name in ('workbench_macos.py', 'workbench.py', 'focus_view.py', 'dsp_costs.py'):
            self.assertIn(name, modules)


class LookMarksThePreset(unittest.TestCase):
    """Look sync, stage 2 (the .pyw's mark_look, preset_round, follow_look and drop_look_draft): a preset's own look is a
    draft that marks the preset unsaved in HX Edit; Save keeps it, leaving the preset unsaved drops it."""
    LOOK, OTHER = {'name': 'Clean', 'scene': 'stage', 'blocks': {}}, {'name': 'Lead', 'scene': 'studio', 'blocks': {}}

    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        for view in (self.workbench, self.focus):
            view.state = {'preset': {'setlist': 1, 'number': 7, 'name': 'Clean'}}
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__)
        self.layouts.menu('workbench')

    def marks(self):
        return [p for k, p in self.posted if k == 'focusCommand' and p.get('action') in ('markLook', 'unmarkLook')]

    def draft(self, look, view=None):
        view = view or self.workbench
        view.changed_look = lambda value, settings: {focus_view.DRAFT_KEY: look and {'key': '1:7', 'look': look}}
        action = self.layouts.workbench_action if view is self.workbench else self.layouts.focus_action
        action('look', {'scope': 'preset'})

    def round(self, kind, **fields):
        self.assertTrue(self.layouts.receive({'type': 'presetRound', 'kind': kind, **fields}))

    def shown(self, view):
        return [c for c in view.calls if c[0] == 'show_look']

    def test_a_look_change_marks_the_preset_once(self):
        self.draft(self.LOOK)
        self.assertEqual(self.marks(), [{'action': 'markLook', 'key': '1:7'}])
        self.draft(self.OTHER)
        self.assertEqual(len(self.marks()), 1)               # (one mark covers every change since the saved look)
        self.draft(None)
        self.assertEqual(self.marks()[1:], [{'action': 'unmarkLook', 'key': '1:7'}])

    def test_focus_modes_change_look_marks_it_too(self):
        self.layouts.menu('focus')
        self.draft(self.LOOK, self.focus)
        self.assertEqual(self.marks(), [{'action': 'markLook', 'key': '1:7'}])

    def test_no_mark_with_the_setting_off_or_for_a_default(self):
        self.workbench.changed_look = lambda value, settings: {'floorLook': {'assign': {}}}
        self.layouts.workbench_action('look', {'scope': 'default'})
        self.settings[focus_view.LOOK_MARK_KEY] = False
        self.draft(self.LOOK)
        self.assertEqual(self.marks(), [])

    def test_save_keeps_the_look_with_the_preset(self):
        self.round('loaded', key='1:7')
        self.draft(self.LOOK)
        self.round('save', key='1:7', name='Clean 2', **{'from': '1:7'})
        self.assertIsNone(self.settings[focus_view.DRAFT_KEY])
        self.assertEqual(self.settings[focus_view.LOOKS_KEY], {'1:7': dict(self.LOOK, name='Clean 2')})
        self.assertTrue(self.shown(self.focus))
        self.assertIn('saved', [t.get('event') for t in self.traced if t.get('type') == 'lookDraft'])

    def test_leaving_the_preset_unsaved_drops_it(self):
        self.round('loaded', key='1:7')
        self.draft(self.LOOK)
        self.round('discard', to='1:8', **{'from': '1:7'})
        self.assertIsNone(self.settings[focus_view.DRAFT_KEY])
        self.assertNotIn(focus_view.LOOKS_KEY, self.settings)
        # (and a save of the preset now loaded keeps no look of the other's)
        self.round('save', key='1:8', name='Lead', **{'from': '1:8'})
        self.assertNotIn(focus_view.LOOKS_KEY, self.settings)

    def test_undo_parks_the_look_and_redo_brings_it_back(self):
        self.draft(self.LOOK)
        marked = len(self.marks())
        self.assertTrue(self.layouts.receive({'type': 'lookFollow', 'event': 'park', 'key': '1:7'}))
        self.assertIsNone(self.settings[focus_view.DRAFT_KEY])
        self.assertEqual(self.settings[focus_view.PARKED_KEY], {'key': '1:7', 'look': self.LOOK})
        before = len(self.shown(self.workbench))
        self.layouts.receive({'type': 'lookFollow', 'event': 'restore', 'key': '1:7'})
        self.assertEqual(self.settings[focus_view.DRAFT_KEY], {'key': '1:7', 'look': self.LOOK})
        self.assertEqual(len(self.shown(self.workbench)), before + 1)
        self.assertEqual(len(self.marks()), marked)          # (HX Edit's step is there already)

    def test_a_failure_is_traced_not_raised(self):
        self.layouts.load_settings = lambda: 1 / 0
        self.assertTrue(self.layouts.receive({'type': 'presetRound', 'kind': 'loaded', 'key': '1:7'}))
        self.assertTrue(self.layouts.receive({'type': 'lookFollow', 'event': 'park', 'key': '1:7'}))
        self.assertEqual([t['event'] for t in self.traced if t.get('type') == 'lookDraft'], ['failed', 'failed'])

    def drop(self, why):
        workbench_macos.drop_look_draft(why, self.traced.append, lambda: dict(self.settings), self.settings.__setitem__)

    def test_a_draft_never_outlives_its_session(self):
        for why in ('start', 'close'):
            with self.subTest(why):
                self.settings.update({workbench_macos.DRAFTS_KEPT: True, focus_view.DRAFT_KEY: {'key': '1:7', 'look': self.LOOK},
                                      focus_view.PARKED_KEY: {'key': '1:7', 'look': self.OTHER}})
                self.drop(why)
                self.assertEqual((self.settings[focus_view.DRAFT_KEY], self.settings[focus_view.PARKED_KEY]), (None, None))
                self.assertNotIn(focus_view.LOOKS_KEY, self.settings)

    def test_a_draft_from_before_save_kept_looks_is_kept_once(self):
        # (earlier Mac builds never took a save: the draft is what the player last chose for that preset)
        self.settings[focus_view.DRAFT_KEY] = {'key': '1:7', 'look': self.LOOK}
        self.drop('start')
        self.assertEqual(self.settings[focus_view.LOOKS_KEY], {'1:7': self.LOOK})
        self.assertIsNone(self.settings[focus_view.DRAFT_KEY])
        self.settings[focus_view.DRAFT_KEY] = {'key': '1:7', 'look': self.OTHER}
        self.drop('start')
        self.assertEqual(self.settings[focus_view.LOOKS_KEY], {'1:7': self.LOOK})

    def test_a_drop_that_fails_never_stops_a_launch(self):
        workbench_macos.drop_look_draft('start', self.traced.append, lambda: 1 / 0, self.settings.__setitem__)
        self.assertEqual(self.traced[-1]['event'], 'failed')


if __name__ == '__main__':
    unittest.main()
