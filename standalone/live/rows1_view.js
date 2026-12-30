// Stage 1 and the layouts: the preset, the chain, knobs, Focus Mode, the Workbench and the window.
'use strict';

const isAmp = b => /^HD2_(Amp|Preamp|Drive|Dist)/.test(b.model);
const other = (at, by = 1) => (at + by + 128) % 128;

async function s105(run, part) {
  const {w, start} = run, at = start.number;
  const loaded = async n => {
    await run.until(`preset ${n} is shown`, w, n => state.preset.number === n && state.changed === false &&
                    document.querySelector('#presetButton').innerText.includes(state.presets[n]), n);
  };
  await part('a click in the preset list loads it', async () => { await run.load(other(at, 2)); });
  await part('the arrows load the next and the one before', async () => {
    await run.load(at);
    await w.locator('#presetNext').click(); await loaded(other(at));
    await w.locator('#presetPrev').click(); await loaded(at);
  });
  await part('the list at the preset name loads it', async () => {
    await w.locator('#presetButton').click();
    const row = w.locator('#presetList button:visible', {hasText: String(other(at, 3)).padStart(3, '0')}).first();
    await row.click(); await loaded(other(at, 3));
  });
  await part('a change of preset made at the unit is followed', async () => {
    await run.foot('preset', [start.setlist, other(at, 4)]); await loaded(other(at, 4));
  });
}

async function s106(run, part) {
  const {w} = run;
  const edit = async () => {
    await run.pick(isAmp, 'an amp or a drive');
    const id = await run.firstKnob();
    await run.turn(id);
    await run.until('the unsaved mark', w, () => !document.getElementById('edited').hidden && state.changed === true);
  };
  const asked = () => run.until('the question before leaving', w, () => !!document.querySelector('.modal .guard'));
  await part('no mark before a change', async () => { run.sure(!(await run.view()).mark, 'marked unchanged'); });
  await part('a knob turned shows the mark', edit);
  await part('leaving asks, "Stay here" stays', async () => {
    await w.locator('#presetNext').click(); await asked();
    await run.answerGuard('Stay here');
    const now = await run.view();
    run.sure(now.preset.number === run.start.number && now.mark, 'left, or the mark went');
  });
  await part('the preset list asks too', async () => {
    await run.drawer(0);
    await w.locator('#drawer .prow').nth(other(run.start.number, 2)).click(); await asked();
    await run.answerGuard('Stay here');
    await run.drawer(0, false);
  });
  await part('"Don\'t save" leaves, and the change is gone', async () => {
    await w.locator('#presetNext').click(); await asked();
    await run.answerGuard('drop');
    await run.until('the next preset', w, n => state.preset.number === n && !state.changed, other(run.start.number));
    await run.load(run.start.number);
    await run.chainIs('as stored', run.startChain);
    run.sure(!(await run.view()).mark, 'still marked');
  });
  await part('after a restart of the editor the mark is there and leaving asks', async () => {
    await edit();
    await run.restart();
    const w = run.w;
    await run.until('the mark after the restart', w, () => !document.getElementById('edited').hidden);
    await w.locator('#presetNext').click();
    await run.until('the question after the restart', w, () => !!document.querySelector('.modal .guard'));
    await run.answerGuard('Stay here');
  });
}

async function s108(run, part) {
  await part('a click picks the block and its controls show', async () => {
    const blocks = await run.blocks();
    for (const block of [blocks[blocks.length - 1], blocks[0]]) {
      await run.select(block);
      await run.until('it is the tile marked', run.w, b => document.querySelector(`#board .tile.on[data-id="${b.id}"]`), block);
    }
  });
  await part('a selection made at the unit is followed', async () => {
    await run.foot('select', [9]);                      // (the output of path 1)
    await run.until('the output is picked', run.w, () => state.selected.id === 'outputA' && document.querySelector('#board .tile.io.on'));
    await run.foot('select', [0]);
    await run.until('the input is picked', run.w, () => state.selected.id === 'inputA');
  });
}

async function s109(run, part) {
  const {w} = run;
  await part('a knob drag is one change: one Undo puts it back', async () => {
    await run.pick(isAmp, 'an amp or a drive');
    const id = await run.firstKnob();
    const [before] = await run.turn(id);
    await run.undo(); await run.knobIs(id, before);
    await run.until('nothing more to undo', w, () => state.changed === false || state.undo === false);
  });
  // A control of the chain that fits `has`: the block with it is picked.
  const withControl = async (has, what) => {
    for (const block of await run.blocks()) {
      await run.select(block);
      if (await w.locator(has).count()) return block;
    }
    run.leave('no block of this preset has ' + what);
  };
  await part('a switch', async () => {
    await withControl('#insp .sw[data-id]', 'a switch');
    const sw = w.locator('#insp .sw[data-id]').first(), before = await sw.innerText();
    await sw.locator('button.lever, button').first().click();
    await run.until('the switch moved', w, b => document.querySelector('#insp .sw[data-id]').innerText !== b, before);
    await run.undo();
    await run.until('Undo puts the switch back', w, b => document.querySelector('#insp .sw[data-id]').innerText === b, before);
  });
  await part('a list', async () => {
    await withControl('#insp .knob select', 'a list');
    const list = w.locator('#insp .knob select').first(), was = await list.inputValue();
    const to = await list.evaluate(s => [...s.options].find(o => o.value !== s.value).value);
    await list.selectOption(to);
    await run.until('the list shows the new one', w, t => document.querySelector('#insp .knob select').value === t && state.changed, to);
    await run.undo();
    await run.until('Undo puts the list back', w, t => document.querySelector('#insp .knob select').value === t, was);
  });
  await part('a time follows the tempo as a note', async () => {
    await withControl('#insp button.sync', 'a time with Sync');
    const sync = w.locator('#insp button.sync').first();
    const knob = w.locator('#insp .knob', {has: w.locator('button.sync')}).or(w.locator('#insp .knob[data-id=Time]')).first();
    const words = () => knob.locator('.val').innerText(), note = /\d\/\d|Triplet|Dotted/i;
    const was = await words(), on = note.test(was);
    await sync.click();
    await run.wait('Sync swaps note and time', async () => note.test(await words()) !== on);
    await sync.click();
    await run.wait('Sync swaps back', async () => note.test(await words()) === on);
  });
  await part('a value turned at the unit shows', async () => {
    if (!run.FAKE) run.leave('needs a foot at the unit');
    await run.pick(isAmp, 'an amp or a drive');
    const id = await run.firstKnob(), before = await run.knobText(w, `#insp .knob[data-id="${id}"]`);
    // (the grid's place of the block is not on the page: the one the made-up unit picks tells it)
    const picked = (await run.view()).selected;
    let grid = 0;
    for (let n = 1; n <= 8 && !grid; n++) {
      await run.foot('select', [0]); await run.until('input', w, () => state.selected.id === 'inputA');
      await run.foot('select', [n]);
      await run.until('a selection', w, () => state.selected.id !== 'inputA', undefined, 1500).catch(() => {});
      if ((await run.view()).selected === picked) grid = n;
    }
    run.sure(grid, 'the block was not found on the made-up grid');
    await run.foot('value', [grid, 0, 0.83]);
    await run.until('the knob shows the unit\'s value', w, ([i, b]) => document.querySelector(`#insp .knob[data-id="${i}"] .val`).innerText !== b, [id, before]);
  });
}

async function focusMode(run) {
  await run.w.locator('#toFocus').click();
  const f = await run.page('focus_view.html');
  await run.until('Focus Mode is shown', f, () => typeof state !== 'undefined' && state && state.preset && visible === true);
  return f;
}

async function s113(run, part) {
  const block = await run.pick(isAmp, 'an amp or a drive');
  const f = await focusMode(run);
  await part('the large block is the selected one, with its knobs', async () => {
    const title = await run.w.evaluate(id => catalog.models[state.blocks.find(b => b.id === id).model].name, block.id);
    await run.until('its name is large', f, t => document.querySelector('#modelButton').innerText.includes(t), title);
    await run.until('knobs', f, () => document.querySelectorAll('#controls .ctl[data-id] .dial, .ctl[data-id] .dial').length > 0);
  });
  await part('a knob turns there', async () => {
    const id = await f.locator('.ctl[data-id]').first().getAttribute('data-id'), sel = `.ctl[data-id="${id}"]`;
    const before = await f.locator(sel).innerText();
    await run.drag(f, f.locator(sel + ' .dial'), 45);
    await run.until('its value changes', f, ([s, b]) => document.querySelector(s).innerText !== b, [sel, before]);
    await f.locator('#undo').click();
    await run.until('Undo right after the drag shows the old value', f, ([s, b]) => document.querySelector(s).innerText === b, [sel, before], 4000);
  });
  await part('another block of the chain is picked there', async () => {
    const tile = f.locator('#chain .blk').nth(2), name = (await tile.innerText()).trim().split('\n')[0];
    await tile.click();
    await run.until('it becomes the large one', f, () => document.querySelectorAll('#chain .blk')[2].classList.contains('sel'));
    run.sure(name, 'no name on the tile');
  });
  await part('a snapshot (scene) is chosen there', async () => {
    const before = await f.evaluate(() => state.snapshot);
    await f.locator('#snapButton').click();
    await f.locator('#snapList button:visible').nth(before === 1 ? 2 : 1).click();
    await run.until('the snapshot', f, b => state.snapshot !== b, before);
    await f.locator('#snapButton').click();
    await f.locator('#snapList button:visible').nth(before).click();
    await run.until('the first snapshot', f, b => state.snapshot === b, before);
  });
  await part('the background and the pictures are drawn', async () => {
    await run.until('the scene picture', f, () => [...document.querySelectorAll('#scene .plate img')].some(i => i.naturalWidth > 0));
    await run.until('block pictures on the chain', f, () => [...document.querySelectorAll('#chain .blk img')].some(i => i.naturalWidth > 0));
    await run.until('the large picture', f, () => [...document.querySelectorAll('#gearPicture, #gear img, #gear canvas')]
      .some(i => (i.naturalWidth || i.width) > 0 && i.offsetParent), undefined, 4000);
  });
  await part('"Editor" goes back to the Workbench', async () => {
    await f.locator('#back').click();
    await run.until('the Workbench', run.w, () => visible === true);
  });
}

async function s114(run, part) {
  const {w} = run;
  await part('the top bar\'s buttons are not covered by another', async () => {
    await run.pick(isAmp, 'an amp or a drive');
    await w.locator('#insp .btn.power').click();          // (a change, so that Undo is offered: greyed it lies on top)
    await run.until('Undo offered', w, () => !document.getElementById('undo').disabled);
    const covered = await w.evaluate(() => ['presetButton', 'save', 'undo', 'redo', 'tempo', 'metro', 'toFocus'].filter(id => {
      const button = document.getElementById(id);
      if (!button.offsetParent) return false;
      const r = button.getBoundingClientRect(), there = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return !button.contains(there);
    }).map(id => id + ' (window ' + innerWidth + ' wide)'));
    await run.undo();
    run.sure(!covered.length, 'covered by the snapshot buttons: ' + covered.join(', '));
  });
  await part('the rail\'s drawers open and close', async () => {
    for (const [n, name] of [[0, 'Presets'], [1, 'capture'], [2, 'IR']]) {
      await run.drawer(n);
      await run.until(name + ' drawer', w, t => { const d = document.querySelector('#drawer'); return d.offsetParent && new RegExp(t, 'i').test(d.innerText); }, name);
      await run.drawer(n, false);
      await run.until(name + ' drawer closed', w, () => !document.querySelector('#drawer').offsetParent);
    }
  });
  await part('the rail\'s panels open and close', async () => {
    for (const n of [4, 5, 7]) {
      await run.drawer(n);
      await run.until('panel ' + n, w, () => document.querySelector('#tool').offsetParent);
      await run.drawer(n, false);
      await run.until('panel ' + n + ' closed', w, () => !document.querySelector('#tool').offsetParent);
    }
  });
  await part('the block card bypasses and removes, with Undo', async () => {
    const block = await run.pick(isAmp, 'an amp or a drive'), count = await run.count();
    const power = w.locator('#insp .btn.power'), was = await power.getAttribute('aria-pressed');
    await power.click();
    await run.until('bypass shown', w, ([id, v]) => document.querySelector('#insp .btn.power').getAttribute('aria-pressed') !== v &&
                    document.querySelector(`#board .tile[data-id="${id}"]`).classList.contains('off') === (v === 'true'), [block.id, was]);
    await run.undo();
    await run.until('bypass undone', w, v => document.querySelector('#insp .btn.power').getAttribute('aria-pressed') === v, was);
    await w.locator('#insp .btn.danger').click();
    await run.until('the block gone', w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n - 1, count);
    await run.undo();
    await run.chainIs('the block back', run.startChain);
  });
  await part('the knobs of a block are under the chain, in tabs', async () => {
    await run.pick(isAmp, 'an amp or a drive');
    for (const name of ['Bypass and controllers', 'Snapshot values', 'Controls']) {
      await run.tab(name);
      await run.until('tab ' + name, w, t => document.querySelector('#insp .tabs button.on').innerText.includes(t), name);
    }
  });
}

async function s115(run, part) {
  const size = () => run.app.evaluate(({BaseWindow}) => { const b = BaseWindow.getAllWindows()[0].getBounds(); return [b.width, b.height]; });
  await part('dark title', async () => {
    run.sure(await run.app.evaluate(({nativeTheme}) => nativeTheme.themeSource === 'dark' && nativeTheme.shouldUseDarkColors), 'the theme is not dark');
  });
  await part('the window keeps its size over a restart', async () => {
    await run.app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].setSize(1180, 700));
    await run.wait('the size', async () => (await size())[0] === 1180);
    await run.restart();
    run.sure((await size()).every((side, n) => Math.abs(side - [1180, 700][n]) <= 8), 'came back as ' + await size());     // (Windows rounds it on a scaled screen, once)
  });
  await part('in the smallest window every button can be pressed', () => run.smallest(), 20000);
  await part('Focus Mode names the preset in full from 1241 px on', () => run.focusNames([1241, 1260, 1280, 1281, 1290, 1340, 1400, 1480, 1500, 1580, 1600]), 20000);
  await part('the Art packs button of Focus Mode drops an open question', () => run.focusPacks(), 20000);
  await part('the window keeps its place', async () => run.leave('a test window stays off the screen: its place cannot be seen'));
}

async function x01(run, part) {
  const {w} = run;
  const choose = async name => {
    await w.locator('#menuButton').click();
    await w.locator('#menu button.lay', {hasText: name}).click();
  };
  const layout = () => w.evaluate(() => layout);
  await part('the layout menu lists the layouts', async () => {
    await w.locator('#menuButton').click();
    const names = await w.locator('#menu button.lay').allInnerTexts();
    run.sure(['Workbench', 'Classic+', 'Rig on stage'].every(n => names.some(t => t.startsWith(n))), 'listed: ' + names.map(t => t.split('\n')[0]));
    await run.press('Escape');
  });
  for (const [name, id] of [['Classic+', 'classicplus'], ['Rig on stage', 'stage']]) {
    await part(name + ' is drawn, with the chain and a knob that turns', async () => {
      await choose(name);
      await run.until('the layout', w, l => layout === l || document.querySelector('#app').className.includes('lay-' + l), id);
      const block = (await run.blocks()).find(isAmp);
      await run.tile(block.id, block.dsp).click();
      await run.until('the block is picked', w, i => state.selected.id === i, block.id);
      // (Classic+ has sliders in a list, the others have knobs)
      const control = w.locator('input[type=range]:visible, .knob[data-id] .dial:visible, [role=slider]:visible').first();
      await control.waitFor();
      const values = () => w.evaluate(() => JSON.stringify(state.values));
      const before = await values(), box = await control.boundingBox();
      for (const way of [1, -1]) {                       // (a control at the end of its travel moves only the other way)
        await w.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
        await w.mouse.down();
        await w.mouse.move(box.x + box.width * (0.5 + 0.3 * way), box.y + box.height / 2 - (box.height > 20 ? 45 * way : 0), {steps: 6});
        await w.mouse.up();
        const moved = await run.until('a value changes', w, v => JSON.stringify(state.values) !== v, before, 3000).then(() => true, () => false);
        if (moved) break;
        run.sure(way > 0, 'a drag of the first control changes nothing');
      }
      await run.until('Undo offered', w, () => !document.getElementById('undo').disabled);
      await w.locator('#undo').click();
      await run.until('Undo puts it back', w, v => JSON.stringify(state.values) === v, before, 4000);
    });
  }
  await part('the layout is kept over a restart', async () => {
    const before = await layout();
    await run.restart();
    await run.until('the same layout', run.w, l => layout === l, before);
  });
  await part('back to Workbench', async () => {
    await run.w.locator('#menuButton').click();
    await run.w.locator('#menu button.lay', {hasText: /^Workbench/}).click();
    await run.until('Workbench', run.w, () => layout === 'workbench');
  });
  await part('every entry of the layout menu changes the layout', async () => {
    await run.w.locator('#menuButton').click();
    const classic = run.w.locator('#menu button.lay', {hasText: /^Classic(?!\+)/});
    if (!await classic.count()) { await run.press('Escape'); return; }
    await classic.click();
    await run.until('"Classic" (HX Edit\'s own window, which is not here) does something', run.w, () => layout !== 'workbench' ||
                    !document.getElementById('toast').hidden, undefined, 2500);
  });
}

async function x08(run, part) {
  const {w} = run;
  const box = () => w.evaluate(() => { const r = document.querySelector('#tool').getBoundingClientRect(); return [r.width, r.height].map(Math.round); });
  await part('a panel docks under the chain and another takes its place in front', async () => {
    await run.drawer(5);
    await run.until('Levels', w, () => /Levels/.test(document.querySelector('#tool h3, #tool').innerText));
    await run.drawer(4);
    await run.until('Floor look in front', w, () => /^Floor look/.test(document.querySelector('#tool').innerText.trim()));
  });
  await part('a panel goes to full view and back', async () => {
    const docked = await box();
    await w.locator('#tool button', {hasText: 'Full view'}).first().click();
    await w.locator('button:visible', {hasText: 'Back to the chain'}).waitFor();
    run.sure(docked[1] > 100, 'it was not docked');
    await w.locator('button:visible', {hasText: 'Show under the chain'}).click();
    await run.wait('docked again', async () => run.same(await box(), docked));
    await run.drawer(4, false);
  });
  await part('a drawer is resized by its grip', async () => {
    await run.drawer(0);
    const grip = w.locator('#dgrip');
    run.sure(await grip.isVisible(), 'the drawer has no grip');
    const width = () => w.evaluate(() => Math.round(document.querySelector('#drawer').getBoundingClientRect().width));
    const pull = async by => { const b = await grip.boundingBox(); await w.mouse.move(b.x + b.width / 2, b.y + 60); await w.mouse.down(); await w.mouse.move(b.x + b.width / 2 + by, b.y + 60, {steps: 6}); await w.mouse.up(); };
    const was = await width();
    await pull(60);
    await run.wait('wider', async () => await width() > was + 30);
    await pull(was - await width());
    await run.wait('as before', async () => Math.abs(await width() - was) < 6);
    await run.drawer(0, false);
  });
  await part('a panel pops out into its own window', async () => {
    // (TONE3000 is the one that pops out; its site needs a key, so the window itself is app/tests/tone.test.js's)
    await w.locator('#rail button', {hasText: 'TONE3000'}).click();
    const button = w.locator('#vhead button', {hasText: 'Pop out'});
    await run.wait('its "Pop out"', async () => await button.count() === 1);
    await w.locator('#vhead button', {hasText: 'Back to the chain'}).click();
    run.leave('the pop-out window is not driven here: no sign-in to TONE3000');
  });
}

module.exports = [
  ['S1-05', 'load a preset; follow the unit', s105], ['S1-06', 'unsaved mark; ask before leaving', s106],
  ['S1-08', 'select a block; follow the unit', s108], ['S1-09', 'knobs, switches, lists, tempo note', s109],
  ['S1-13', 'Focus Mode', s113], ['S1-14', 'Workbench rail, drawers, block controls', s114], ['S1-15', 'window size, place, dark title', s115],
  ['X-01', 'layouts and layout menu', x01], ['X-08', 'tool panels', x08],
];
