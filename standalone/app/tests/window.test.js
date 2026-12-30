'use strict';
// The pages in Electron, driven by the made-up host (stub/host.js). One window for all tests, off the screen and never active.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {_electron} = require('playwright');
const {MAIN} = require('./here.js');

const APP = path.join(__dirname, '..');
const WIDTH = Math.min(1240, parseInt(process.env.HXU_SCREEN || '1920', 10));     // (what is kept, or the made-up screen: main.js)
let app, folder, workbench, log = '';

const until = async (what, check, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 25));
  }
};
// What the host was sent, line by line
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const actions = name => sent().filter(line => line.type === 'action' && line.name === name);
const pageAt = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
// What went wrong in the pages and the host since the start (main.js)
const errors = () => app.evaluate(({app: main}) => main.problems);
const text = (page, selector) => page.locator(selector).innerText();

async function drag(page, dial, up) {
  const box = await dial.boundingBox(), x = box.x + box.width / 2, y = box.y + box.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  for (let step = 1; step <= 6; step++) {
    await page.mouse.move(x, y - up * step / 6);
    await page.evaluate(() => new Promise(requestAnimationFrame));
  }
  await page.mouse.up();
}

function clean() {
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_STUB_LOG: path.join(folder, 'sent.jsonl')};
  delete env.HXU_HOST; delete env.ELECTRON_RUN_AS_NODE;
  return env;
}
test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-app-'));
  fs.mkdirSync(path.join(folder, 'profile'));
  fs.writeFileSync(path.join(folder, 'profile', 'window.json'), JSON.stringify({x: 20, y: 20, width: 1240, height: 710}));
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env: clean()});
  app.process().stderr.on('data', data => { log += data; });
  workbench = await pageAt('workbench.html');
  await workbench.locator('#board .tile[data-id]').first().waitFor();
});
test.after(async () => {
  if (app) await app.close();
  // (its place was kept as it closed)
  if (app) assert.equal(JSON.parse(fs.readFileSync(path.join(folder, 'profile', 'window.json'), 'utf8')).width, WIDTH);
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('the window is not active and not on the screen', async () => {
  const seen = await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().map(w => ({focused: w.isFocused(), x: w.getBounds().x, w: w.getBounds().width})));
  assert.equal(seen.length, 1);
  assert.equal(seen[0].focused, false);
  assert.equal(seen[0].w, WIDTH, 'the size it had');
  if (process.platform !== 'darwin') assert.ok(seen[0].x + seen[0].w < 0, JSON.stringify(seen));       // (a Mac keeps every window on its screen)
});

test('the layout menu offers only layouts there are here; HX Edit Unbound, whose host says nothing of it, keeps its own', async () => {
  const cards = () => workbench.locator('#menu .lay b').allInnerTexts();
  await workbench.locator('#menuButton').click();
  await until('the menu', async () => (await cards()).length > 0);
  assert.equal((await cards()).map(name => name.split('\n')[0].trim()).join(), ['Workbench', 'Classic+', 'Rig on stage'].join());
  await workbench.evaluate(() => { closeMenu(); const {classic, ...theirs} = options; options = theirs; openMenu(); options = {...theirs, classic}; });
  assert.equal((await cards()).length, 4);
  await workbench.evaluate(() => closeMenu());
});

test('the line that the Floor did not say its firmware stands until its OK', async () => {
  const give = firmwareNotice => app.evaluate(({webContents}, text) => {
    webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).send('page', text);
  }, JSON.stringify({type: 'options', options: {layout: 'workbench', classic: false, firmwareNotice, floorSettings: null, drawerWidth: 328, scenePin: false}}));
  const note = workbench.locator('#fwnote');
  await give('The Floor did not say which firmware it runs.');
  await note.waitFor();
  assert.match(await note.innerText(), /did not say which firmware/);
  await workbench.locator('#fwnoteOk').click();
  await note.waitFor({state: 'hidden'});
  await give('Another line.');
  await note.waitFor();
  await give(null);
  await note.waitFor({state: 'hidden'});
});

test('a second start brings the first forward and ends, with no host of its own', async () => {
  const before = sent().length;
  const second = spawn(require('electron'), [...(process.platform === 'linux' ? ['--no-sandbox'] : []), APP, '--user-data-dir=' + path.join(folder, 'profile')], {cwd: APP, env: clean(), stdio: 'ignore'});
  const code = await new Promise(done => second.on('exit', done));
  assert.equal(code, 0);
  await until('told', () => app.evaluate(({app: main}) => main.raised === 1));
  assert.equal(sent().length, before);
  assert.equal(await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().length), 1);
});

test('the page has the bridge, and nothing of Node', async () => {
  const seen = await workbench.evaluate(() => ({post: typeof window.chrome.webview.postMessage, listen: typeof window.chrome.webview.addEventListener,
                                                node: typeof require + typeof process + typeof module}));
  assert.deepEqual(seen, {post: 'function', listen: 'function', node: 'undefinedundefinedundefined'});
});

test('the Workbench shows the chain, the preset and the selected block', async () => {
  const names = await workbench.locator('#board .tile[data-id] .strip').allInnerTexts();
  for (const name of ['Paper Drive', 'Tin Amp', 'Long Hall', 'Slow Tape']) assert.ok(names.some(n => n.includes(name)), name + ' in ' + names);
  assert.match(await text(workbench, '#presetButton'), /First Light/);
  assert.equal(await text(workbench, '#tempoValue'), '96.0');
  assert.equal(await workbench.locator('.knob[data-id=Gain] .val').innerText(), '4.0');
  // (it was told that it is shown: a key only works then)
  await until('shown', () => workbench.evaluate(() => visible === true));
  // (a picture of the repo came through the picture names)
  await until('a picture', () => workbench.evaluate(() => [...document.images].some(i => i.src.startsWith('https://captures.focus.example/') && i.naturalWidth > 0)));
});

test('a knob drag is one begin, its moves and one end, for that block and control', async () => {
  await drag(workbench, workbench.locator('.knob[data-id=Gain] .dial'), 60);
  await until('the end', () => actions('set').some(a => a.value.phase === 'end'));
  const sets = actions('set');
  assert.ok(sets.every(a => a.page === 'workbench' && a.value.dsp === 0 && a.value.id === 'block1' && a.value.key === 'Gain'), JSON.stringify(sets));
  const phases = sets.map(a => a.value.phase);
  assert.equal(phases[0], 'begin');
  assert.equal(phases.at(-1), 'end');
  assert.ok(phases.length > 2 && phases.slice(1, -1).every(p => p === 'move'), phases.join());
  assert.equal(sets[0].value.value, .4);
  assert.ok(sets.at(-1).value.value > .6 && sets.at(-1).value.value <= 1);
  // (and Undo, offered now, brings the value back)
  await until('undo offered', () => workbench.locator('#undo').isEnabled());
  await workbench.locator('#undo').click();
  await until('the old value', async () => await workbench.locator('.knob[data-id=Gain] .val').innerText() === '4.0');
});

test('a new state redraws: another block picked, another preset loaded', async () => {
  await workbench.locator('#board .tile[data-id=block2]').click();
  await workbench.locator('.knob[data-id=Decay]').waitFor();
  assert.deepEqual(actions('select').at(-1).value, {dsp: 0, id: 'block2'});
  await workbench.locator('#presetNext').click();
  await until('the new name', async () => /Second Wind/.test(await text(workbench, '#presetButton')));
  await until('the new chain', async () => {
    const names = (await workbench.locator('#board .tile[data-id] .strip').allInnerTexts()).join();
    return names.includes('Glass Chorus') && !names.includes('Tin Amp');
  });
  await workbench.locator('#presetPrev').click();
  await until('the first again', async () => /First Light/.test(await text(workbench, '#presetButton')));
});

test('a "+" between two neighbouring blocks, by the mouse or the keyboard, asks for an insert', async () => {
  const plus = workbench.locator('#board .between');
  assert.equal(await plus.count(), 1, 'only the two that touch');
  const shown = () => plus.evaluate(e => getComputedStyle(e).opacity);
  assert.equal(await shown(), '0');
  await plus.hover();
  await until('shown on hover', async () => await shown() === '1');
  await workbench.mouse.move(0, 0);
  await plus.focus();
  await workbench.keyboard.press('ArrowRight');         // (away and back by the keyboard)
  await workbench.locator('#board .tile[data-id=block1]:focus').waitFor();
  await workbench.keyboard.press('ArrowLeft');
  await until('shown with the focus', async () => await shown() === '1');
  await workbench.keyboard.press('Enter');
  await workbench.locator('#insp .mc[data-choice^="m:"]:not(.full)').first().dblclick();
  const value = await until('the add', () => actions('add').at(-1)?.value);
  assert.deepEqual([value.dsp, value.lane, value.place, value.insert], [0, 0, 1, true]);
  await workbench.locator('#board .tile[data-id=block1]').click();
  // (the host's answers to all of this: a late one would undo the chain the next test makes)
  for (const n of [1, 0]) {
    await workbench.evaluate(index => ask('snapshot', index), n);
    await until('its last answer', () => workbench.evaluate(index => state.snapshot === index, n));
  }
});

test('lane B has its "+" too, between its own neighbours', async () => {
  await workbench.evaluate(() => { state.blocks.push({dsp: 0, id: 'block4', model: 'SYN_Tape', position: 5, path: 1, enabled: true}); drawChain(true); });
  const plus = workbench.locator('#board .between[data-lane="1"]');
  assert.equal(await plus.count(), 1);
  await plus.click();                                       // (not a full lane)
  await workbench.locator('#insp .mc[data-choice]').first().waitFor();
  assert.deepEqual(await workbench.evaluate(() => [picking.insert, picking.lane, picking.place]), [true, 1, 5]);
  await workbench.keyboard.press('Escape');
  await workbench.evaluate(() => { state.blocks.pop(); drawChain(true); });
});

test('a paste with an empty place picked goes to that place', async () => {
  const pastes = () => actions('edit').filter(line => line.value.what === 'paste');
  const slot = workbench.locator('#board .slot.spot').first();
  const at = await slot.evaluate(e => ({dsp: +e.dataset.dsp, lane: +e.dataset.lane, place: +e.dataset.place}));
  await slot.click();
  await workbench.keyboard.press(MAIN + '+v');
  assert.deepEqual((await until('the paste', () => pastes().at(-1))).value, {what: 'paste', at});
  await workbench.keyboard.press('Escape');
  await workbench.locator('#board .between').click();
  await workbench.keyboard.press(MAIN + '+v');
  await until('the second', () => pastes().length === 2);
  assert.deepEqual(pastes().at(-1).value.at, {dsp: 0, lane: 0, place: 1, insert: true});
  await until('the picker is closed', () => workbench.evaluate(() => !picking));
  await workbench.locator('#board .tile[data-id=block1]').click();
  await workbench.keyboard.press(MAIN + '+v');
  await until('the third', () => pastes().length === 3);
  assert.deepEqual(pastes().at(-1).value, {what: 'paste'});
});

test('Rename Snapshot of the menu opens the name box of the snapshot that is on', async () => {
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('renameSnapshot').click());
  const box = workbench.locator('#snaps input');
  await box.waitFor();
  assert.equal(await box.getAttribute('aria-label'), 'Snapshot 1 name');
  await box.fill('Quiet');
  await box.press('Enter');
  assert.deepEqual((await until('the rename', () => actions('rename').at(-1))).value, {what: 'snapshot', index: 0, name: 'Quiet'});
});

test('the bpm box is tapped, or the tempo typed, one request each', async () => {
  const box = workbench.locator('#tempo'), before = actions('tempo').length;
  for (let n = 0; n < 4; n++) { await box.click({position: {x: 8, y: 16}}); await workbench.waitForTimeout(400); }
  const tapped = await until('the tapped tempo', () => actions('tempo')[before]);
  assert.ok(tapped.value > 110 && tapped.value < 160, String(tapped.value));
  await workbench.waitForTimeout(900);
  assert.equal(actions('tempo').length, before + 1, 'one for the whole series');
  await box.hover();
  await box.locator('button').click();
  await box.locator('input').fill('88.5');
  await box.locator('input').press('Enter');
  assert.equal((await until('the typed tempo', () => actions('tempo')[before + 1])).value, 88.5);
  await box.locator('button').click();
  await box.locator('input').fill('999');
  await box.locator('input').press('Enter');
  await box.locator('input').waitFor({state: 'detached'});
  assert.equal(actions('tempo').length, before + 2, 'no tempo of the Floor: nothing asked');
});

test('where the tempo is kept is chosen at the bpm box, and one tempo for all is not set here', async () => {
  const pick = workbench.locator('#tempo .where select');
  assert.equal(await pick.inputValue(), '1');
  await pick.selectOption('2');
  await until('the request', () => actions('tempoSelect').length === 1);
  assert.equal(actions('tempoSelect')[0].value, 2);
  await until('Global', async () => await pick.inputValue() === '2');
  const before = actions('tempo').length;
  await workbench.locator('#tempo .pen').click({force: true});
  await workbench.locator('#tempoValue').click();
  assert.equal(await workbench.locator('#tempo input').count(), 0);
  await pick.selectOption('1');
  await until('Per Preset', async () => await pick.inputValue() === '1');
  assert.equal(actions('tempo').length, before);
});

for (const layout of ['workbench', 'classicplus']) test('an output has the tabs its host gives, their controls ask for that setting: ' + layout, async () => {
  await workbench.evaluate(name => receive({type: 'options', options: {...options, layout: name}}), layout);
  const was = await workbench.evaluate(() => state.selected);
  await workbench.evaluate(() => ask('select', {dsp: 0, id: 'outputA'}));
  const tabs = workbench.locator('#insp .tabs button'), tab = name => tabs.filter({hasText: new RegExp('^' + name + '$')});
  await tab('Cab').click();
  const way = workbench.locator('#insp [data-id="setting1"] select'), dial = workbench.locator('#insp [data-id="setting2"]').locator('.dial, .track');
  assert.deepEqual(await way.locator('option').allInnerTexts(), ['One', 'Two', 'Three']);
  assert.match(await text(workbench, '#insp [data-id="setting2"] .val'), /^[-+]?\d+\.\d dB$/);
  const asked = () => actions('endSetting').map(line => line.value), before = asked().length;
  await way.selectOption('2');
  await until('the list', () => asked().length === before + 1);
  assert.deepEqual(asked().at(-1), {dsp: 0, id: 'outputA', key: 'setting1', value: 2, phase: 'single'});
  await dial.press('ArrowUp');
  await until('the end', () => asked().at(-1).phase === 'end');
  assert.equal(asked().at(-1).key, 'setting2');
  await workbench.locator('#insp [data-id="setting3"] .lever').click();
  await until('the switch', () => asked().at(-1).key === 'setting3');
  await way.selectOption('1');
  await tab('Amp').click();
  assert.match(await text(workbench, '#insp'), /Not used now\./);
  assert.equal(await workbench.locator('#insp [data-id^="setting"]').count(), 0);
  await workbench.evaluate(() => ask('select', {dsp: 0, id: 'inputA'}));
  await until('the controls of another', async () => await tab('Cab').count() === 0 && await tabs.first().getAttribute('class') === 'on');
  await workbench.evaluate(at => { ask('select', at); openTab('controls'); receive({type: 'options', options: {...options, layout: 'workbench'}}); }, was);
});

test('Focus Mode opens on the selected block, its knob turns, and Escape goes back', async () => {
  await workbench.evaluate(() => window.chrome.webview.postMessage(JSON.stringify({name: 'menu', value: 'focus'})));
  const focus = await pageAt('focus_view.html');
  await focus.locator('.ctl[data-id=Gain] .dial').waitFor();
  const names = await focus.locator('#chain').innerText();
  for (const name of ['Paper Drive', 'Tin Amp', 'Long Hall', 'Slow Tape']) assert.ok(names.includes(name), name + ' in ' + names);
  await until('the Workbench told it is hidden', () => workbench.evaluate(() => visible === false));
  const before = actions('set').length;
  await drag(focus, focus.locator('.ctl[data-id=Gain] .dial'), 40);
  await until('the end', () => actions('set').slice(before).some(a => a.page === 'focus' && a.value.phase === 'end'));
  const turned = actions('set').slice(before);
  assert.equal(turned[0].value.phase, 'begin');
  assert.ok(turned.every(a => a.page === 'focus' && a.value.id === 'block1' && a.value.key === 'Gain'), JSON.stringify(turned));
  await focus.locator('#presetNext').click();
  await focus.locator('.leaving').getByText('Don\u2019t save').click();
  await until('the new chain in Focus Mode', async () => /Second Wind/.test(await text(focus, '#presetButton')) && /Glass Chorus/.test(await text(focus, '#chain')));
  await until('focus shown', () => focus.evaluate(() => visible === true));
  await focus.keyboard.press('Escape');
  await until('exit', () => actions('exit').length === 1);
  await until('the Workbench back', () => workbench.evaluate(() => visible === true));
});

test('in Focus Mode an Undo right after a turn shows the old value, by the button and by the key', async () => {
  await workbench.evaluate(() => window.chrome.webview.postMessage(JSON.stringify({name: 'menu', value: 'focus'})));
  const focus = await pageAt('focus_view.html');
  await until('focus shown', () => focus.evaluate(() => visible === true));
  const knob = focus.locator('.ctl:has(.dial)').first();
  await knob.waitFor();
  const gain = () => knob.locator('.val').innerText(), before = await gain();
  for (const undo of [() => focus.locator('#undo').click(), () => focus.keyboard.press(MAIN + '+z')]) {
    await drag(focus, knob.locator('.dial'), 40);
    await until('turned', async () => await gain() !== before);
    await until('undo offered', () => focus.locator('#undo').isEnabled());
    await undo();                                         // (within the 600 ms the knob keeps what the hand set)
    await until('the old value', async () => await gain() === before, 2000);
  }
  await focus.keyboard.press('Escape');
  await until('the Workbench back', () => workbench.evaluate(() => visible === true));
});

test('the page cannot leave, open a window or reach another address', async () => {
  const seen = await workbench.evaluate(async () => {
    const opened = window.open('https://app.focus.example/focus_view.html');
    let status = 0;
    try { status = (await fetch('https://app.focus.example/../nothing-here.png')).status; } catch (_) { status = -1; }
    return {opened: opened === null, status};
  });
  assert.deepEqual(seen, {opened: true, status: 404});
  await workbench.evaluate(() => { location.href = 'https://example.com/'; });
  await new Promise(done => setTimeout(done, 200));
  assert.equal(workbench.url(), 'https://app.focus.example/workbench.html');
});

// The top bar with eight long snapshot names, the metronome tile and an Undo to click: what of it is under another, or cut.
const covered = () => workbench.evaluate(() => {
  const bar = ['presetPrev', 'presetButton', 'presetNext', 'save', 'undo', 'redo', 'tempo', 'metro', 'toFocus'].map(id => document.getElementById(id));
  // (a narrow window shows only the snapshot that is being named)
  const snapButtons = [...document.querySelectorAll('#snaps button')].filter(button => innerWidth > 1240 || !naming || button.offsetWidth);
  const bad = [...bar, ...snapButtons].filter(button => {
    const r = button.getBoundingClientRect(), there = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return r.right > innerWidth || !button.contains(there);
  }).map(button => button.id || button.innerText);
  const snaps = document.getElementById('snaps'), grp = snaps.querySelector('.grp'), input = snaps.querySelector('.naming input');
  if (grp.scrollWidth > grp.clientWidth) bad.push('5-8 is cut');
  for (const button of naming ? [] : snapButtons) {       // (a press in the middle third chooses the snapshot: it is not on its pencil or its colour)
    const r = button.getBoundingClientRect(), third = r.width / 3;
    // (by its place: the pencil is seen, and takes the press, only under the pointer)
    if ([...button.querySelectorAll('.pen, .snapled')].some(part => {
      const at = part.getBoundingClientRect();
      return getComputedStyle(part).pointerEvents !== 'none' && at.width && at.right > r.x + third && at.x < r.right - third;
    })) bad.push(button.innerText + ' cannot be pressed');
  }
  if (snaps.scrollWidth > snaps.clientWidth) bad.push('the snapshots overflow');
  if (input && input.getBoundingClientRect().width < 60) bad.push('the name box is too narrow');
  return bad;
});

test('no button of the top bar lies under another, down to the smallest window', async () => {
  const size = (width, height) => app.evaluate(({BaseWindow}, to) => BaseWindow.getAllWindows()[0].setSize(...to), [width, height]);
  const before = await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].getSize());
  try {
    for (const width of [1353, 1200, 900]) {
      await size(width, 700);
      await until('the width', () => workbench.evaluate(w => Math.abs(innerWidth - w) < 40, width));
      for (const naming of [false, true]) {
        await workbench.evaluate(rename => {
          naming && naming.input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}));
          state.snapshots = Array.from({length: 8}, (_, n) => 'CHORUS SOLO ' + (n + 1));
          state.tempo = 120;
          drawBar();
          const metro = document.getElementById('metro');
          metro.hidden = false;
          metro.textContent = '12 > This preset, accented';
          document.getElementById('presetName').textContent = 'A Long Preset Name';
          document.getElementById('undo').disabled = false;
          if (rename) startRename('snapshot', 0);
        }, naming);
        assert.deepEqual(await covered(), [], width + (naming ? ' naming' : ''));
      }
    }
  } finally {
    await workbench.evaluate(() => { if (naming) naming.input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); drawBar(); });
    await size(...before);
    // (a Mac takes its time, and the size it has at the close is the one that is kept)
    await until('the size it had', () => app.evaluate(({BaseWindow}, width) => BaseWindow.getAllWindows()[0].getNormalBounds().width === width, before[0]));
  }
});

test('the pages made no errors', async () => {
  // (the one picture asked for above that is not there)
  const seen = await errors();
  assert.equal(seen.filter(line => line.includes('nothing-here.png')).length, 1, 'errors are seen');
  assert.deepEqual(seen.filter(line => !line.includes('nothing-here.png')), []);
});
