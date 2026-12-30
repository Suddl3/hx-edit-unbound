'use strict';
// lib/keys.js: what the window itself does with a key, and the About words.
const test = require('node:test');
const assert = require('node:assert');
const {keyAction, about, help} = require('../lib/keys.js');
const {ENTRIES} = require('../lib/menu.js');

const down = (key, more = {}) => ({type: 'keyDown', key, control: false, shift: false, alt: false, meta: false, isAutoRepeat: false, ...more});
// Each system with its main key, as Electron's input has it and as the words say it
for (const [system, main, shown] of [['win32', 'control', 'Ctrl'], ['linux', 'control', 'Ctrl'], ['darwin', 'meta', 'Cmd']]) {
const taken = input => keyAction(input, system), words = about('1.2.3', system), here = key => key.replace(/Ctrl/g, shown), other = main === 'meta' ? 'control' : 'meta';

test(system + ': the window takes F1, F11 and Ctrl+Q and nothing the pages use', () => {
  assert.equal(taken(down('F1')), 'help');
  assert.equal(taken(down('F11')), 'fullscreen');
  assert.equal(taken(down('q', {[main]: true})), 'close');
  for (const [key, more] of [['z', {[main]: true}], ['y', {[main]: true}], ['s', {[main]: true}], ['Escape'], ['Delete'], ['F2'], ['Enter'], ['q'],
                             ['F1', {isAutoRepeat: true}]]) assert.equal(taken(down(key, more)), null, key);
  assert.equal(taken(down('q', {[other]: true})), null);
  assert.equal(taken({...down('F1'), type: 'keyUp'}), null);
});

test(system + ': Alt+Enter opens the preferences, and only that', () => {
  assert.equal(taken(down('Enter', {alt: true})), 'preferences');
  for (const more of [{}, {alt: true, [main]: true}, {alt: true, shift: true}, {[main]: true}]) assert.equal(taken(down('Enter', more)), null);
  assert.equal(taken(down('F1', {alt: true})), null);
});

test(system + ': Ctrl+Shift+M opens the Command Center and Ctrl+Shift+G the Global EQ', () => {
  assert.equal(taken(down('M', {[main]: true, shift: true})), 'command');
  assert.equal(taken(down('g', {[main]: true, shift: true})), 'geq');
  assert.equal(taken(down('m', {[main]: true})), null);
  for (const key of ['Ctrl+Shift+M', 'Ctrl+Shift+G'].map(here)) assert.ok(words.detail.includes(key), key);
});

test(system + ': About lists the keys, those of the pages too', () => {
  for (const key of ['F1', 'Ctrl+Q', 'Ctrl+S', 'Ctrl+Z', 'Ctrl+Y', 'F2', 'Delete', 'Escape'].map(here)) assert.ok(words.detail.includes(key), key);
  assert.ok(words.detail.includes(system === 'darwin' ? '\nCtrl+Cmd+F: full screen' : '\nF11: full screen'));
  assert.ok(words.message.includes('1.2.3'));
});

test(system + ': About lists every key the menu shows', () => {
  const listed = words.detail.split('\n').flatMap(line => line.split(':')[0].split(', '));
  const keys = ENTRIES.flatMap(([, entries]) => entries.filter(entry => entry && entry.key).map(entry => entry.key));
  assert.ok(keys.length > 15);
  // (a Mac's own for four of them: lib/menu.js)
  const MACS = {'Alt+Enter': 'Cmd+,', F11: 'Ctrl+Cmd+F', 'Ctrl+Alt+I': 'Cmd+Option+I', 'Ctrl+Alt+E': 'Cmd+Option+E'};
  assert.deepEqual(keys.map(key => system === 'darwin' && MACS[key] || here(key)).filter(key => !listed.includes(key)), []);
});
}

test('Help has a button for the guide of HX Edit only where it is', () => {
  assert.deepEqual([help(false).buttons.length, help(true).buttons.length], [1, 2]);
  assert.ok(help(true).buttons[1].includes('guide') && help(true).cancelId === 0);
});

test('Help names menu entries that are there', () => {
  const words = help(), entries = ENTRIES.flatMap(([menu, list]) => list.filter(Boolean).map(entry => `${menu} > ${entry.label}`.replace(/&|\.\.\./g, '')));
  const named = words.detail.match(/(File|Edit|Window|Help) > [A-Z][a-z]+( [A-Z][a-z]+)*/g);
  assert.ok(named.length > 3);
  assert.deepEqual(named.filter(name => !entries.includes(name)), []);
});
