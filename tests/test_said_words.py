"""Words said close together on a page (said_words.js): each can be read, and none is there twice."""
import json
import unittest

from test_focus_view import NODE, ROOT, run_js_source

# A box of a page: each line is 30 px high.
WORLD = '''
let now = 0, innerHeight = 600;
const Date = {now: () => now}, document = {createElement: () => ({dataset: {}, textContent: ''})};
const box = {hidden: true, children: [], getBoundingClientRect: () => ({bottom: 66 + 30 * box.children.length}),
  set textContent(_) { box.children = []; },
  replaceChildren(...lines) { box.children = lines; for (const line of lines) line.remove = () => { box.children = box.children.filter(l => l !== line); }; }};
const say = (at, words, below) => { now = at; return sayWords(box, words, below); };
const lines = () => box.hidden ? [] : box.children.map(line => line.textContent);
'''


@unittest.skipUnless(NODE, 'node is not installed')
class SaidWordsTests(unittest.TestCase):
    def lines(self, steps, result='lines()'):
        return run_js_source(WORLD + (ROOT / 'said_words.js').read_text(encoding='utf-8').replace("'use strict';", '') + steps, result)

    def said(self, *pairs):
        return self.lines(''.join(f'say({at}, {json.dumps(words)});' for at, words in pairs))

    def test_words_said_close_together_stand_under_each_other(self):
        self.assertEqual(self.said((0, 'one'), (20, 'two')), ['one', 'two'])
        self.assertEqual(self.said((0, 'one'), (1500, 'two'), (2500, 'three')), ['two', 'three'])
        self.assertEqual(self.said((0, 'one'), (2100, 'two')), ['two'])

    def test_the_same_words_stand_there_once(self):
        self.assertEqual(self.said((0, 'one'), (10, 'one')), ['one'])
        self.assertEqual(self.said((0, 'one'), (10, 'two'), (20, 'one')), ['two', 'one'])

    def test_progress_is_replaced_and_what_was_said_before_it_stays(self):
        self.assertEqual(self.said((0, '3 of 40 ...'), (100, '4 of 40 ...'), (200, 'done\u2026'), (300, 'done')), ['done'])
        self.assertEqual(self.said((0, 'left alone'), (100, '4 of 40 ...'), (200, 'done')), ['left alone', 'done'])

    def test_a_few_lines_at_most_and_none_out_of_the_window(self):
        self.assertEqual(self.said(*((n, str(n)) for n in range(6))), ['2', '3', '4', '5'])
        self.assertEqual(self.lines("innerHeight = 220; for (const n of [1, 2, 3]) say(n, 'line ' + n);"), ['line 2', 'line 3'])
        self.assertEqual(self.lines("innerHeight = 220; for (const n of [1, 2, 3]) say(n, 'line ' + n, 0);"), ['line 1', 'line 2', 'line 3'])

    def test_more_words_are_shown_for_longer(self):
        self.assertEqual(self.lines("const stay = [say(0, 'one'), say(5, 'two'), say(9, '')];", '[stay, box.hidden]'), [[6000, 8000, 0], True])

    def test_what_was_hidden_or_emptied_does_not_come_back(self):
        self.assertEqual(self.lines("say(0, 'one'); box.hidden = true; say(5, 'two');"), ['two'])
        self.assertEqual(self.lines("say(0, 'one'); box.textContent = ''; say(5, 'two');"), ['two'])

    def test_both_pages_show_what_they_say_with_it(self):
        for name in ('workbench.html', 'focus_view.html'):
            page = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('<script src="said_words.js"></script>', page)
            self.assertIn("const box = $('toast'), stay = sayWords(box, ", page)


if __name__ == '__main__':
    unittest.main()
