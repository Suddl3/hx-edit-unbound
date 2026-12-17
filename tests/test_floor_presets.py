"""A preset's own look goes to the Floor under the Floor's number for that preset (floor_presets), not under
setlist * 128 + its place: the two differ once presets were moved within a setlist.

The moved setlist below has the shape of Nick's setlist 3 on 2026-12-15 (places 23 to 34 hold numbers 24, 23, 26..34,
25), with made-up names. No HX Edit, no Floor: the USB reading is a stand-in."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_presets  # noqa: E402
import floor_send  # noqa: E402
import focus_view  # noqa: E402
from focus_view import DRAFT_KEY, LOOKS_KEY  # noqa: E402

SETLIST = 3
BASE = SETLIST * 128
# place -> the Floor's number within the setlist, where they differ (the rest: the same)
MOVED = {23: 24, 24: 23, 25: 26, 26: 27, 27: 28, 28: 29, 29: 30, 30: 31, 31: 32, 32: 33, 33: 34, 34: 25}


def unmoved(names=None, setlists=(0, 1, 2, 3, 4, 5, 6, 7)):
    """A reading of a Floor whose presets were never moved (each number is setlist * 128 + its place). names:
    {"<setlist>:<place>": name}; the other places are "Preset <place>"."""
    names = names or {}
    return {s: [(s * 128 + p, names.get(f'{s}:{p}', f'Preset {p}')) for p in range(128)] for s in setlists}


def moved(names=None):
    """Setlist 3 with presets moved (MOVED), as the Floor lists it: one entry per place, in HX Edit's order."""
    names = names or {}
    return [(BASE + MOVED.get(p, p), names.get(p, f'Preset {MOVED.get(p, p)}')) for p in range(128)]


NAMES = {6: 'Fixed Clean', 27: 'Moved Lead', 26: 'Preset 27'}     # (place 26 holds number 411: "Preset 27")


def as_answer(rows, shape='hx_ctl'):
    """The librarian's answer for rows [(number, name)]: hx_ctl's ({number: name bytes}) or HX Edit's own
    ({number: {0x6d: name, 0x7b: False, ...}}, as captured on 2026-11-06)."""
    if shape == 'hx_ctl':
        return [{number: name.encode() + b'\0'} for number, name in rows]
    return [{number: {0x6d: name.encode() + b'\0', 0x7b: False, 0x7c: False, 0x7d: 0}} for number, name in rows]


class ListTests(unittest.TestCase):
    def test_both_shapes_of_the_list(self):
        rows = moved(NAMES)
        for shape in ('hx_ctl', 'hx_edit'):
            got = floor_presets.parse_list(SETLIST, as_answer(rows, shape))
            self.assertEqual(got, rows, shape)
            self.assertEqual(got[27], (412, 'Moved Lead'))       # place 27: number 412, not 3 * 128 + 27 = 411
            self.assertEqual(got[6], (390, 'Fixed Clean'))       # place 6: the same number as its place

    def test_a_saved_list_as_hx_ctl_to_json_writes_it(self):
        saved = [{str(number): {'$bin': (name.encode() + b'\0').hex()}} for number, name in moved(NAMES)]
        self.assertEqual(floor_presets.parse_list(SETLIST, saved), moved(NAMES))

    def test_nothing_is_guessed_from_another_answer(self):
        rows = moved(NAMES)
        for bad in (None, {}, [], as_answer(rows)[:1] * 2,                           # a number twice
                    as_answer(unmoved(setlists=(2,))[2]),                             # another setlist's numbers
                    [{384: b'A', 385: b'B'}], [{'x': b'A'}], [{384: 5}], as_answer(rows) * 2):
            self.assertIsNone(floor_presets.parse_list(SETLIST, bad))

    def test_names_as_hx_edit_shows_them(self):
        self.assertEqual(floor_presets.clean_name(b'New Preset\0junk'), 'New Preset')
        self.assertEqual(floor_presets.clean_name({0x6d: b' Lead \0'}), 'Lead')
        self.assertIsNone(floor_presets.clean_name(7))


class SentTests(unittest.TestCase):
    def looks(self, **more):
        return {LOOKS_KEY: dict({'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {'HD2_AmpA': {'scene': 'studio'}}},
                                 '3:6': {'name': 'Fixed Clean', 'scene': 'aurora', 'blocks': {}}}, **more)}

    def test_a_moved_preset_gets_its_look_under_its_own_number(self):
        numbers = {SETLIST: moved(NAMES)}
        self.assertEqual(floor_send.stored_scenes(self.looks(), numbers=numbers), {'412': 'dusk', '390': 'aurora'})
        with mock.patch.object(floor_send, 'hx_edit_res', return_value=None):
            self.assertEqual(floor_send.stored_blocks(self.looks(), numbers=numbers), {'412': {'HD2_AmpA': {'scene': 'studio'}}})

    def test_no_look_under_the_number_of_its_place(self):
        """What a wrong number put on the Floor goes: the Floor tools write the whole scene and block tables from these
        maps, so 411 (the preset now at place 26, which has no look) is no longer named."""
        numbers = {SETLIST: moved(NAMES)}
        self.assertNotIn('411', floor_send.stored_scenes(self.looks(), numbers=numbers))
        with mock.patch.object(floor_send, 'hx_edit_res', return_value=None):
            self.assertNotIn('411', floor_send.stored_blocks(self.looks(), numbers=numbers))

    def test_the_draft_goes_live_under_its_number(self):
        settings = dict(self.looks(), **{DRAFT_KEY: {'key': '3:27', 'look': {'name': 'Moved Lead', 'scene': 'studio', 'blocks': {}}}})
        numbers = {SETLIST: moved(NAMES)}
        self.assertEqual(floor_send.stored_scenes(settings, shown=True, numbers=numbers), {'412': 'studio', '390': 'aurora'})
        self.assertEqual(floor_send.stored_scenes(settings, numbers=numbers), {'412': 'dusk', '390': 'aurora'})

    def test_without_a_reading_a_look_waits(self):
        """Never a number worked out from the place: a look whose number no reading gave is left out (HX Edit only),
        and one that kept its number goes under it."""
        self.assertEqual(floor_send.stored_scenes(self.looks(), numbers={}), {})
        kept = self.looks(**{'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}, 'floor': 412}})
        self.assertEqual(floor_send.stored_scenes(kept, numbers={}), {'412': 'dusk'})
        other = self.looks(**{'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}, 'floor': 20}})   # (setlist 0's)
        self.assertEqual(floor_send.stored_scenes(other, numbers={}), {})

    def test_the_last_setlist_past_the_floors_tables(self):
        """Setlist 7 lists numbers up to 1023; the Floor's tables hold 0..1015: a look there past them is not sent."""
        numbers = unmoved({'7:119': 'In', '7:120': 'Out'}, setlists=(7,))
        self.assertEqual(floor_presets.parse_list(7, as_answer(numbers[7])), numbers[7])
        looks = {LOOKS_KEY: {'7:119': {'name': 'In', 'scene': 'dusk', 'blocks': {}}, '7:120': {'name': 'Out', 'scene': 'dusk', 'blocks': {}}}}
        self.assertEqual(floor_send.stored_scenes(looks, numbers=numbers), {'1015': 'dusk'})

    def test_another_name_at_the_place_is_another_preset(self):
        """The reading is from before a move made in this session: the name at the look's place is another preset's, so
        the look waits for the next reading (as HX Edit's panel offers it as "kept at this number for ...")."""
        numbers = {SETLIST: moved({6: 'Fixed Clean', 27: 'Somebody Else'})}
        self.assertEqual(floor_send.stored_scenes(self.looks(), numbers=numbers), {'390': 'aurora'})
        kept = self.looks(**{'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}, 'floor': 412}})
        self.assertEqual(floor_send.stored_scenes(kept, numbers=numbers), {'390': 'aurora'})

    def test_the_file_for_the_tools(self):
        from test_floor_send import FakeLibrary, FakeMemory
        with tempfile.TemporaryDirectory() as folder:
            floor_presets.save({SETLIST: moved(NAMES)}, folder)
            store = floor_send.store_contents(FakeLibrary(Path(folder)), FakeMemory(), self.looks())
        self.assertEqual(store['backgrounds']['assign']['stored'], {'412': 'dusk', '390': 'aurora'})


class RekeyTests(unittest.TestCase):
    def test_a_look_from_before_gets_its_number(self):
        looks = {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}, '0:4': {'name': 'Other', 'blocks': {}, 'scene': 'dusk'}}
        got, notes = floor_presets.rekey(looks, {SETLIST: moved(NAMES)})
        self.assertEqual(got['3:27']['floor'], 412)
        self.assertNotIn('floor', got['0:4'], 'a setlist not read stays as it was')
        self.assertEqual(notes, [('numbered', '3:27', '3:27')])
        self.assertEqual(floor_presets.rekey(got, {SETLIST: moved(NAMES)}), (got, []), 'a second reading changes nothing')

    def test_the_look_follows_its_preset_when_it_is_moved(self):
        looks = {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk', 'floor': 412}}
        later = [row for row in moved(NAMES)]
        later.insert(30, later.pop(27))                         # (Moved Lead, number 412, dragged to place 30)
        got, notes = floor_presets.rekey(looks, {SETLIST: later})
        self.assertEqual(list(got), ['3:30'])
        self.assertEqual(notes, [('moved', '3:27', '3:30')])
        settings = {LOOKS_KEY: got}
        self.assertEqual(focus_view.preset_looks(settings)['3:30']['floor'], 412)     # (HX Edit shows it at place 30)
        self.assertEqual(floor_send.stored_scenes(settings, numbers={SETLIST: later}), {'412': 'dusk'})

    def test_a_look_from_before_finds_its_preset_by_name(self):
        """Made before this, and the preset moved since: the only place with the look's name is its preset's."""
        looks = {'3:20': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}}
        got, notes = floor_presets.rekey(looks, {SETLIST: moved(NAMES)})
        self.assertEqual(got, {'3:27': dict(looks['3:20'], floor=412)})
        self.assertEqual(notes, [('moved', '3:20', '3:27')])
        twice = {SETLIST: moved({6: 'Same', 27: 'Same', 20: 'Preset 20'})}
        alone = {'3:5': {'name': 'Same', 'blocks': {}, 'scene': 'dusk'}}
        self.assertEqual(floor_presets.rekey(alone, twice)[0], alone, 'two places with that name: it stays, unnumbered')

    def test_two_looks_for_one_preset(self):
        """Review of #74: a preset with a look is moved with the editor open, and gets a new look at its new place. The
        new one, which HX Edit shows there, is kept at the next reading, whichever comes first in settings.json."""
        old = {'name': 'Moved Lead', 'blocks': {}, 'scene': 'aurora', 'floor': 412}
        new = {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}
        for looks in ({'3:27': new, '3:5': old}, {'3:5': old, '3:27': new}):
            got, notes = floor_presets.rekey(looks, {SETLIST: moved(NAMES)})
            self.assertEqual(got, {'3:27': dict(new, floor=412)}, 'the one made since the last reading wins')
            self.assertIn(('dropped', '3:5', '3:27'), notes)
            self.assertEqual(floor_presets.rekey(got, {SETLIST: moved(NAMES)}), (got, []))

    def test_two_looks_the_numbered_one_wins_elsewhere(self):
        """A look without a number wins only at the place of the preset it names: not one kept there for another preset,
        and not one that is only found by its name."""
        numbered = {'name': 'Moved Lead', 'blocks': {}, 'scene': 'aurora', 'floor': 412}
        other = {'3:27': {'name': 'Another', 'blocks': {}, 'scene': 'dusk'}, '3:5': numbered}
        self.assertEqual(floor_presets.rekey(other, {SETLIST: moved(NAMES)})[0], {'3:27': numbered})
        by_name = {'3:5': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}, '3:27': numbered}
        self.assertEqual(floor_presets.rekey(by_name, {SETLIST: moved(NAMES)})[0], {'3:27': numbered})

    def test_a_number_now_under_another_name_is_kept_and_not_sent(self):
        looks = {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk', 'floor': 412}}
        renamed = {SETLIST: moved({27: 'Renamed'})}
        got, _ = floor_presets.rekey(looks, renamed)
        self.assertEqual(got, looks)
        self.assertEqual(floor_send.stored_scenes({LOOKS_KEY: got}, numbers=renamed), {})


class ReadingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_the_reading_is_kept_and_a_failed_one_keeps_the_last(self):
        kept = []
        settings = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}}}
        numbers = floor_send.fresh_numbers(settings, self.folder, read=lambda setlists, settings: {SETLIST: moved(NAMES)}, keep=kept.append)
        self.assertEqual(numbers[SETLIST][27], (412, 'Moved Lead'))
        self.assertEqual(floor_presets.load(self.folder), {SETLIST: moved(NAMES)})
        self.assertEqual(settings[LOOKS_KEY]['3:27']['floor'], 412)
        self.assertEqual(len(kept), 1)
        again = floor_send.fresh_numbers({}, self.folder, read=lambda setlists, settings: {}, keep=kept.append)
        self.assertEqual(again, {SETLIST: moved(NAMES)})
        self.assertEqual(len(kept), 1, 'no reading: settings.json is not touched')
        floor_presets.save({2: unmoved(setlists=(2,))[2]}, self.folder)
        self.assertEqual(sorted(floor_presets.load(self.folder)), [2, SETLIST], 'a reading of one setlist keeps the others')

    def test_only_the_setlists_that_need_it_are_read(self):
        asked = []

        def read(setlists, settings):
            asked.append(list(setlists))
            return unmoved(setlists=setlists)
        looks = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}}}
        floor_send.fresh_numbers(dict(looks), self.folder, read=read, keep=lambda numbers: [])
        self.assertEqual(asked[-1], list(range(8)), 'the first reading: every setlist')
        floor_send.fresh_numbers(dict(looks), self.folder, read=read, keep=lambda numbers: [])
        self.assertEqual(asked[-1], [SETLIST], 'then the setlists with a look')
        draft = dict(looks, **{DRAFT_KEY: {'key': '5:2', 'look': {'name': 'X', 'scene': 'dusk', 'blocks': {}}}})
        floor_send.fresh_numbers(draft, self.folder, read=read, keep=lambda numbers: [])
        self.assertEqual(asked[-1], [SETLIST, 5], "and the draft's")
        floor_send.fresh_numbers({}, self.folder, read=read, keep=lambda numbers: [])
        self.assertEqual(len(asked), 3, 'no look and every setlist read before: nothing to ask')

    def test_keep_looks_writes_settings_json(self):
        import nam_catalog
        written = {}
        with mock.patch.object(nam_catalog, 'load_settings', return_value={LOOKS_KEY: {'3:20': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}}}), \
                mock.patch.object(nam_catalog, 'save_setting', side_effect=written.__setitem__):
            notes = floor_send.keep_looks({SETLIST: moved(NAMES)})
        self.assertEqual(notes, [('moved', '3:20', '3:27')])
        self.assertEqual(written[LOOKS_KEY], {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk', 'floor': 412}})

    def test_the_usb_reading_with_stand_ins(self):
        hx = self.folder / 'hx'
        hx.mkdir()
        (hx / 'hx_ctl.py').write_text(
            'import json\n'
            'LIBRARIAN = dict(local=1, remote=2, svc=3)\n'
            'class HxError(Exception):\n    pass\n'
            'ANSWERS = {}\nASKED = []\nCLOSED = []\n'
            'class Channel:\n'
            '    def __init__(self, link, timeout, **where):\n        self.where = where\n'
            '    def request(self, cmd, params):\n'
            '        ASKED.append((cmd, params))\n'
            '        if params[0x6B] not in ANSWERS:\n            raise HxError("refused")\n'
            '        return ANSWERS[params[0x6B]]\n'
            '    def close(self):\n        CLOSED.append(True)\n', encoding='utf-8')
        sys.path.insert(0, str(hx))
        try:
            sys.modules.pop('hx_ctl', None)
            import hx_ctl
            hx_ctl.ANSWERS.update({SETLIST: as_answer(moved(NAMES), 'hx_edit'), 4: [{'x': 1}]})
            import contextlib

            @contextlib.contextmanager
            def opener(path):
                yield 'link'
            got = floor_presets.read_lists(range(8), find=lambda: 'path', opener=opener, hx=hx)
            self.assertEqual(got, {SETLIST: moved(NAMES)}, 'a refused setlist and a strange answer are left out')
            self.assertEqual(hx_ctl.ASKED[3], (0x01, {0x6B: 3}))
            self.assertEqual(hx_ctl.CLOSED, [True])
            self.assertEqual(floor_presets.read_lists(find=lambda: None, hx=hx), {}, 'no Floor')
            # (conftest refuses the editor's own USB link: without a stand-in for it, nothing is asked)
            asked = len(hx_ctl.ASKED)
            self.assertEqual(floor_presets.read_lists(find=lambda: 'path', hx=hx), {})
            self.assertEqual(len(hx_ctl.ASKED), asked)
        finally:
            sys.path.remove(str(hx))
            sys.modules.pop('hx_ctl', None)

    def test_a_send_over_usb_takes_the_numbers_the_floor_has_now(self):
        """The file was written with HX Edit open; the window reads the lists once HX Edit has let the link go, and the
        tool gets each look under its preset's number then (run_tool: fresh_numbers, restamp)."""
        store_path, record = self.folder / 'floor-send.json', self.folder / 'floor-sent.json'
        store_path.write_text(json.dumps({'backgrounds': {'assign': {'stored': {'411': 'dusk'}}}}), encoding='utf-8')
        script = self.folder / 'tool.py'
        script.write_text('import json, sys\nstore = json.load(open(sys.argv[1], encoding="utf-8"))\n'
                          'print(json.dumps({"event": "look", "stored": store["backgrounds"]["assign"]["stored"]}))\n',
                          encoding='utf-8')
        settings = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'blocks': {}, 'scene': 'dusk'}}}
        with mock.patch.object(floor_presets, 'read_lists', return_value={SETLIST: moved(NAMES)}), \
                mock.patch.object(floor_send, 'keep_looks', return_value=[]), \
                mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script), str(store_path)]):
            last = floor_send.run_tool('look', store_path, record, settings=settings)
            self.assertEqual(last['stored'], {'412': 'dusk'})
            store_path.write_text(json.dumps({'backgrounds': {'assign': {'stored': {'411': 'dusk'}}}}), encoding='utf-8')
            last = floor_send.run_tool('look', store_path, record, settings=settings, link='pipe')
            self.assertEqual(last['stored'], {'411': 'dusk'}, 'through HX Edit\'s link the lists can\'t be read')


def hx_edit_list(rows):
    """HX Edit's Presets list (the pane state's "presets") for a reading's rows: its names, one per place."""
    return [name for _, name in rows]


class NamedTests(unittest.TestCase):
    """A save or a rename the editor sees keeps the place's number under the new name (review of f1bb8af, item 1):
    on Nick's Floor setlist 3 place 27 was 412 as "tew Preset" (2026-12-08) and as "BFDRI" (2026-12-15)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        floor_presets.save({SETLIST: moved(NAMES)}, self.folder)
        self.shown = hx_edit_list(moved(NAMES))

    def kept(self):
        return floor_presets.load(self.folder)

    def test_a_renamed_preset_keeps_its_number_and_its_look_goes(self):
        renamed = {'name': 'My New Name', 'scene': 'aurora', 'blocks': {}}
        for look in (renamed, dict(renamed, floor=390)):
            self.assertIsNone(floor_presets.number_for('3:6', look, self.kept()), 'before: the reading has the old name')
        self.assertTrue(floor_send.note_preset_name('3:6', 'My New Name', self.shown, self.folder))
        self.assertEqual(self.kept()[SETLIST][6], (390, 'My New Name'))
        for look in (renamed, dict(renamed, floor=390)):
            self.assertEqual(floor_presets.number_for('3:6', look, self.kept()), 390)
        self.assertEqual(floor_send.stored_scenes({LOOKS_KEY: {'3:6': renamed}}, numbers=self.kept()), {'390': 'aurora'})
        self.assertEqual(self.kept()[SETLIST][27], (412, 'Moved Lead'), 'the other places as they were')

    def test_a_moved_preset_renamed_keeps_its_own_number(self):
        self.assertTrue(floor_send.note_preset_name('3:27', 'BFDRI', self.shown, self.folder))
        self.assertEqual(floor_presets.number_for('3:27', {'name': 'BFDRI', 'scene': 'dusk'}, self.kept()), 412)

    def test_a_new_preset_saved_at_an_empty_place(self):
        self.assertIsNone(floor_presets.number_for('3:50', {'name': 'Fresh', 'scene': 'dusk'}, self.kept()))
        self.assertTrue(floor_send.note_preset_name('3:50', 'Fresh', self.shown, self.folder))
        self.assertEqual(floor_presets.number_for('3:50', {'name': 'Fresh', 'scene': 'dusk'}, self.kept()), BASE + 50)

    def test_only_while_hx_edits_list_is_the_reading(self):
        swapped = list(self.shown)
        swapped[23], swapped[24] = swapped[24], swapped[23]         # (moved in HX Edit since the reading)
        renamed_elsewhere = list(self.shown)
        renamed_elsewhere[40] = 'Not Seen'
        for shown in (swapped, renamed_elsewhere, None, self.shown[:100], 'names'):
            with self.subTest(shown=str(shown)[:30]):
                self.assertFalse(floor_send.note_preset_name('3:6', 'My New Name', shown, self.folder))
        self.assertEqual(self.kept(), {SETLIST: moved(NAMES)}, 'nothing noted')
        self.assertFalse(floor_send.note_preset_name('3:6', 'Fixed Clean', self.shown, self.folder), 'the same name')
        self.assertFalse(floor_send.note_preset_name('2:6', 'X', self.shown, self.folder), 'a setlist never read')
        self.assertFalse(floor_send.note_preset_name('3:200', 'X', self.shown, self.folder))
        self.assertFalse(floor_send.note_preset_name('3:6', '', self.shown, self.folder))
        self.assertFalse(floor_send.note_preset_name('bad', 'X', self.shown, self.folder))

    def test_hx_edits_row_at_that_place_may_already_have_the_new_name(self):
        shown = list(self.shown)
        shown[6] = 'My New Name'
        self.assertTrue(floor_send.note_preset_name('3:6', 'My New Name', shown, self.folder))

    def test_in_place_the_look_takes_the_new_name(self):
        import nam_catalog
        looks = {'3:6': {'name': 'Fixed Clean', 'scene': 'aurora', 'blocks': {}, 'floor': 390},
                 '3:27': {'name': 'Somebody Else', 'scene': 'dusk', 'blocks': {}}}
        written = {}
        with mock.patch.object(nam_catalog, 'load_settings', return_value={LOOKS_KEY: looks}), \
                mock.patch.object(nam_catalog, 'save_setting', side_effect=written.__setitem__):
            self.assertTrue(floor_send.note_preset_name('3:6', 'My New Name', self.shown, self.folder, same=True))
            self.assertEqual(written[LOOKS_KEY]['3:6'], dict(looks['3:6'], name='My New Name'))
            written.clear()
            self.shown[6] = 'My New Name'                           # (HX Edit's list shows the rename)
            self.assertTrue(floor_send.note_preset_name('3:27', 'Overwritten', self.shown, self.folder, same=True))
            self.assertEqual(written, {}, "a look under another name than the place's is another preset's")
            self.shown[27] = 'Overwritten'
            self.assertTrue(floor_send.note_preset_name('3:50', 'Save As', self.shown, self.folder, same=False))
            self.assertEqual(written, {}, 'Save As onto a place: its old look is not taken over')

    def test_the_pane_keeps_hx_edits_last_full_list(self):
        view = mock.Mock(names_seen=None)
        names = [f'P{n}' for n in range(128)]
        focus_view.FocusView._keep_names(view, {'preset': {'setlist': 3, 'number': 6}, 'presets': names})
        self.assertEqual(view.names_seen, {'setlist': 3, 'presets': names})
        focus_view.FocusView._keep_names(view, {'preset': {'setlist': 3, 'number': 6}, 'presets': None})
        self.assertEqual(view.names_seen['presets'], names, 'kept while the list is not read (around a save)')


class HeldTests(unittest.TestCase):
    """Not knowing the numbers never clears the Floor's preset looks (review of f1bb8af, item 2): while a look's setlist
    was never read and the look keeps no number, no look change goes (the Floor tools write the tables whole)."""
    LOOKS = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}},
                         '2:4': {'name': 'Other', 'scene': 'aurora', 'blocks': {}, 'floor': 260}}}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_which_setlists_are_unknown(self):
        looks = self.LOOKS[LOOKS_KEY]
        self.assertEqual(floor_presets.unknown(looks, {}), [SETLIST], 'a look with a kept number can go')
        self.assertEqual(floor_presets.unknown(looks, {SETLIST: moved()}), [], 'a setlist read: a look left out is cleared')
        self.assertEqual(floor_presets.unknown(dict(looks, **{'3:27': dict(looks['3:27'], floor=412)}), {}), [])
        self.assertEqual(floor_presets.unknown({'5:1': {'name': 'Empty', 'blocks': {}}}, {}), [], 'nothing to send')
        self.assertEqual(floor_presets.unknown({'5:1': {'name': 'B', 'blocks': {'HD2_AmpA': {'scene': 'x'}}}}, {}), [5])
        held = floor_send.held_back(self.LOOKS, {})
        self.assertEqual((held['event'], held['why'], held['setlists']), ('error', 'numbers-unknown', [SETLIST]))
        self.assertIsNone(floor_send.held_back(self.LOOKS, {SETLIST: moved()}))
        draft = dict(self.LOOKS, **{DRAFT_KEY: {'key': '6:1', 'look': {'name': 'D', 'scene': 'dusk', 'blocks': {}}}})
        self.assertEqual(floor_send.held_back(draft, {SETLIST: moved()}, shown=True)['setlists'], [6], 'the draft too')
        # (review of #74: a draft that takes the saved look off must not let the saved tables go without it)
        off = dict(self.LOOKS, **{DRAFT_KEY: {'key': '3:27', 'look': None}})
        self.assertEqual(focus_view.shown_looks(off), {'2:4': self.LOOKS[LOOKS_KEY]['2:4']})
        self.assertEqual(floor_send.held_back(off, {}, shown=True)['setlists'], [SETLIST], 'the saved look holds it')
        self.assertIsNone(floor_send.held_back({LOOKS_KEY: focus_view.shown_looks(off)}, {}, shown=True), 'once saved')

    def run_tool(self, settings, link, lists):
        store_path, record = self.folder / 'floor-send.json', self.folder / 'floor-sent.json'
        store_path.write_text(json.dumps({'backgrounds': {'assign': {'stored': {'260': 'aurora'}}}}), encoding='utf-8')
        ran = self.folder / 'ran'
        script = self.folder / 'tool.py'
        script.write_text(f'open({str(ran)!r}, "w").close()\nprint(\'{{"event": "done"}}\')\n', encoding='utf-8')
        with mock.patch.object(floor_presets, 'read_lists', return_value=lists), \
                mock.patch.object(floor_send, 'keep_looks', return_value=[]), \
                mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script)]):
            last = floor_send.run_tool('send', store_path, record, settings=settings, link=link)
        return last, ran.exists(), json.loads(store_path.read_text(encoding='utf-8'))

    def test_a_send_or_a_look_is_held_while_a_setlist_was_never_read(self):
        for link in ('usb', 'pipe'):
            with self.subTest(link=link):
                last, ran, store = self.run_tool(json.loads(json.dumps(self.LOOKS)), link, {})
                self.assertEqual((last['why'], ran), ('numbers-unknown', False), 'the tool never runs')
                self.assertEqual(store['backgrounds']['assign']['stored'], {'260': 'aurora'}, 'the file as it was')

    def test_once_a_reading_works_it_goes(self):
        last, ran, store = self.run_tool(json.loads(json.dumps(self.LOOKS)), 'usb', {SETLIST: moved(NAMES)})
        self.assertEqual((last['event'], ran), ('done', True))
        self.assertEqual(store['backgrounds']['assign']['stored'], {'412': 'dusk', '260': 'aurora'})
        last, ran, _ = self.run_tool(json.loads(json.dumps(self.LOOKS)), 'pipe', {})
        self.assertEqual((last['event'], ran), ('done', True), 'through HX Edit: the kept reading')

    def test_no_looks_nothing_held(self):
        last, ran, _ = self.run_tool({LOOKS_KEY: {}}, 'usb', {})
        self.assertEqual((last['event'], ran), ('done', True))


class KeptNumberTests(unittest.TestCase):
    SCENES = {'studio': {}, 'dusk': {}}

    def test_the_number_is_kept_with_the_look(self):
        settings = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}, 'floor': 412},
                                '3:5': {'name': 'X', 'scene': 'dusk', 'blocks': {}, 'floor': 'no'}}}
        looks = focus_view.preset_looks(settings)
        self.assertEqual(looks['3:27']['floor'], 412)
        self.assertNotIn('floor', looks['3:5'])
        preset = {'setlist': 3, 'number': 27, 'name': 'Moved Lead'}
        got = focus_view.look_change(settings, {'scope': 'preset', 'preset': {'setlist': 3, 'number': 27}, 'scene': 'studio'},
                                     preset, self.SCENES, {}, {})
        self.assertEqual(got[LOOKS_KEY]['3:27']['floor'], 412, 'a change on the same preset keeps its number')

    def test_a_look_taken_by_another_preset_drops_the_number(self):
        settings = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}, 'floor': 412}}}
        other = {'setlist': 3, 'number': 27, 'name': 'Somebody Else'}
        new = focus_view.look_change(settings, {'scope': 'preset', 'preset': {'setlist': 3, 'number': 27}, 'scene': 'studio'},
                                     other, self.SCENES, {}, {})
        self.assertNotIn('floor', new[LOOKS_KEY]['3:27'], 'a new look for the preset now at that place')
        adopted = focus_view.look_change(settings, {'scope': 'preset', 'preset': {'setlist': 3, 'number': 27}, 'adopt': True},
                                         other, self.SCENES, {}, {})
        self.assertEqual(adopted[LOOKS_KEY]['3:27'], {'name': 'Somebody Else', 'scene': 'dusk', 'blocks': {}})

    def test_save_as_elsewhere_drops_the_number(self):
        draft = {'name': 'Moved Lead', 'scene': 'studio', 'blocks': {}, 'floor': 412}
        settings = {LOOKS_KEY: {}, DRAFT_KEY: {'key': '3:27', 'look': draft}}
        self.assertEqual(focus_view.draft_saved(settings, '3:27')[LOOKS_KEY]['3:27']['floor'], 412)
        self.assertNotIn('floor', focus_view.draft_saved(settings, '3:40', 'Copy')[LOOKS_KEY]['3:40'])


if __name__ == '__main__':
    unittest.main()
