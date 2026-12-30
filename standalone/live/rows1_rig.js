// What rows1.js acts with: the window, its pages, and a player's clicks and keys. Nothing here asks the host anything but
// foot(), which stands for a foot at the made-up Floor.
'use strict';
const path = require('path');

class Left extends Error {                              // a part that cannot be checked here
  constructor(why) { super(why); this.left = true; }
}
const leave = why => { throw new Left(why); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const sure = (ok, what) => { if (!ok) throw Error(what); };

async function open({_electron, APP, OUT, command, FAKE, STORE, REAL, STATE}) {
  const run = {FAKE, STORE, REAL, OUT, leave, sure, same, app: null, w: null, s: null, start: null, startChain: ''};
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: JSON.stringify(command)};
  if (FAKE) env.HXU_ROWS_STATE = STATE;
  if (process.env.HXU_VISIBLE) delete env.HXU_OFFSCREEN;     // (window1.js: where the window stands is what it looks at)
  delete env.ELECTRON_RUN_AS_NODE;

  run.page = async file => {
    for (const end = Date.now() + 9000; ;) {
      const found = run.app.windows().find(p => p.url().endsWith('/' + file));
      if (found) return found;
      sure(Date.now() < end, 'no page ' + file);
      await new Promise(d => setTimeout(d, 40));
    }
  };
  const going = () => sure(!run.stop && !run.over, 'stopped: out of time');
  run.until = async (what, page, check, arg, ms = 8000) => {
    going();
    try { await page.waitForFunction(check, arg, {timeout: ms, polling: 25}); }
    catch (e) { throw Error('not seen: ' + what + (/Timeout/.test(e.message) ? '' : ' (' + e.message.split('\n')[0] + ')')); }
  };
  run.wait = async (what, check, ms = 8000) => {          // as until, for what only this script can see
    for (const end = Date.now() + ms; ;) {
      going();
      const found = await check();
      if (found) return found;
      sure(Date.now() < end, 'not seen: ' + what);
      await new Promise(d => setTimeout(d, 30));
    }
  };

  // ---- the window
  run.launch = async () => {
    run.app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(OUT, 'profile')], cwd: APP, env, timeout: 9000});
    // (the dialogs off the screen: answered here as the player would, and noted)
    await run.app.evaluate(({app}) => {
      app.asked = []; app.answer = 1; app.savePath = null; app.openPath = null;
      app.dialogs = {
        showMessageBox: async (_, o) => { app.asked.push(o.message || o.title); return {response: app.answer}; },
        showSaveDialog: async () => app.savePath ? {canceled: false, filePath: app.savePath} : {canceled: true},
        showOpenDialog: async () => app.openPath ? {canceled: false, filePaths: [app.openPath]} : {canceled: true, filePaths: []},
      };
    });
    if (FAKE) await require('./rows4_tone.js').site(run.app);     // (the made-up host has a made-up key: never the real site)
    run.app.context().setDefaultTimeout(6000);
    run.w = await run.page('workbench.html');
    run.s = await run.page('sheet.html');
    await run.ready(run.w);
    // (a capture in an IR slot: the page's notice of it lies over some controls until it is answered)
    const notice = run.w.locator('#litemig');
    await run.w.addLocatorHandler(notice, () => notice.getByText('Not now').click());
  };
  run.ready = page => run.until('a preset on the page', page, () => typeof state !== 'undefined' && state && state.preset &&
                                state.blocks.length && state.presets, undefined, 9000);
  run.quit = async () => {                              // the player closes the window: answered "Close" if it asks
    const gone = new Promise(done => run.app.once('close', done));
    await run.app.evaluate(({app, BaseWindow}) => { app.answer = 0; BaseWindow.getAllWindows()[0].close(); }).catch(() => {});
    await Promise.race([gone, new Promise((_, no) => setTimeout(() => no(Error('the window did not close')), 8000))]);
    run.app = null;
  };
  run.close = async () => {
    if (run.app) await Promise.race([run.app.close(), new Promise(d => setTimeout(d, 6000))]);
  };
  run.restart = async () => { await run.quit(); await run.launch(); };

  // ---- what is shown
  run.view = () => run.w.evaluate(() => ({preset: state.preset, changed: state.changed === true, snapshot: state.snapshot,
    tempo: state.tempo, selected: state.selected && state.selected.id,
    mark: !document.getElementById('edited').hidden && document.getElementById('edited').offsetParent !== null}));
  run.chain = () => run.w.evaluate(() => state.blocks.filter(b => b.id.startsWith('block')).map(b => [b.dsp, b.lane || 0, b.position, b.model, b.enabled]));
  run.count = async () => (await run.chain()).length;
  run.tiles = () => run.w.locator('#board .tile[data-id^=block]');
  run.tile = (id, dsp = 0) => run.w.locator(`#board .tile[data-dsp="${dsp}"][data-id="${id}"]`);
  run.blocks = () => run.w.evaluate(() => state.blocks.filter(b => b.id.startsWith('block'))
    .map(b => ({id: b.id, dsp: b.dsp, model: b.model, position: b.position})));
  // The first block of the chain that fits, clicked: its controls are up.
  run.pick = async (test, what) => {
    const found = (await run.blocks()).find(test);
    sure(found, 'no block here: ' + what);
    await run.select(found);
    return found;
  };
  run.select = async block => {
    await run.tile(block.id, block.dsp).click();
    await run.until('the block ' + block.id + ' is picked', run.w, b => state.selected && state.selected.id === b.id && state.selected.dsp === b.dsp &&
                    document.querySelector('#insp h4'), block);
    // (its values are drawn a frame after the page's own pick; an input or a split may have none)
    await run.until('its values', run.w, () => Object.keys(state.values || {}).length > 0, undefined, 700).catch(() => {});
    await run.w.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  };
  run.tab = async name => run.w.locator('#insp .tabs button', {hasText: name}).click();
  run.press = async key => { going(); await run.w.keyboard.press(key); };
  // A key the window itself takes (keys.js): Playwright's do not reach it, so Electron sends it as the keyboard would.
  run.windowKey = (keyCode, modifiers = []) => run.app.evaluate(({webContents}, input) => {
    const page = webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html'));
    for (const type of ['keyDown', 'keyUp']) page.sendInputEvent({type, ...input});
  }, {keyCode, modifiers});
  run.menu = async id => {
    await run.wait('the menu entry ' + id + ' can be chosen', () => run.app.evaluate(({app}, i) => app.menu.getMenuItemById(i).enabled, id));
    await run.app.evaluate(({app}, i) => app.menu.getMenuItemById(i).click(), id);
  };
  run.drag = async (page, locator, up) => {             // a knob, turned by dragging it up
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox(), x = box.x + box.width / 2, y = box.y + box.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let step = 1; step <= 6; step++) {
      await page.mouse.move(x, y - up * step / 6);
      await page.evaluate(() => new Promise(requestAnimationFrame));
    }
    await page.mouse.up();
  };
  run.knobText = (page, sel) => page.locator(sel + ' .val').first().innerText();
  // A knob of the block shown turned by a drag, away from where it stands. Its words before and after.
  run.turn = async (id) => {
    const knob = run.w.locator(`#insp .knob[data-id="${id}"]`), before = await knob.locator('.val').innerText();
    for (const up of [50, -50]) {
      await run.drag(run.w, knob.locator('.dial'), up);
      try {
        await run.until('the knob moves', run.w, ([i, b]) => document.querySelector(`#insp .knob[data-id="${i}"] .val`).innerText !== b, [id, before], 2500);
        return [before, await knob.locator('.val').innerText()];
      } catch (e) { if (up < 0) throw e; }
    }
  };
  run.knobIs = (id, text) => run.until(`${id} shows ${text}`, run.w, ([i, t]) =>
    document.querySelector(`#insp .knob[data-id="${i}"] .val`).innerText === t, [id, text]);
  run.firstKnob = () => run.w.locator('#insp .knob[data-id]').first().getAttribute('data-id');
  run.undo = async () => {                               // as soon as the page offers it, as a player would
    await run.until('Undo offered', run.w, () => !document.getElementById('undo').disabled);
    await run.w.locator('#undo').click();
  };
  // Ctrl+Z, Ctrl+Y ... once the button is lit: the page ignores the key until then.
  run.undoKey = async (key, button = 'undo') => {
    await run.until(button + ' offered', run.w, b => !document.getElementById(b).disabled, button);
    await run.press(key);
  };
  run.chainIs = async (what, chain) => { try { return await run.until(what, run.w, c => JSON.stringify(state.blocks.filter(b => b.id.startsWith('block'))
    .map(b => [b.dsp, b.lane || 0, b.position, b.model, b.enabled])) === c, JSON.stringify(chain));
    } catch (e) {                                       // (what differs, block by block)
      const now = await run.chain(), all = Math.max(now.length, chain.length);
      throw Error(e.message + ': ' + [...Array(all).keys()].filter(n => JSON.stringify(now[n]) !== JSON.stringify(chain[n]))
        .map(n => `${JSON.stringify(now[n])} instead of ${JSON.stringify(chain[n])}`).join(', '));
    }
  };

  // ---- presets, by the drawer
  run.drawer = async (number, open = true) => {          // the rail's button n (0: presets), its drawer or tool
    const button = run.w.locator('#rail button').nth(number);
    const on = await button.evaluate(b => b.classList.contains('on'));
    if (on !== open) await button.click();
  };
  // The smallest window, with a drawer and without, with Floor look and in Focus Mode: each button can be pressed, scrolled to if need be.
  run.smallest = async () => {
    const sized = (...to) => run.app.evaluate(({BaseWindow}, [w, h]) => { const b = BaseWindow.getAllWindows()[0]; if (w) b.setSize(w, h); return b.getSize(); }, to);
    const before = await sized(), missed = [];
    await sized(900, 600);
    for (const open of [true, false]) {
      await run.drawer(1, open);
      await new Promise(done => setTimeout(done, 400));
      missed.push(...await run.covered(run.w, '.top button, #insp button, #board .tile', open ? ' (drawer)' : ''));
      if (process.env.HXU_SHOT) await run.w.screenshot({path: path.join(process.env.HXU_SHOT, `small_${open}.png`)});
    }
    await run.drawer(4);                                  // (Floor look: in the lower half, then as the full view)
    await run.until('Floor look', run.w, () => document.querySelector('#tool .flgrid button'));
    missed.push(...await run.covered(run.w, '#tool button', ' (Floor look)'));
    await run.w.locator('#toolCard button', {hasText: 'Full view'}).click();
    await run.until('its full view', run.w, () => document.querySelector('#vbody .flgrid button'));
    missed.push(...await run.covered(run.w, '#vw .btn, #vbody button', ' (Floor look, full)'));
    await run.w.locator('#vw .btn', {hasText: 'Back to the chain'}).click();
    await run.drawer(4, false);
    await run.w.locator('#toFocus').click();
    const focus = await run.page('focus_view.html');
    await run.until('Focus Mode', focus, () => visible && state && document.querySelector('#controls .dial'));
    const IN = '.bar button, .title button, .deck button, .deck .dial';
    missed.push(...await run.covered(focus, IN, ' (Focus Mode)'));
    await focus.locator('#lookButton').click();
    await new Promise(done => setTimeout(done, 400));
    missed.push(...await run.covered(focus, '#look button', ' (Focus Mode, its look)'));
    await focus.locator('#lookClose').click();
    await focus.locator('#back').click();
    await run.until('the editor again', run.w, () => visible);
    const snapshot = await run.w.evaluate(() => state.snapshot), other = snapshot ? 0 : 1;
    for (const n of [other, snapshot]) {                  // (a press in the middle of its button: not on its pencil)
      await run.w.locator(`#snaps button[data-index="${n}"]`).click();
      await run.until('snapshot ' + (n + 1) + ' in the smallest window', run.w, at => state.snapshot === at, n);
    }
    await sized(...before);
    run.sure(!missed.length, 'out of reach: ' + missed.join(', '));
  };
  // Focus Mode's bar with long names, from 1241 px on: the preset's name is whole and nothing of the bar lies on another.
  run.focusNames = async widths => {
    await run.w.locator('#toFocus').click();
    const focus = await run.page('focus_view.html');
    await run.until('Focus Mode', focus, () => visible && state && state.preset && document.querySelector('#controls .dial'));
    const content = (...to) => run.app.evaluate(({BaseWindow}, [w, h]) => { const b = BaseWindow.getAllWindows()[0]; if (w) { b.unmaximize(); b.setContentSize(w, h); } return b.getContentSize(); }, to);
    const before = await content(), wrong = [];
    for (const width of widths) {
      let asked = width;                                    // (the window may give more than asked for: ask less by as much)
      await run.wait('a page ' + width + ' wide', async () => {
        await content(asked, 720);
        await new Promise(done => setTimeout(done, 100));
        const got = await focus.evaluate(() => innerWidth);
        if (Math.abs(got - width) <= 1) return true;
        asked += width - got;
      });
      wrong.push(...await focus.evaluate(() => {          // (named and measured at once: the host cannot redraw between)
        const $ = id => document.getElementById(id), box = e => e.getBoundingClientRect(), all = s => document.querySelector(s);
        const kept = [state.preset.name, state.snapshot, state.snapshots];
        state.preset.name = 'WWide Lead Tones'; state.snapshot = 0; state.snapshots = ['Ambient Chorus W', ...kept[2].slice(1)];
        drawBar();
        const next = box($('presetNext')), at = document.elementFromPoint(next.x + next.width / 2, next.y + next.height / 2);
        const found = [];
        for (const id of ['preset', 'presetName']) if ($(id).scrollWidth > $(id).clientWidth) found.push(`${id} shows ${$(id).clientWidth} of ${$(id).scrollWidth}`);
        if (!$('presetNext').contains(at)) found.push('presetNext is covered');
        if (next.right > box($('preset')).right + 1) found.push('presetNext is cut');
        if (box($('preset')).right > box($('snapButton')).left) found.push('the preset runs into the snapshot');
        if (box(all('.bar-left')).right > box(all('.bar-right')).left) found.push('the two halves of the bar run together');
        if (box(all('.bar-right')).right > box(all('.viewsw')).left) found.push('the bar runs under Editor | Focus');
        if (box($('snapName')).width < 60) found.push('the snapshot name is gone');
        // (a part of a pixel short and the name already ends in dots, which scrollWidth does not tell)
        const words = document.createRange(); words.selectNodeContents($('snapName'));
        const short = words.getBoundingClientRect().width - box($('snapName')).width;
        if (innerWidth >= 1400 && short > 0) found.push(`the snapshot name ends in dots (${short.toFixed(3)} px short)`);
        [state.preset.name, state.snapshot, state.snapshots] = kept;
        drawBar();
        return found.map(words => innerWidth + ' px: ' + words);
      }));
    }
    await content(...before);
    await focus.locator('#back').click();
    await run.until('the editor again', run.w, () => visible);
    run.sure(!wrong.length, wrong.join(', '));
  };
  // The look panel's Art packs button, as the Workbench's own: an Art packs question left open does not stay open.
  run.focusPacks = async () => {
    await run.w.locator('#toFocus').click();
    const focus = await run.page('focus_view.html');
    await run.until('Focus Mode', focus, () => visible && state && document.querySelector('#controls .dial'));
    await focus.locator('#lookButton').click();
    // (a made-up Floor state and every press in one turn: the host's own state cannot come between and end a question)
    const left = await focus.evaluate(() => {
      const press = (where, word) => {
        const found = [...document.querySelectorAll(where + ' button')].find(b => b.textContent === word);
        if (found) found.click();
        return !!found;
      };
      const packs = () => document.getElementById('lookPacks').click();
      const open = where => [...document.querySelectorAll(where + ' button')].some(b => b.textContent === 'Not now');
      const wrong = [];
      floorState({can_send: true, headline: {key: 'current'}, chip: {key: 'look'}});
      if (!press('#lookChip', 'Apply now') || !open('#lookChip')) wrong.push("no chip's question to drop");
      packs(); packs();                                     // (to Art packs from the chip's question, and back)
      if (open('#lookChip')) wrong.push("the chip's question is still open");
      packs();
      if (!press('#lookPane', 'Send everything again') || !open('#lookPane')) wrong.push('no question of Art packs to drop');
      packs(); packs();                                     // (back to the look, and to Art packs again)
      if (open('#lookPane')) wrong.push('the question of Art packs is still open');
      return wrong;
    });
    await focus.locator('#lookClose').click();
    await focus.locator('#back').click();
    await run.until('the editor again', run.w, () => visible);
    run.sure(!left.length, left.join(', '));
  };
  // The buttons of a page that cannot be pressed in their middle, not even scrolled to; note: added to each name.
  run.covered = (page, buttons, note = '') => page.evaluate(([all, words]) => [...document.querySelectorAll(all)].filter(button => {
    button.scrollIntoView({block: 'nearest', inline: 'nearest'});
    const r = button.getBoundingClientRect(), at = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return r.width && getComputedStyle(button).visibility === 'visible' && !button.contains(at);
  }).map(button => (button.innerText || button.title || button.id).replace(/\s+/g, ' ') + words), [buttons, note]);
  run.answerGuard = async name => {
    await run.w.locator('.modal .guard button', {hasText: name === 'drop' ? /^Don.t save$/ : name}).click();
    await run.until('the question gone', run.w, () => !document.querySelector('.modal .guard'));
  };
  // Another preset of this setlist by its place in the drawer; a preset with changes is left without saving.
  run.load = async (number) => {
    await run.drawer(0);
    await run.w.locator('#drawer .prow').nth(number).click();
    await run.until('the preset or the question', run.w, n => document.querySelector('.modal .guard') || state.preset.number === n, number);
    if (await run.w.locator('.modal .guard').count()) await run.answerGuard('drop');
    // (the Floor itself now and then calls a preset edited that is loaded right after an Undo, though it is as stored: said, and loaded again)
    await run.w.waitForTimeout(1500);
    if (await run.w.evaluate(n => state.preset && state.preset.number === n && state.changed, number)) {
      console.log('the Floor calls preset ' + number + ' edited right after its load: loaded again');
      for (const n of [number ? 0 : 1, number]) {       // (the loaded one's own row does nothing)
        await run.w.locator('#drawer .prow').nth(n).click();
        await run.until('the preset or the question', run.w, k => document.querySelector('.modal .guard') || state.preset.number === k, n);
        if (await run.w.locator('.modal .guard').count()) await run.answerGuard('drop');
        await run.until('the preset', run.w, k => state.preset.number === k && !state.changed, n);
      }
    }
    await run.until('preset ' + number + ' as stored', run.w, n => state.preset && state.preset.number === n && state.changed === false &&
                    state.blocks.length && document.querySelector('#presetButton').innerText.includes(state.preset.name), number);
    await run.drawer(0, false);
  };
  // Escape for whatever is open (a question, a list, a panel).
  run.tidy = async () => {
    if (!run.app) return run.launch();
    for (let n = 0; n < 3; n++) {
      if (await run.s.evaluate(() => !!kind)) await run.s.keyboard.press('Escape');
      else await run.w.keyboard.press('Escape');
    }
    const focus = run.app.windows().find(p => p.url().endsWith('/focus_view.html'));
    if (focus && await focus.evaluate(() => visible === true)) await focus.locator('#back').click();
  };
  // Back on the preset the run began with, as it is stored.
  run.home = async () => {
    await run.tidy();
    if (!run.start) return;
    for (let n = 0; n < 8 && await run.w.locator('.modal .guard').count(); n++) await run.answerGuard('Stay');
    const now = await run.view();
    if (now.preset.setlist !== run.start.setlist) throw Error('another setlist is loaded');
    if (now.preset.number !== run.start.number) await run.load(run.start.number);
    else if (now.changed || now.mark) {
      await run.load(run.start.number === 0 ? 1 : run.start.number - 1);
      await run.load(run.start.number);
    }
    await run.chainIs('the chain as it was', run.startChain);
    await run.drawer(0, false);
  };
  run.begin = async () => {
    await run.launch();
    const now = await run.view();
    if (now.changed || now.mark) {
      run.app.evaluate(({app}) => { app.answer = 0; }).catch(() => {});
      throw Error('the preset has changes that are not saved: save or reload it first');
    }
    run.start = now.preset;
    run.startChain = await run.chain();
  };
  run.end = async () => {
    await run.home();
    const now = await run.view();
    sure(same(now.preset, run.start) && !now.changed && same(await run.chain(), run.startChain), 'not back on the first preset as it was');
    const bad = await run.app.evaluate(({app}) => app.problems.filter(l => /\b(ERROR|Error|Traceback|Uncaught)\b/.test(l)));
    console.log(`ended on preset ${now.preset.number} "${now.preset.name}", preset and chain as before; problems: ${bad.length ? (process.env.HXU_ROWS_VERBOSE ? (await run.app.evaluate(({app}) => app.problems.join("\n"))).slice(-2500) : bad.slice(0, 6).join(" | ").slice(0, 900)) : 'none'}`);
  };

  // ---- at the unit
  run.foot = async (what, args) => {
    if (!FAKE) leave('needs a foot at the unit');
    await run.w.evaluate(t => window.chrome.webview.postMessage(t), JSON.stringify({name: 'foot', value: {do: what, args}}));
  };
  return run;
}

module.exports = {open};
