'use strict';
// lib/shortcuts.js: the start menu and desktop links the user asks for in the menu.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const shortcuts = require('../lib/shortcuts.js');

const places = {startMenu: path.join('S', 'Programs'), desktop: 'D'};
function run({answer, packaged = true, fails = false}) {
  const written = [], asked = [];
  const dialog = {showMessageBox: async (_, options) => { asked.push(options); return {response: asked.length === 1 ? answer(options.buttons) : 0}; }};
  const shell = {writeShortcutLink: (file, how, details) => { written.push({file, how, details}); return !fails; }};
  return shortcuts.make({dialog, shell, places, packaged, exe: path.join('P', 'HX Unbound.exe'), window: null, platform: 'win32'}).then(() => ({written, asked}));
}
const button = words => buttons => buttons.findIndex(b => words.test(b));

test('the user chooses where; each link starts the program in its own folder', async () => {
  const both = await run({answer: button(/and desktop/i)});
  assert.deepEqual(both.written.map(w => w.file), [path.join('S', 'Programs', 'HX Unbound.lnk'), path.join('D', 'HX Unbound.lnk')]);
  const {details, how} = both.written[0];
  assert.equal(how, 'create');
  assert.deepEqual([details.target, details.cwd, details.icon, details.iconIndex], [path.join('P', 'HX Unbound.exe'), 'P', path.join('P', 'HX Unbound.exe'), 0]);
  assert.deepEqual((await run({answer: button(/^start menu$/i)})).written.map(w => w.file), [path.join('S', 'Programs', 'HX Unbound.lnk')]);
  assert.deepEqual((await run({answer: button(/^desktop$/i)})).written.map(w => w.file), [path.join('D', 'HX Unbound.lnk')]);
});

test('Cancel, the Escape answer, writes nothing', async () => {
  const {written, asked} = await run({answer: button(/cancel/i)});
  assert.equal(written.length, 0);
  assert.equal(asked[0].buttons[asked[0].cancelId], 'Cancel');
});

test('a link that could not be written is said', async () => {
  const {asked} = await run({answer: button(/^desktop$/i), fails: true});
  assert.match(asked[1].message, /not (be )?(made|created)/i);
});

test('run from the sources there is nothing to link to, and it says so', async () => {
  const {written, asked} = await run({answer: () => 0, packaged: false});
  assert.equal(written.length, 0);
  assert.equal(asked.length, 1);
  assert.match(asked[0].message, /packaged/i);
});
