'use strict';
// lib/menu.js: what the menu bar says, what can be chosen, and which keys a page's script takes.
const test = require('node:test');
const assert = require('node:assert');
const {shared, nowOf, template, refresh, shortcuts, pressed} = require('../lib/menu.js');

const STATE = {preset: {setlist: 0, number: 1, name: 'A'}, selected: {dsp: 0, id: 'block2'}, snapshots: ['Clean', 'Rock & Roll'], snapshot: 1, undo: true, redo: false};
const SYSTEMS = ['win32', 'linux', 'darwin'];
const items = (state, front = 'workbench', system = 'win32') => Object.fromEntries(template(nowOf(state, front), () => {}, system).flatMap(menu => menu.submenu).filter(i => i.id).map(i => [i.id, i]));

test('nothing of a preset can be chosen without one', () => {
  const on = Object.values(items(null)).filter(i => i.enabled).map(i => i.id);
  assert.deepEqual(on, ['extractBackup', 'preferences', 'shortcuts', 'quit', 'fullscreen', 'help', 'logs', 'updates', 'releaseNotes', 'about']);
});

test('the guide can be chosen where it is, and a page may ask for some entries only', () => {
  const guide = system => there => template({...nowOf(STATE, 'workbench'), guide: there}, () => {}, system).at(-1).submenu.find(i => i.id === 'guide').enabled;
  for (const system of SYSTEMS) assert.deepEqual([false, true].map(guide(system)), [false, true], system);
  assert.deepEqual(['cut', 'presets', 'quit', 'backup', 'constructor', null].map(shared), [true, true, false, false, false, false]);
});

for (const system of SYSTEMS) test('a file job that runs can be stopped, and a stopped restore continued: ' + system, () => {
  const able = (state, more) => {
    const found = Object.fromEntries(template({...nowOf(state, 'workbench'), ...more}, () => {}, system).find(menu => menu.label === '&File').submenu.filter(i => i.id).map(i => [i.id, i.enabled]));
    return [found.filesStop, found.restoreContinue];
  };
  assert.deepEqual(able(STATE, {}), [false, false]);
  assert.deepEqual(able(STATE, {running: true, stopped: true}), [true, false]);
  assert.deepEqual(able(STATE, {running: false, stopped: true}), [false, true]);
  assert.deepEqual(able(null, {running: true, stopped: true}), [true, false], 'files are extracted without a Floor too');
  assert.deepEqual(able(null, {running: false, stopped: true}), [false, false]);
});

test('what can be chosen follows the state', () => {
  const now = items(STATE);
  assert.equal(now.undo.enabled, true);
  assert.equal(now.redo.enabled, false);
  assert.equal(now.cut.enabled, true);
  assert.equal(items({...STATE, selected: {dsp: 0, id: 'inputA'}}).cut.enabled, false);
  assert.equal(items({...STATE, selected: {dsp: 0, id: 'inputA'}}).copy.enabled, true, 'its settings');
  assert.equal(items({...STATE, selected: null}).copy.enabled, false);
  assert.equal(items(STATE, 'focus').rename.enabled, false, 'Focus Mode has no rename');
  assert.deepEqual([now.snapshot0.checked, now.snapshot1.checked, now.snapshot2], [false, true, undefined]);
  assert.equal(now.snapshot1.label, '&2: Rock && Roll');
});

test('no key is taken by the menu itself, and none stands twice', () => {
  const all = Object.values(items(STATE)).filter(i => i.accelerator);
  assert.ok(all.every(i => i.registerAccelerator === false));
  assert.equal(new Set(all.map(i => i.accelerator)).size, all.length);
});

test('the keys taken on a page are not the ones it does itself', () => {
  const ids = page => shortcuts(page).map(k => k.id);
  for (const id of ['save', 'undo', 'redo', 'clear', 'quit', 'about']) assert.ok(!ids('workbench').includes(id), id);
  assert.ok(ids('focus').includes('save') && !ids('focus').includes('undo') && !ids('focus').includes('rename'));
  assert.deepEqual(shortcuts('workbench').find(k => k.id === 'copySnapshot'), {id: 'copySnapshot', key: 'c', shift: true, alt: false});
  assert.deepEqual(shortcuts('workbench').find(k => k.id === 'exportSetlist'), {id: 'exportSetlist', key: 'e', shift: false, alt: true});
  assert.ok(ids('workbench').includes('renameSnapshot') && !ids('focus').includes('renameSnapshot') && !ids('command').includes('renameSnapshot'));
  assert.deepEqual(pressed('redo', 'focus'), {keyCode: 'Z', modifiers: ['control', 'shift']});
  assert.equal(pressed('save', 'focus'), null);
  assert.equal(pressed('copy', 'workbench'), null);
});

test('a new state goes into the menu that is there, but for other names', () => {
  const made = {}, menu = {getMenuItemById: id => made[id] = made[id] || {}}, before = nowOf(STATE, 'workbench');
  assert.equal(refresh(menu, before, nowOf({...STATE, snapshot: 0, redo: true}, 'workbench')), true);
  assert.deepEqual([made.redo.enabled, made.snapshot0.checked, made.snapshot1.checked], [true, true, false]);
  assert.equal(refresh(menu, before, nowOf({...STATE, snapshots: ['Other', 'x']}, 'workbench')), false);
  assert.equal(refresh(null, null, before), false);
});

test('on the command page nothing of the chain can be changed, by menu or key', () => {
  const now = items(STATE, 'command'), keys = shortcuts('command').map(k => k.id);
  for (const id of ['cut', 'copy', 'paste', 'pasteBefore', 'pasteAfter', 'clear', 'resetBlock', 'userDefault', 'factoryDefault', 'clearAll', 'clearAssignments', 'rename']) {
    assert.equal(now[id].enabled, false, id);
    assert.ok(!keys.includes(id), id);
  }
  for (const id of ['save', 'undo', 'redo']) assert.ok(!keys.includes(id), id);
  assert.ok(now.command.enabled && now.geq.enabled && now.undo.enabled && keys.includes('snapshot0'));
});

test('Select All is the Workbench\u2019s: the other pages keep their own Ctrl+A', () => {
  assert.deepEqual([items(STATE).selectAll.accelerator, items(STATE).selectAll.label], ['Ctrl+A', '&Select All']);
  for (const page of ['workbench', 'focus', 'command']) {
    assert.equal(items(STATE, page).selectAll.enabled, page === 'workbench', page);
    assert.ok(!shortcuts(page).some(k => k.key === 'a' && !k.shift && !k.alt), page);
  }
  assert.deepEqual(pressed('selectAll', 'workbench'), {keyCode: 'A', modifiers: ['control']});
});

test('every entry for a file has its dialog', () => {
  const source = require('node:fs').readFileSync(require.resolve('../lib/choose.js'), 'utf8'), now = items(STATE);
  for (const id of ['importPresets', 'exportPreset', 'importSetlist', 'exportSetlist', 'importBundle', 'exportBundle', 'backup', 'extractBackup', 'restoreBackup']) {
    assert.ok(now[id].enabled, id);
    assert.ok(source.includes(id + ': {'), id);
  }
});
