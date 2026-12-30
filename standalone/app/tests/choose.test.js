'use strict';
// lib/choose.js: the pane's dialogs, with the dialogs given by the test.
const test = require('node:test');
const assert = require('node:assert');
const {choose, saveName} = require('../lib/choose.js');

const tools = (answer, log = []) => ({
  log, window: 'W',
  dialog: {showOpenDialog: async (w, options) => { log.push(['open', w, options]); return answer; },
           showSaveDialog: async (w, options) => { log.push(['save', w, options]); return answer; }},
  shrink: async file => { log.push(['shrink', file]); return 'C:/tmp/workbench-picture-a.png'; },
});
const picked = (...filePaths) => ({canceled: false, filePaths});

test('each kind opens its own dialog and gives the chosen paths', async () => {
  for (const [kind, extension, properties] of [['nam', 'nam', ['openFile', 'multiSelections']], ['settingsOpen', 'json', ['openFile']]]) {
    const t = tools(picked('a.' + extension, 'b.' + extension));
    assert.deepEqual(await choose(t, kind, null), {kind, id: null, paths: ['a.' + extension, 'b.' + extension]});
    assert.deepEqual(t.log[0][2].properties, properties);
    assert.deepEqual(t.log[0][2].filters[0].extensions, [extension]);
    assert.equal(t.log[0][1], 'W');
  }
  for (const kind of ['namFolder', 'export']) {
    const t = tools(picked('folder'));
    assert.deepEqual((await choose(t, kind, 'x'.repeat(32))).paths, ['folder']);
    assert.deepEqual(t.log[0][2].properties, ['openDirectory']);
  }
});

test('the developer file of a firmware is one .live.json', async () => {
  const t = tools(picked('a.live.json'));
  assert.deepEqual(await choose(t, 'liveJson', null), {kind: 'liveJson', id: null, paths: ['a.live.json']});
  assert.deepEqual([t.log[0][2].properties, t.log[0][2].filters[0].extensions], [['openFile'], ['live.json', 'json']]);
});

test('a settings file to write is a save dialog with a name', async () => {
  const t = tools({canceled: false, filePath: 'C:/x/s.json'});
  assert.deepEqual(await choose(t, 'settingsSave', null), {kind: 'settingsSave', id: null, paths: ['C:/x/s.json']});
  assert.equal(t.log[0][2].defaultPath, 'HX Unbound settings.json');
});

test('a picture is made small and the small one is given, with the capture id', async () => {
  const t = tools(picked('big.webp'));
  assert.deepEqual(await choose(t, 'picture', 'abc'), {kind: 'picture', id: 'abc', paths: ['C:/tmp/workbench-picture-a.png']});
  assert.deepEqual(t.log[1], ['shrink', 'big.webp']);
});

test('export of a preset or setlist is a save dialog, its kind made here, its name from the Floor', async () => {
  const t = tools({canceled: false, filePath: 'C:/x/a.hlx'});
  assert.deepEqual(await choose(t, 'exportPreset', null, 'Big/Clean?'), {kind: 'exportPreset', id: null, paths: ['C:/x/a.hlx']});
  assert.equal(t.log[0][2].defaultPath, 'Big_Clean_.hlx');
  const s = tools({canceled: false, filePath: 'C:/x/a.hls'});
  await choose(s, 'exportSetlist', null, '');
  assert.equal(s.log[0][2].defaultPath, 'Setlist.hls');
  assert.equal(saveName('CON.', 'Preset'), 'CON_');
});

test('files in and out: their endings, and a folder for what is extracted', async () => {
  for (const [kind, extension] of [['importPresets', 'hlx'], ['importSetlist', 'hls'], ['importBundle', 'hlb'], ['restoreBackup', 'hxb']]) {
    const t = tools(picked('a.' + extension));
    assert.deepEqual((await choose(t, kind, null)).paths, ['a.' + extension]);
    assert.deepEqual(t.log[0][2].filters[0].extensions, [extension]);
    assert.equal(t.log[0][2].properties.includes('multiSelections'), kind === 'importPresets');
  }
  for (const [kind, name] of [['exportBundle', /^Helix setlists\.hlb$/], ['backup', /^Helix Floor \d{4}-\d\d-\d\d\.hxb$/]]) {
    const t = tools({canceled: false, filePath: 'C:/x/a'});
    await choose(t, kind, null);
    assert.match(t.log[0][2].defaultPath, name);
  }
  const t = tools(picked('x'));
  assert.deepEqual((await choose(t, 'extractBackup', null)).paths, ['x', 'x']);
  assert.deepEqual(t.log[1][2].properties, ['openDirectory']);
});

test('cancelled or unknown gives nothing', async () => {
  assert.equal(await choose(tools({canceled: true, filePaths: []}), 'nam', null), null);
  assert.equal(await choose(tools(picked('a')), 'other', null), null);
});
