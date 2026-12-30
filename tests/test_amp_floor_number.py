"""A capture at its one number on a version Floor is on the Floor everywhere in the library (row.floorNumbers,
workbench.library_view): card, filters, versions, the Delete questions; an amp there without a library row can be taken off;
and a send that waits can be taken back where the host says so. A simulated store and node, no device."""
import json
from pathlib import Path
import unittest

import floor_amps
import workbench

import test_amp_live
from test_amp_live import FIRMWARE, LiveStore, live
from test_amp_page import SOURCE as AMP_SOURCE, amp
from test_floor_amps import set_record
from test_focus_view import NODE
from test_lite_store_ui import FAKE_DOM
from test_store_floor_pages import between, js

ROOT = Path(__file__).resolve().parents[1] / 'src'
PAGE = (ROOT / 'workbench.html').read_text(encoding='utf-8')
MORE_DOM = FAKE_DOM.replace('style: {}', 'style: {}, get lastChild() { return this.children[this.children.length - 1]; }, setAttribute() {}, replaceChildren(...items) { this.children = items; }, '
                            'querySelector() { return null; }, querySelectorAll() { return []; }, contains() { return false; }')


class FloorTests(unittest.TestCase):
    setUp, exports, sender, click = (vars(test_amp_live.AmpSenderTests)[name] for name in ('setUp', 'exports', 'sender', 'click'))

    def view(self, store):
        return workbench.library_view(self.library, shown=True, amps=floor_amps.amps_view(self.library, FIRMWARE, store.summary, store.listed or []))

    def rows(self, store):
        return {row['id']: row for row in self.view(store)['rows']}

    def test_a_sent_amp_is_on_the_floor_and_one_that_waits_is_not(self):
        _, store = self.click({'do': 'send', 'num': 5, 'variants': ['original', 'light16']})
        floor_amps.queue_send(self.library, self.b, 6, ['original'])
        rows = self.rows(store)
        self.assertEqual([rows[self.a][k] for k in ('onFloor', 'floorNumbers', 'floorWhere')], [True, {'original': 5, 'light16': 5}, 'Number 5'])
        self.assertEqual([rows[self.b][k] for k in ('onFloor', 'floorNumbers', 'floorWhere')], [False, {}, 'Goes to number 6'])
        self.assertNotIn('floorNumbers', workbench.library_view(self.library)['rows'][0])      # (other Floors: as they were)

    def test_a_copy_from_before_the_versions_that_is_to_be_sent_again_is_there_still(self):
        set_record(self.library, self.a, 'floorStore', {'state': 'needs-resend', 'idx': 8, 'cid': '11' * 16})
        [row] = [r for r in self.view(LiveStore(self.exports))['rows'] if r['id'] == self.a]
        self.assertEqual([row[k] for k in ('onFloor', 'floorNumbers', 'floorWhere')], [True, {'full': 8}, 'Number 8'])

    def remove(self, idx, cid):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        said = []
        live.remove_number(store, self.library, idx, cid, FIRMWARE, said.append).join(30)
        return said[-1], store

    def test_an_amp_without_a_library_row_comes_off_by_its_number(self):
        _, store = self.click({'do': 'send', 'num': 5, 'variants': ['original', 'light16']})
        cid = f'{floor_amps.amp_id(self.a, self.library.entries()[self.a]):08x}'
        spots = floor_amps.amps_view(self.library, FIRMWARE, store.summary, [])['numbers']
        self.assertNotIn('amp', spots['5'])
        asked = workbench.checked_store_remove({'do': 'storeRemoveNumber', 'value': {'idx': 5, 'cid': cid}})
        self.assertEqual(asked, (5, bytes.fromhex(cid)))
        self.assertIn('is in your library', self.remove(*asked)[0])
        self.library.remove(self.a)
        spots = floor_amps.amps_view(self.library, FIRMWARE, store.summary, [])['numbers']
        self.assertEqual(spots['5']['amp'], cid)
        view = workbench.amps_with_store({'numbers': spots, 'rows': {}}, slots := {'state': 'read', 'lo': 1, 'hi': 128, 'lite': True, 'slots': []}, (), {})
        self.assertTrue(view)
        self.assertEqual([(s['idx'], s['cid']) for s in slots['slots']], [(5, cid)])
        self.assertIn('another capture', self.remove(5, bytes(3) + b'\1')[0])
        self.users = {'state': 'known', 'presets': ['003 Clean'], 'beside': 0}
        self.assertEqual(self.remove(*asked)[0], 'Model 5 is used by 003 Clean. Nothing was removed.')
        self.assertEqual(len(self.floor.region), 2)
        self.users = {'state': 'known', 'presets': [], 'beside': 0}
        words, store = self.remove(*asked)
        self.assertEqual((words, self.floor.region, store.summary), ('Removed from the Floor: Model 5', {}, {}))
        self.assertEqual(self.remove(*asked)[0], 'Model 5 was already empty')


HERE = {'id': 'a', 'name': 'Jet', 'irSlots': [], 'floorModels': {}, 'floorNumbers': {'original': 4}, 'onFloor': True, 'versions': [{'key': 'pedal'}]}
ALSO = {**HERE, 'id': 'b', 'name': 'Fig', 'floorNumbers': {'original': 9, 'full': 9}}
AWAY = {**HERE, 'id': 'c', 'name': 'Oak', 'floorNumbers': {}, 'onFloor': False}
OLD = {'id': 'd', 'name': 'Elm', 'irSlots': [], 'floorModels': {'original': 8}}


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(unittest.TestCase):
    WORDS = between(PAGE, 'const onFloor = row =>', '\n') + '\n' + between(PAGE, 'const storeModelsWords = row =>', '\n') + '\n'

    def test_card_filters_and_versions_say_the_number(self):
        badges = (ROOT / 'engine_badge.js').read_text(encoding='utf-8').replace("'use strict';", '')
        rows = json.dumps([HERE, AWAY, OLD])
        got = js(f'{rows}.map(r => [onFloor(r), storeModelsWords(r), workbenchStoreVersionPlace(r, "original", true).text, '
                 'engineBadgeVersions(r, false).filter(b => b.onFloor).map(b => b.key)])', self.WORDS + badges)
        self.assertEqual(got, [[True, 'Number 4', 'On the Floor: Number 4', ['original']], [False, '', 'Only on this PC', []],
                               [True, 'Model 8', 'On the Floor: Model 8', ['original']]])

    def asked_one(self, row):
        line = next(x for x in PAGE.splitlines() if 'remove.onclick = async' in x and "'Delete “' + row.name" in x)
        prelude = self.WORDS + f'const row = {json.dumps(row)}, slots = [], remove = {{}}, said = [], libAsk = () => {{}};\n' \
            'const confirmBox = words => { said.push(words); return false; };\n' + line + '\nremove.onclick();\n'
        return js('said[0]', prelude)

    def test_the_question_for_one_names_the_number(self):
        self.assertIn('The Floor keeps it at number 4.', self.asked_one(HERE))
        self.assertIn('It is not on the Floor.', self.asked_one(AWAY))
        self.assertIn('in its capture store (Model 8)', self.asked_one(OLD))

    def asked_many(self, rows):
        prelude = (MORE_DOM + self.WORDS + between(PAGE, 'function libManySide(rows) {', '\n}\n') + '\n}\n'
                   'const catalog = {scenes: {}}, image = () => el("img"), libPicture = () => [], PICK_KEY = "Ctrl", libManyFloor = () => el("div"), said = [];\n'
                   'const confirmBox = words => { said.push(words); return false; };\n'
                   f'libManySide({json.dumps(rows)}); made.find(n => n.cls === "btn danger").onclick();\n')
        return js('said[0]', prelude)

    def test_the_question_for_many_names_the_numbers(self):
        self.assertIn('2 of them are on the Floor (numbers 4, 9), which keeps them: ', self.asked_many([ALSO, HERE, AWAY]))
        self.assertIn('1 of them is on the Floor (number 4), which keeps it: ', self.asked_many([HERE, AWAY]))
        self.assertIn('None of them is on the Floor.', self.asked_many([AWAY, AWAY]))
        self.assertIn('1 of them is on the Floor, which keeps it: ', self.asked_many([OLD, AWAY]))

    def test_floor_slots_take_an_amp_off_that_has_no_library_row(self):
        from test_store_remove_number import PageTests as Slots
        slots = Slots()
        amps = {'state': 'ok', 'kind': 0, 'variant': None, 'kindName': 'Amp versions', 'versions': True}
        slots.SS = {**Slots.SS, 'slots': [{**amps, 'idx': 5, 'name': 'Gone', 'id': None, 'cid': '0badcafe'},
                                          {**amps, 'idx': 6, 'name': 'Fig', 'id': 'a'}]}
        found = slots.side(5, click=True)
        self.assertEqual(found['sent'], [['library', {'do': 'storeRemoveNumber', 'value': {'idx': 5, 'cid': '0badcafe'}}]])
        self.assertIn('Every version at that number comes off.', found['confirmed'][0][0])
        self.assertEqual(slots.side(6)['buttons'], [])          # (its own row takes it off)

    def amp_page(self, row, code, amps=None):
        lib = {'amps': {'shown': True, 'nextFree': 4, 'numbers': {}, 'rows': {'a': row}, **(amps or {})}, 'rows': []}
        prelude = (MORE_DOM + 'const sent = [], document = {body: el("body"), activeElement: null, querySelector: () => null}, '
                   'addEventListener = () => {}, removeEventListener = () => {}, setInterval = () => 0, clearInterval = () => {};\n'
                   'const ask = (kind, value) => sent.push([value.do, value.id, value.value === undefined ? null : value.value]), confirmBox = async () => false;\n'
                   'const engineBadgeNode = () => el("i"), engineBadgeNodeAt = () => el("i"), image = () => el("img"), libPicture = () => [], libFromWords = () => "";\n'
                   f'let lib = {json.dumps(lib)};\nconst jet = {{id: "a", name: "Jet"}};\n'
                   "const texts = tag => made.filter(n => n.tag === tag).map(n => n.text);\n" + AMP_SOURCE.replace("'use strict';", ''))
        return js(f'(() => {{ {code} }})()', prelude)

    def side(self, row, press=None):
        return self.amp_page(row, 'const box = ampSideBox(jet); const words = [texts("h5")[0], texts("button").filter(Boolean)]; '
                             + (f'made.find(n => n.text === {json.dumps(press)}).onclick({{stopPropagation() {{}}}}); ' if press else '')
                             + 'return [...words, sent];')

    def test_a_send_that_waits_is_taken_back_where_the_host_says_it_can_be(self):
        waits = amp(4, original='going')
        head, buttons, sent = self.side({**waits, 'takeBack': 4}, 'Take it back')
        self.assertEqual((head, sent), ('Goes to number 4', [['ampCancel', 'a', None]]))
        self.assertIn('Take it back', buttons)
        self.assertNotIn('Take off the Floor', buttons)
        head, buttons, _ = self.side(waits)                      # (the other program: its queue is taken off as before)
        self.assertNotIn('Take it back', buttons)
        self.assertIn('Take off the Floor', buttons)
        head, buttons, _ = self.side({**amp(4, original='floor', full='going'), 'takeBack': 4})
        self.assertEqual(head, 'On the Floor \u00b7 number 4')
        self.assertTrue({'Take it back', 'Take off the Floor'} <= set(buttons))
        listed = self.amp_page({**waits, 'takeBack': 4}, 'ampAct(jet, lib.amps.rows.a); return texts("button");')
        self.assertEqual(listed, ['Take it back'])

    def test_a_number_is_taken_from_the_click_on_where_sends_go_in_turn(self):
        code = 'ampSendNow(jet, 4, ["original"]); return [lib.amps.nextFree, (lib.amps.numbers["4"] || {}).id || null];'
        self.assertEqual(self.amp_page(amp(None, original='pc'), code, {'inTurn': True, 'numbers': {'5': {'id': 'x'}}}), [6, 'a'])
        self.assertEqual(self.amp_page(amp(None, original='pc'), code), [4, None])

    def test_a_message_drawn_before_the_click_does_not_free_the_number(self):
        code = ('ampSendNow(jet, 4, ["original"]); const old = () => ({inTurn: true, nextFree: 4, numbers: {}, rows: {}}), got = []; '
                'let amps = old(); ampStillTaken(amps); got.push(amps.nextFree); '
                'ampDoneArrived({id: "a"}); amps = old(); ampStillTaken(amps); got.push(amps.nextFree); return got;')
        self.assertEqual(self.amp_page(amp(None, original='pc'), code, {'inTurn': True}), [5, 4])

    def test_a_refused_send_offers_the_free_number_not_the_taken_one(self):
        amps = {'nextFree': 7, 'numbers': {'4': {'id': 'x', 'name': 'Fig', 'what': 'amp'}}}
        code = ('ampSendNow(jet, 4, ["original"]); ampDoneArrived({id: "a", ok: false, words: "taken"}); '
                'const b = made.filter(n => n.tag === "button").pop(); b.onclick(); return [b.text, sent.pop()[2].num];')
        self.assertEqual(self.amp_page(amp(None, original='pc'), code, amps), ['Send A2 Lite to number 7', 7])


if __name__ == '__main__':
    unittest.main()
