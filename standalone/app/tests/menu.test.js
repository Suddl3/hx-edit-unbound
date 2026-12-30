'use strict';
// The menu bar, its keys and our own small windows, in the real window with the made-up host (stub/host.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {ALL_TEXT, MAC, MAIN, shown} = require('./here.js');

const APP = path.join(__dirname, '..');
let app, folder, workbench, sheet, log = '';

const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 20));
  }
};
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const actions = (...names) => sent().filter(line => line.type === 'action' && names.includes(line.name)).map(line => ({name: line.name, value: line.value}));
const choose = id => app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).click(), id);
const enabled = id => app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).enabled, id);
const asked = what => actions('places').map(a => a.value).filter(v => v.what === what);
const visible = () => sheet.evaluate(() => !document.getElementById('form').hidden || !document.getElementById('question').hidden);
// What was sent of these names since `run` began, once something asked after it has arrived.
let marks = 0;
async function during(names, run) {
  const before = actions(...names).length;
  await run();
  const mark = {dsp: 9, id: 'mark' + marks++};
  await workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'select', value: mark}));
  await until('the mark', () => actions('select').some(a => a.value.id === mark.id));
  return actions(...names).slice(before);
}

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-menu-'));
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_HOST;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  app.process().stderr.on('data', data => { log += data; });
  const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
  workbench = await at('workbench.html');
  sheet = await at('sheet.html');
  await workbench.locator('#board .tile[data-id]').first().waitFor();
  await until('shown', () => workbench.evaluate(() => visible === true));
});
test.after(async () => {
  if (app) await app.close();
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('the menu bar is there and covers nothing of the page', async () => {
  const sizes = () => app.evaluate(({BaseWindow}) => {
    const w = BaseWindow.getAllWindows()[0];
    return {bar: w.isMenuBarVisible(), content: w.getContentBounds().height, views: w.contentView.children.slice(0, 2).map(v => v.getBounds().height)};
  });
  const fits = async () => { const now = await sizes(); return now.bar && now.views.every(height => height === now.content) && now; };
  // (the bar takes its height a moment after it is put there: wait until the size rests)
  const rested = async () => { const one = await fits(); await new Promise(done => setTimeout(done, 250)); const two = await fits(); return one && two && one.content === two.content && two; };
  const before = await until('the page fits', rested);
  await app.evaluate(({BaseWindow}) => { const w = BaseWindow.getAllWindows()[0], b = w.getBounds(); w.setBounds({...b, height: b.height + 60}); });
  await until('and after a change of size', async () => { const now = await rested(); return now && now.content > before.content && now; });
});

test('each key sends its one request', async () => {
  const names = ['edit', 'save', 'snapshot', 'remove', 'undo', 'redo'];
  for (const [key, wanted] of [[MAIN + '+c', {name: 'edit', value: {what: 'copy'}}], [MAIN + '+x', {name: 'edit', value: {what: 'cut'}}],
                               [MAIN + '+v', {name: 'edit', value: {what: 'paste'}}], [MAIN + '+Shift+C', {name: 'edit', value: {what: 'copySnapshot'}}],
                               [MAIN + '+Shift+V', {name: 'edit', value: {what: 'pasteSnapshot'}}], [MAIN + '+2', {name: 'snapshot', value: 1}],
                               [MAIN + '+1', {name: 'snapshot', value: 0}], [MAIN + '+s', {name: 'save', value: null}]])
    assert.deepEqual(await during(names, () => workbench.keyboard.press(key)), [wanted], key);
  assert.deepEqual(await during(names, () => workbench.keyboard.press(MAIN + '+8')), [], 'no snapshot 8 in this preset');
});

const shortcut = {importSetlist: 'Ctrl+Alt+I', exportSetlist: 'Ctrl+Alt+E', importBundle: 'Ctrl+Shift+I', renameSnapshot: 'Ctrl+Shift+R'};
const dialogs = () => app.evaluate(({app: main}) => {
  main.opened = [];
  const dialog = kind => async (_, options) => { main.opened.push(kind + ' ' + options.title); return {canceled: true, filePaths: []}; };
  main.dialogs = {showOpenDialog: dialog('open'), showSaveDialog: dialog('save')};
});
const opened = () => app.evaluate(({app: main}) => main.opened);

test('setlists, a bundle and the snapshot name have HX Edit\u2019s keys', async () => {
  for (const [id, key] of Object.entries(shortcut)) assert.equal(await app.evaluate(({app: main}, i) => main.menu.getMenuItemById(i).accelerator, id), shown(key));
  await dialogs();
  for (const [key, title] of [[MAIN + '+Alt+i', /^open .*setlist/i], [MAIN + '+Alt+e', /^save .*setlist/i], [MAIN + '+Shift+I', /^open .*bundle/i]]) {
    const before = (await opened()).length;
    await workbench.keyboard.press(key);
    assert.match(await until(key, async () => (await opened())[before]), title);
  }
  await workbench.keyboard.press(MAIN + '+Shift+R');
  await workbench.locator('#snaps input').waitFor();
  await workbench.keyboard.press('Escape');
});

// Each key as the page hears it: [type, code, key, more]. The keys of AltGr are a made Ctrl and the right Alt. On a Mac Command is what Ctrl is.
const press = (page, keys, on = null) => page.evaluate(([list, selector]) => {
  const at = selector ? document.querySelector(selector) : document.body;
  if (selector) at.focus();
  for (const [type, code, key, more] of list) at.dispatchEvent(new KeyboardEvent(type, {code, key, bubbles: true, cancelable: true, composed: true, ...more}));
}, [keys, on]);
const both = {[MAC ? 'metaKey' : 'ctrlKey']: true, altKey: true}, graph = {modifierAltGraph: true};
const ctrl = MAC ? ['keydown', 'MetaLeft', 'Meta', {metaKey: true}] : ['keydown', 'ControlLeft', 'Control', {ctrlKey: true}], ups = [['keyup', 'AltLeft', 'Alt', {}], ['keyup', 'AltRight', 'AltGraph', {}], ['keyup', 'ControlLeft', 'Control', {}]];
const left = ['keydown', 'AltLeft', 'Alt', both], right = ['keydown', 'AltRight', 'AltGraph', graph];

const count = async keys => { const before = (await opened()).length; await press(workbench, [...keys, ...ups]); await new Promise(done => setTimeout(done, 120)); return (await opened()).length - before; };
if (MAC) test('Command with either Option is a shortcut, also where Option writes a sign; Ctrl or Option alone is none', async () => {
  await dialogs();
  assert.equal(await count([ctrl, left, ['keydown', 'KeyE', 'e', both]]), 1, 'the left Option');
  assert.equal(await count([ctrl, right, ['keydown', 'KeyE', 'Dead', both]]), 1, 'the right one, and the accent it writes');
  assert.equal(await count([left, ['keydown', 'KeyE', 'Dead', {altKey: true}]]), 0, 'Option alone');
  assert.equal(await count([left, ['keydown', 'KeyE', 'e', {ctrlKey: true, altKey: true}]]), 0, 'with Ctrl');
  assert.equal(await count([ctrl, left, ['keydown', 'KeyC', 'c', both]]), 0, 'a key without Option in the menu');
  assert.equal(await count([ctrl, left, ['keydown', 'KeyE', 'E', {...both, shiftKey: true}]]), 0, 'Shift too');
});
else test('Ctrl+Alt is the left Alt with Ctrl: what AltGr writes is no shortcut', async () => {
  await dialogs();
  assert.equal(await count([ctrl, right, ['keydown', 'KeyE', '\u20ac', graph]]), 0, 'a sign of AltGr');
  assert.equal(await count([ctrl, right, ['keydown', 'KeyE', 'e', both]]), 0, 'the right Alt');
  assert.equal(await count([['keydown', 'KeyE', 'e', both]]), 0, 'no left Alt seen');
  assert.equal(await count([['keydown', 'AltLeft', 'Alt', {altKey: true}], ['keydown', 'KeyE', 'e', {altKey: true}]]), 0, 'Alt alone');
  assert.equal(await count([ctrl, left, ['keydown', 'KeyC', 'c', both]]), 0, 'a key without Alt in the menu');
  assert.equal(await count([ctrl, left, ['keydown', 'KeyE', 'E', {...both, shiftKey: true}]]), 0, 'Shift too');
  assert.equal(await count([ctrl, left, ['keydown', 'KeyE', 'e', both]]), 1, 'Ctrl and the left Alt');
  // (a keyboard with signs on AltGr, as the British one, gives them for Ctrl+Alt too, without saying Ctrl and Alt)
  assert.equal(await count([ctrl, left, ['keydown', 'KeyE', '\u00e9', graph]]), 1, 'the same on a British keyboard');
  assert.equal(await count([['keydown', 'KeyE', 'e', both]]), 0, 'let go');
  await press(workbench, [ctrl, left]);
  await workbench.evaluate(() => window.dispatchEvent(new Event('blur')));
  assert.equal(await count([['keydown', 'KeyE', 'e', both]]), 0, 'another window had the keys');
});

test('no key acts while a name is typed, and the keys still edit the text', async () => {
  const names = ['edit', 'save', 'snapshot', 'remove', 'places', 'undo'];
  assert.deepEqual(await during(names, async () => {
    await workbench.keyboard.press(MAIN + '+r');                      // (the page's own name box)
    const box = workbench.locator('#presetButton input');
    await box.waitFor();
    for (const key of [MAIN + '+c', MAIN + '+Shift+C', MAIN + '+2', MAIN + '+Shift+S', MAIN + '+Shift+L', MAIN + '+s']) {
      await box.press('End');                                         // (nothing marked: the PC's clipboard stays as it is)
      await box.press(key);
    }
    await box.press(ALL_TEXT);
    await box.press('Delete');
    assert.equal(await box.inputValue(), '');
    await dialogs();
    await press(workbench, [ctrl, left, ['keydown', 'KeyE', 'e', both], ...ups], '#presetButton input');
    assert.deepEqual(await opened(), []);
    await box.press('Escape');
  }), []);
  assert.equal(await visible(), false);
});

test('no key acts behind a question of the page', async () => {
  assert.deepEqual(await during(['edit'], async () => {
    await workbench.evaluate(() => { const box = document.createElement('div'); box.className = 'modal'; box.id = 'made'; document.body.append(box); });
    await workbench.keyboard.press(MAIN + '+v');
    await workbench.evaluate(() => document.getElementById('made').remove());
  }), []);
});

test('the menu does the same as the keys', async () => {
  const names = ['edit', 'save', 'snapshot', 'remove', 'exit'];
  await workbench.locator('#board .tile[data-id=block2]').click();
  await until('a block', () => enabled('cut'));
  for (const [id, wanted] of [['copy', {name: 'edit', value: {what: 'copy'}}], ['pasteBefore', {name: 'edit', value: {what: 'pasteBefore'}}],
                              ['pasteAfter', {name: 'edit', value: {what: 'pasteAfter'}}], ['clearAll', {name: 'edit', value: {what: 'clearAll'}}],
                              ['clearAssignments', {name: 'edit', value: {what: 'clearAssignments'}}],
                              ['snapshot1', {name: 'snapshot', value: 1}]])
    assert.deepEqual(await during(names, () => choose(id)), [wanted], id);
  // (these are pressed as keys for the page, which asks)
  let before = actions('save').length;
  await choose('save');
  await until('save', () => actions('save').length === before + 1);
  before = actions('remove').length;
  await choose('clear');
  await until('remove', () => actions('remove').length === before + 1);
  assert.deepEqual(actions('remove').at(-1).value, {dsp: 0, id: 'block2'});
  await choose('rename');
  await workbench.locator('#presetButton input').waitFor();
  await workbench.keyboard.press('Escape');
});

test('Set User Default and Restore Factory Default ask for the selected block', async () => {
  await workbench.locator('#board .tile[data-id=block2]').click();
  for (const id of ['userDefault', 'factoryDefault']) {
    await until('a block', () => enabled(id));
    assert.deepEqual(await during([id], () => choose(id)), [{name: id, value: {dsp: 0, id: 'block2'}}]);
  }
});

test('Reset Block Values, in the menu and at the block, asks for that block', async () => {
  const wanted = [{name: 'resetBlock', value: {dsp: 0, id: 'block2'}}];
  await workbench.locator('#board .tile[data-id=block2]').click();
  await until('a block', () => enabled('resetBlock'));
  assert.deepEqual(await during(['resetBlock'], () => choose('resetBlock')), wanted);
  const button = workbench.locator('button[aria-label="Reset block values"]:visible');
  assert.equal(await button.count(), 1);
  assert.match(await button.getAttribute('title'), /Undo/);
  assert.deepEqual(await during(['resetBlock'], () => button.click()), wanted);
  // (and in the layout with the lists beside the chain)
  const layOut = async layout => app.evaluate(({webContents}, text) => webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).send('page', text),
                                              JSON.stringify({type: 'options', options: {...await workbench.evaluate(() => options), layout}}));
  await layOut('classicplus');
  await until('the layout', () => workbench.locator('.app.lay-classicplus').count());
  await until('one there', async () => await button.count() === 1);
  assert.deepEqual(await during(['resetBlock'], () => button.click()), wanted);
  await layOut('workbench');
  await until('the layout before', async () => !await workbench.locator('.app.lay-classicplus').count());
  // HX Edit Unbound's host says nothing of it: no button
  await workbench.evaluate(() => { const {canReset, ...theirs} = state; state = theirs; shownPanel = ''; drawPanel(); });
  assert.equal(await button.count(), 0);
  await workbench.evaluate(() => { state = {...state, canReset: true}; shownPanel = ''; drawPanel(); });
  assert.equal(await button.count(), 1);
});

test('no page can ask what only the window may', async () => {
  assert.deepEqual(await during(['edit', 'places', 'chosen'], () => workbench.evaluate(() => {
    for (const [name, value] of [['places', {what: 'go', ticket: 'made-up'}], ['edit', {what: 'clearAll'}]]) window.chrome.webview.postMessage(JSON.stringify({name, value}));
  })), []);
});

test('Save As asks the host, shows its question, and writes only after its own button', async () => {
  await workbench.keyboard.press(MAIN + '+Shift+S');
  await until('open', visible);
  await until('the names', async () => (await sheet.locator('#place option').first().innerText()).includes('First Light'));
  assert.equal(await sheet.locator('#name').inputValue(), 'First Light');
  assert.equal(await sheet.locator('#place option').nth(124).innerText(), '124 New Preset');
  // (behind it the menu does nothing)
  assert.deepEqual(await during(['edit'], () => choose('paste')), []);
  await sheet.locator('#place').selectOption('5');
  await sheet.locator('#name').fill('refused');
  await sheet.locator('#name').press('Enter');
  await until('the reason', async () => await sheet.locator('#note').innerText() === 'Not this name.');
  await sheet.locator('#name').fill('Mine');
  await sheet.locator('#next').click();
  await until('the question', async () => await sheet.locator('#asked').innerText() === 'Really saveAs?');
  assert.deepEqual(asked('saveAs').at(-1), {what: 'saveAs', setlist: 0, number: 5, name: 'Mine', seen: {setlist: 0, number: 0}});
  assert.deepEqual(await sheet.locator('#lines li').allInnerTexts(), ['One line', 'Another']);
  await sheet.keyboard.press('Enter');                                // (on Cancel)
  await until('back', async () => !(await sheet.locator('#form').isHidden()));
  assert.equal(asked('go').length, 0);
  await sheet.locator('#next').click();
  await sheet.locator('#yes').click();
  await until('closed', async () => !(await visible()));
  assert.deepEqual(asked('go'), [{what: 'go', ticket: 'made-up'}]);
});

test('Save As offers the place loaded now, each time it opens, and the name that was typed', async () => {
  const offers = async () => {
    await workbench.keyboard.press(MAIN + '+Shift+S');
    await until('the names', async () => (await sheet.locator('#place option').first().innerText()).includes('First Light'));
    const found = [await sheet.locator('#place').inputValue(), await sheet.locator('#name').inputValue()];
    await sheet.locator('#place').selectOption('9');                     // (chosen, and the window closed: not kept)
    await sheet.keyboard.press('Escape');
    await until('closed', async () => !await visible());
    return found;
  };
  const say = (name, value) => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
  const on = number => until('it is loaded', () => workbench.evaluate(n => state.preset.number === n, number));
  assert.deepEqual(await offers(), ['0', 'First Light']);
  await say('preset', 7);
  await on(7);
  assert.equal((await offers())[0], '7');
  await say('preset', 0);
  await on(0);
  await say('presetName', {what: 'preset', setlist: 0, number: 0, name: 'Typed'});
  await until('the name', () => workbench.evaluate(() => state.pendingName === 'Typed'));
  assert.deepEqual(await offers(), ['0', 'Typed']);
  await say('preset', 0);
  await until('no name', () => workbench.evaluate(() => state.pendingName === null));
  assert.deepEqual(await offers(), ['0', 'First Light']);
});

test('Save As and the preset list number the presets as the pages do', async () => {
  const by = async how => {
    await workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'numberBy', value: how}));
    await until('the numbers', () => workbench.evaluate(how => state.numbering === how, how));
  };
  await by('bank');
  await workbench.keyboard.press(MAIN + '+Shift+S');
  await until('the names', async () => (await sheet.locator('#place option').first().innerText()) === '01A First Light');
  assert.equal(await sheet.locator('#place option').nth(127).innerText(), '32D New Preset');
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !await visible());
  await by('number');
  await workbench.keyboard.press(MAIN + '+Shift+L');
  await until('the list', async () => (await sheet.locator('#grid div[data-place="5"] span').first().innerText()) === '005');
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !await visible());
});

test('a paste pressed while the copy is read is made when it is there, unless something else is chosen', async () => {
  const hold = on => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'holdCopies', value: on}));
  const row = n => sheet.locator(`#grid div[data-place="${n}"]`), at = number => ({setlist: 0, number});
  const reading = async n => {
    await row(n).click();
    const before = asked('copy').length;
    await hold(true);
    await sheet.keyboard.press(MAIN + '+c');
    await until('the copy', () => asked('copy').length > before);
  };
  const copied = async () => { await hold(false); await until('copied', async () => /^1 preset copied/.test(await sheet.locator('#note').innerText())); };
  const back = async () => { await sheet.locator('#no').click(); await until('back', async () => !(await sheet.locator('#form').isHidden())); };
  await workbench.keyboard.press(MAIN + '+Shift+L');
  await until('the list', async () => await sheet.locator('#grid div').count() === 128);
  await reading(4);
  await row(20).click();                                              // (the place where it goes can be picked meanwhile)
  await sheet.keyboard.press(MAIN + '+v');
  await sheet.keyboard.press(MAIN + '+v');
  assert.equal(asked('paste').length, 0);
  await hold(false);
  await until('the question', async () => await sheet.locator('#asked').innerText() === 'Really paste?');
  assert.deepEqual(asked('paste'), [{what: 'paste', from: [at(4)], to: at(20)}]);
  await back();
  for (const other of [() => row(22).click(), () => sheet.keyboard.press('ArrowDown'), () => sheet.keyboard.press(MAIN + '+a')]) {
    await reading(5);
    await sheet.keyboard.press(MAIN + '+v');
    await other();
    await copied();
  }
  // Escape ends the copy too, and its answer is not taken for the next one's
  await reading(6);
  await sheet.keyboard.press(MAIN + '+v');
  await sheet.keyboard.press('Escape');
  await sheet.locator('#form').waitFor();
  await row(7).click();
  await sheet.keyboard.press(MAIN + '+c');
  await sheet.keyboard.press(MAIN + '+v');
  await until('both asked', () => asked('copy').at(-1).from[0].number === 7);
  await hold(false);
  await until('the question', async () => asked('paste').length > 1 && !(await sheet.locator('#question').isHidden()));
  assert.deepEqual(asked('paste').slice(1), [{what: 'paste', from: [at(7)], to: at(7)}]);
  await back();
  // a second copy takes the place of the first, with the paste asked for that; the same one again is not read anew
  await reading(8);
  await sheet.keyboard.press(MAIN + '+v');
  await row(9).click();
  await sheet.keyboard.press(MAIN + '+c');
  await until('the second copy', () => asked('copy').at(-1).from[0].number === 9);
  const copies = asked('copy').length;
  await sheet.keyboard.press(MAIN + '+c');
  await row(21).click();
  await sheet.keyboard.press(MAIN + '+v');
  await hold(false);
  await until('the question', async () => asked('paste').length > 2 && !(await sheet.locator('#question').isHidden()));
  assert.deepEqual(asked('paste').slice(2), [{what: 'paste', from: [at(9)], to: at(21)}]);
  assert.equal(asked('copy').length, copies);
  await back();
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !(await visible()));
  fs.writeFileSync(path.join(folder, 'sent.jsonl'), '');              // (the next test counts from here)
});

test('the preset list picks several, copies, pastes and renames', async () => {
  await workbench.keyboard.press(MAIN + '+Shift+L');
  await until('the list', async () => await sheet.locator('#grid div').count() === 128);
  const row = n => sheet.locator(`#grid div[data-place="${n}"]`), picked = () => sheet.locator('#grid div[aria-selected=true]').evaluateAll(all => all.map(d => Number(d.dataset.place)));
  assert.ok(await row(4).evaluate(d => d.scrollHeight <= d.clientHeight && d.clientHeight > 20), 'a name can be read');
  await row(4).click();
  await row(6).click({modifiers: ['Shift']});
  await row(9).click({modifiers: [MAIN]});
  await row(5).click({modifiers: [MAIN]});
  assert.deepEqual(await picked(), [4, 6, 9]);
  await sheet.keyboard.press(MAIN + '+c');
  await until('copied', async () => /^3 presets copied/.test(await sheet.locator('#note').innerText()));
  assert.deepEqual(asked('copy'), [{what: 'copy', from: [4, 6, 9].map(number => ({setlist: 0, number}))}]);
  await row(20).click();
  await sheet.keyboard.press('ArrowDown');
  await sheet.keyboard.press(MAIN + '+v');
  await until('the question', async () => await sheet.locator('#asked').innerText() === 'Really paste?');
  assert.deepEqual(asked('paste').at(-1), {what: 'paste', from: [4, 6, 9].map(number => ({setlist: 0, number})), to: {setlist: 0, number: 24}});
  await sheet.locator('#yes').click();
  await until('done', async () => await sheet.locator('#note').innerText() === 'Done.');
  // a right-click picks the place, unless it is one of those picked, and offers the same
  await row(40).click({button: 'right'});
  assert.deepEqual(await picked(), [40]);
  await sheet.keyboard.press('Escape');
  assert.deepEqual([await sheet.locator('#contextMenu').count(), await visible()], [0, true], 'only the menu closed');
  await row(40).click({button: 'right'});
  await sheet.locator('#contextMenu button', {hasText: 'Select All'}).click();
  assert.equal((await picked()).length, 128);
  // Paste Before goes before the first place picked, Paste After behind the last
  await row(30).click();
  await row(32).click({modifiers: ['Shift']});
  for (const [button, place, after] of [['#pasteBefore', 30, false], ['#pasteAfter', 32, true]]) {
    const before = asked('insert').length;
    await sheet.locator(button).click();
    await until('its question', async () => asked('insert').length > before && await sheet.locator('#asked').innerText() === 'Really insert?');
    assert.deepEqual(asked('insert').at(-1), {what: 'insert', from: [4, 6, 9].map(number => ({setlist: 0, number})), at: {setlist: 0, number: place}, after});
    await sheet.locator('#no').click();
    await until('back', async () => !(await sheet.locator('#form').isHidden()));
  }
  // dragged: the ones picked go together, one that is not picked goes alone; Escape and a drop outside ask nothing
  const drag = async (from, to, side, end = () => sheet.mouse.up()) => {
    const a = await row(from).boundingBox(), b = await row(to).boundingBox();
    await sheet.mouse.move(a.x + 20, a.y + 10);
    await sheet.mouse.down();
    await sheet.mouse.move(b.x + 40, b.y + 10, {steps: 4});
    await sheet.mouse.move(b.x + (side === 'after' ? b.width - 5 : 5), b.y + 10);
    await end();
  };
  await row(4).click();
  await row(6).click({modifiers: [MAIN]});
  for (const [from, to, side, numbers] of [[6, 9, 'after', [4, 6]], [12, 1, 'before', [12]]]) {
    await drag(from, to, side);
    await until('its question', async () => await sheet.locator('#asked').innerText() === 'Really move?');
    assert.deepEqual(asked('move').at(-1), {what: 'move', from: numbers.map(number => ({setlist: 0, number})), at: {setlist: 0, number: to}, after: side === 'after'});
    await sheet.locator('#no').click();
    await until('back', async () => !(await sheet.locator('#form').isHidden()));
    assert.deepEqual(await picked(), numbers);
  }
  await drag(12, 20, 'before', async () => {
    assert.ok(await row(20).evaluate(d => d.classList.contains('before')), 'the mark');
    await sheet.keyboard.press('Escape');
    await sheet.mouse.up();
  });
  await drag(12, 20, 'before', async () => { await sheet.mouse.move(5, 5); await sheet.mouse.up(); });
  assert.equal(asked('move').length, 2);
  assert.equal(await sheet.locator('.before, .after, .dragging').count(), 0);
  await row(3).click();
  await sheet.keyboard.press('F2');
  await sheet.locator('#name').fill('Better');
  await sheet.keyboard.press('Enter');
  await until('asked', () => asked('rename').length === 1);
  assert.deepEqual(asked('rename')[0], {what: 'rename', setlist: 0, number: 3, name: 'Better'});
  await sheet.keyboard.press('Escape');
  await sheet.keyboard.press('Escape');
  await sheet.keyboard.press(MAIN + '+a');
  assert.equal((await picked()).length, 128);
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !(await visible()));
});

test('the preset list exports the ones picked and imports to the place picked, by dialog and by a drop', async () => {
  const dialogs = answers => app.evaluate(({app: main}, given) => {
    main.seen = [];
    for (const [name, found] of Object.entries(given)) main.dialogs[name] = async (_window, options) => { main.seen.push(options); return found; };
  }, answers);
  const chosen = () => actions('chosen').map(a => a.value), row = n => sheet.locator(`#grid div[data-place="${n}"]`);
  await workbench.keyboard.press(MAIN + '+Shift+L');
  await until('the list', async () => await sheet.locator('#grid div').count() === 128);
  await dialogs({showSaveDialog: {canceled: false, filePath: 'C:\\x\\p.hlx'}, showOpenDialog: {canceled: false, filePaths: ['C:\\x']}});
  const before = chosen().length, name = await row(5).locator('b').innerText();
  await row(5).click();
  await sheet.locator('#export').click();
  await until('one', () => chosen().length === before + 1);
  assert.deepEqual(chosen().at(-1), {kind: 'exportStored', id: null, paths: ['C:\\x\\p.hlx'], places: [{setlist: 0, number: 5}]});
  assert.equal(await app.evaluate(({app: main}) => main.seen[0].defaultPath), name + '.hlx');
  await until('what the page is told, over it too', async () => await sheet.locator('#note').innerText() === 'Exported.');
  await row(7).click({modifiers: [MAIN]});
  await sheet.keyboard.press(MAIN + '+e');
  await until('several', () => chosen().length === before + 2);
  assert.deepEqual(chosen().at(-1), {kind: 'exportSeveral', id: null, paths: ['C:\\x'], places: [5, 7].map(number => ({setlist: 0, number}))});
  await row(7).click({button: 'right'});              // (among those picked: they stay picked)
  await sheet.locator('#contextMenu button', {hasText: 'Import...'}).click();
  await until('in', () => chosen().length === before + 3);
  assert.deepEqual(chosen().at(-1), {kind: 'importPresets', id: null, paths: ['C:\\x'], to: {setlist: 0, number: 5}});
  // dropped on a place
  const file = path.join(folder, 'Drop.hlx'), at = await row(9).boundingBox(), page = await sheet.context().newCDPSession(sheet);
  fs.writeFileSync(file, 'x');
  for (const type of ['dragEnter', 'dragOver', 'drop'])
    await page.send('Input.dispatchDragEvent', {type, x: at.x + 20, y: at.y + 10, data: {items: [], files: [file], dragOperationsMask: 1}});
  await until('dropped', () => chosen().length === before + 4);
  assert.deepEqual(chosen().at(-1), {kind: 'importPresets', id: null, paths: [file], to: {setlist: 0, number: 9}});
  assert.equal(await sheet.locator('.into').count(), 0);
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !(await visible()));
});

test('File stops the job that runs, over the preset list too, and continues a restore', async () => {
  const tell = value => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name: 'files', value}));
  assert.deepEqual([await enabled('filesStop'), await enabled('restoreContinue')], [false, false]);
  await tell({running: true, stopped: false});
  await until('a job', () => enabled('filesStop'));
  assert.equal(await enabled('restoreContinue'), false);
  await choose('presets');
  await until('the list', visible);
  await choose('filesStop');
  await until('the stop', () => actions('filesStop').length === 1);
  await sheet.keyboard.press('Escape');
  await until('closed', async () => !(await visible()));
  await tell({running: false, stopped: true});
  await until('a stopped restore', () => enabled('restoreContinue'));
  assert.equal(await enabled('filesStop'), false);
  await choose('restoreContinue');
  await until('it goes on', () => actions('restoreContinue').length === 1);
  assert.deepEqual(await during(['filesStop', 'restoreContinue'], () => workbench.evaluate(() => {
    for (const name of ['filesStop', 'restoreContinue']) window.chrome.webview.postMessage(JSON.stringify({name, value: null}));
  })), [], 'no page asks for it');
  await tell({running: false, stopped: false});
  await until('neither', async () => !(await enabled('restoreContinue')));
});

test('Focus Mode has the same keys', async () => {
  await choose('focus');
  const focus = await until('Focus Mode', () => app.windows().find(page => page.url().endsWith('/focus_view.html')));
  await until('shown', () => focus.evaluate(() => typeof visible !== 'undefined' && visible === true));
  const before = actions('save', 'edit').length;
  await focus.keyboard.press(MAIN + '+s');
  await focus.keyboard.press(MAIN + '+c');
  await until('both', () => actions('save', 'edit').length === before + 2);
  assert.deepEqual(actions('save', 'edit').slice(before), [{name: 'save', value: null}, {name: 'edit', value: {what: 'copy'}}]);
  assert.equal(await enabled('rename'), false);
  // (the snapshot's name box is the Workbench's)
  await focus.keyboard.press(MAIN + '+Shift+R');
  await new Promise(done => setTimeout(done, 200));
  assert.equal(await workbench.evaluate(() => document.activeElement.tagName), 'BODY');
  await choose('workbench');
  await until('the Workbench back', () => workbench.evaluate(() => visible === true));
});

test('nothing went wrong in the pages', async () => {
  assert.deepEqual(await app.evaluate(({app: main}) => main.problems), []);
});
