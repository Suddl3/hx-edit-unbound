// Stage 2: models, blocks, copy and paste, clearing, the NAM Full's rules, the DSP meter, keys.
'use strict';

const isAmp = b => /^HD2_(Amp|Preamp|Drive|Dist)/.test(b.model);
const model = (run, id) => run.w.evaluate(i => state.blocks.find(b => b.id === i && b.dsp === 0).model, id);
const category = (run, name) => run.w.locator('#insp button:has(> span.led)', {hasText: new RegExp('^' + name.replace(/[+/]/g, '\\$&') + '$')});

async function picker(run, block) {
  if (await run.w.locator('#insp .mc').count()) await run.press('Escape');
  await run.select(block);
  await run.w.locator('#insp .btn.pri', {hasText: 'Change model'}).click();
  await run.until('the models', run.w, () => document.querySelectorAll('#insp .mc[data-choice]').length > 0);
}
// A model of the list shown, one with room that is not the block's own, double-clicked; then Undo.
async function replaceAndUndo(run, block) {
  const before = await run.chain(), old = await model(run, block.id);
  await run.w.locator(`#insp .mc[data-choice^="m:"]:not(.full):not([data-choice="m:${old}"])`).first().dblclick();
  await run.until('another model in the chain', run.w, ([i, m]) => state.blocks.find(b => b.id === i && b.dsp === 0).model !== m, [block.id, old]);
  const now = await model(run, block.id);
  await run.undo();
  await run.chainIs('Undo puts the model back', before);
  return now;
}

async function s208(run, part) {
  const {w} = run;
  const amp = (await run.blocks()).find(b => isAmp(b) && b.dsp === 0);
  run.sure(amp, 'no amp or drive on path 1');
  await part('every category lists its models', async () => {
    await picker(run, amp);
    const names = (await w.locator('#insp button:has(> span.led):not(.remove)').allInnerTexts()).map(t => t.trim()).filter(t => !/NAM captures|^Favourites/.test(t));
    run.sure(names.length >= 17, 'only ' + names.join(', '));
    for (const name of names) {
      await category(run, name).click();
      await run.until('models of ' + name, w, () => document.querySelectorAll('#insp .mc[data-choice]').length > 0, undefined, 2000);
    }
  });
  await part('a model of the same category, one Undo', async () => { await picker(run, amp); await replaceAndUndo(run, amp); });
  await part('a model of another category', async () => {
    await picker(run, amp);
    await category(run, 'Distortion').click();
    await replaceAndUndo(run, amp);
  });
  await part('Amp+Cab: an amp with its cab', async () => {
    const before = await run.chain(), count = await run.count();
    const free = w.locator('#board .slot:not(.offered):not(.locked)').first();
    await free.click();
    await w.locator('#insp button:has(> span.led)', {hasText: 'Amp+Cab'}).click();
    await w.locator('#insp .mc[data-choice]:not(.full)').first().dblclick();
    await run.until('an amp with its cab', w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n + 1 && state.blocks.some(b => b.cab), count);
    await run.undo();
    await run.chainIs('Undo', before);
  });
  await part('the Guitar and Bass sides of the amps', async () => {
    await picker(run, amp);
    await category(run, 'Amp').click();
    const first = () => w.locator('#insp .mc[data-choice]').first().getAttribute('data-choice');
    const side = name => w.locator('#insp button', {hasText: new RegExp('^' + name + '\\s*\\d+$')});
    await side('Guitar').click();
    const guitar = await first();
    await side('Bass').click();
    await run.wait('bass models', async () => await first() !== guitar);
    await replaceAndUndo(run, amp);
  });
  await part('a NAM capture', async () => {
    await picker(run, amp);
    await w.locator('#insp button:has(> span.led)', {hasText: 'NAM captures'}).click();
    if (!await w.locator('#insp .mc[data-choice]').count()) run.leave('the Floor has no captures');
    run.leave('a capture is not put on a block here (NAM library rows are stage 4)');
  });
}

// An empty place of path 2's lane A (or any that is offered), clicked, and the first model with room double-clicked.
async function addAt(run, place) {
  await place.click();
  await run.until('the models for a new block', run.w, () => document.querySelectorAll('#insp .mc[data-choice]').length > 0);
  await run.w.locator('#insp .mc[data-choice^="m:"]:not(.full)').first().dblclick();
}

async function s209(run, part) {
  const {w} = run;
  await part('a block is added at an empty place, one Undo', async () => {
    const count = await run.count();
    await addAt(run, w.locator('#board .slot:not(.offered):not(.locked)').first());
    await run.until('one block more', w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n + 1, count);
    await run.undo();
    await run.chainIs('Undo takes it away', run.startChain);
  });
  await part('a block is inserted between two neighbouring blocks, one Undo', async () => {
    const plus = w.locator('#board .between'), count = await run.count();
    run.sure(await plus.count(), 'no two blocks of the chain touch: no "+" to click (load a preset that has two)');
    // (a lane with all 8 places taken: said, nothing asked; then one block is taken away for room)
    const full = await plus.first().evaluate(e => state.blocks.filter(x => x.id.startsWith('block') && x.dsp === +e.dataset.dsp && x.path === +e.dataset.lane).length === 8);
    if (full) {
      await plus.first().click();
      await run.until('refused with words', w, () => document.body.innerText.includes('The path is full'));
      await w.locator('#board .tile[data-id^=block]').last().click();
      await run.press('Delete');
      await run.until('room for one', w, n => state.blocks.filter(x => x.id.startsWith('block')).length === n - 1, count);
    }
    const before = await run.count();
    await addAt(run, plus.first());
    await run.until('one block more', w, n => state.blocks.filter(x => x.id.startsWith('block')).length === n + 1, before);
    await run.undo();
    await run.until('one Undo takes it away', w, n => state.blocks.filter(x => x.id.startsWith('block')).length === n, before);
    if (full) await run.undo();
    await run.chainIs('as before', run.startChain);
  });
}

async function s213(run, part) {
  const {w, s} = run, at = run.start;
  const list = async () => {
    await run.menu('presets');
    await run.until('the preset list', s, () => names && document.querySelectorAll('#grid div').length === 128);
  };
  const cell = n => s.locator(`#grid div[data-place="${n}"]`);
  const from = [0, 1, 2].filter(n => n !== at.number).slice(0, 2), to = at.number < 64 ? 100 : 10;
  const asked = async () => {
    await run.until('the question or why not', s, () => stage === 'asked' || document.getElementById('note').className === 'bad');
    return (await s.locator('main:not([hidden]), body').first().innerText()).replace(/\s+/g, ' ');
  };
  await part('several presets are copied and a paste names what it replaces', async () => {
    await list();
    await cell(from[0]).click();
    await cell(from[1]).click({modifiers: ['Shift']});
    await s.keyboard.press('Control+c');
    await cell(to).click();
    await s.keyboard.press('Control+v');
    const said = await asked();
    run.sure(/Paste 2 presets\?/.test(said), 'asked: ' + said.slice(0, 150));
    await s.locator('#no').click();
    await s.keyboard.press('Escape');
    await run.until('closed', s, () => !kind);
  });
  await part('a paste, confirmed, is stored and the list shows it', async () => {
    if (!run.STORE) run.leave('needs --store');
    await list();
    // (on the real Floor onto itself: the same preset is written, no place is lost; a made-up place otherwise)
    const source = from[0], target = run.FAKE ? to : source;
    await cell(source).click();
    await s.keyboard.press('Control+c');
    const name = await cell(source).locator('b').innerText();
    await cell(target).click();
    await s.keyboard.press('Control+v');
    await asked();
    await s.locator('#yes').click();
    await run.until('stored', s, ([n, t]) => stage === '' && document.querySelector(`#p${n} b`).textContent === t, [target, name]);
    await s.keyboard.press('Escape');
    await run.until('the drawer has it', w, ([n, t]) => state.presets[n] === t, [target, name]);
  });
  await part('the same list for another setlist', async () => {
    await list();
    await s.locator('#setlist').selectOption({index: at.setlist ? 0 : 1});
    await run.until('its names', s, () => document.querySelectorAll('#grid div').length === 128);
    await s.keyboard.press('Escape');
    await run.until('closed', s, () => !kind);
  });
  await part('paste before / paste after in the preset list', async () => {
    await list();
    const buttons = (await s.locator('button:visible').allInnerTexts()).join(', ');
    await s.keyboard.press('Escape');
    run.sure(/before/i.test(buttons) && /after/i.test(buttons), 'the list has only: ' + buttons.replace(/\s+/g, ' ') + ' (app/sheet.html)');
  });
  await part('Paste Before, confirmed or refused with its reason', async () => {
    // (it moves every preset behind: on the made-up Floor only; live/insert1.py is the Floor's)
    if (!run.STORE || !run.FAKE) run.leave('the made-up Floor with --store only');
    await list();
    await cell(from[0]).click();
    await s.keyboard.press('Control+c');
    const name = await cell(from[0]).locator('b').innerText();
    await cell(to).click();
    await s.locator('#pasteBefore').click();
    const said = await asked();
    if (/Paste 1 preset before/.test(said)) {
      await s.locator('#yes').click();
      await run.until('moved along', s, ([n, t]) => stage === '' && document.querySelector(`#p${n} b`).textContent === t, [to, name]);
    } else run.sure(/pushed off the end|is loaded now/.test(said), 'said: ' + said.slice(0, 200));
    await s.keyboard.press('Escape');
    await run.until('closed', s, () => !kind);
  });
}

async function s214(run, part) {
  const {w} = run;
  const fewer = async (n, what) => run.until(what, w, k => state.blocks.filter(b => b.id.startsWith('block')).length === k, n);
  const count = await run.count();
  const back = async () => { await run.undo(); await run.chainIs('Undo brings it back', run.startChain); };
  await part('Delete clears the block', async () => {
    await run.pick(isAmp, 'an amp or a drive'); await run.press('Delete'); await fewer(count - 1, 'one block less'); await back();
  });
  await part('Clear Block of the menu', async () => {
    await run.pick(isAmp, 'an amp or a drive'); await run.menu('clear'); await fewer(count - 1, 'one block less'); await back();
  });
  await part('Clear All Blocks, one Undo', async () => { await run.menu('clearAll'); await fewer(0, 'no block'); await back(); });
  await part('several blocks at once', async () => {
    const chosen = () => w.evaluate(() => document.querySelectorAll('#board .tile.chosen').length);
    const tiles = run.tiles(), steps = () => w.evaluate(() => state.undoAt), before = await steps();
    const two = async () => { await tiles.nth(0).click(); await tiles.nth(1).click({modifiers: ['Control']}); run.sure(await chosen() === 2, 'two are marked'); };
    await two();
    await run.press('Escape');
    run.sure(await chosen() === 0, 'Escape leaves one');
    await two();
    await run.press('Delete');
    await fewer(count - 2, 'two blocks less');
    run.sure(await steps() === before + 1, 'one step of Undo');
    await back();
  });
  await part('Select All and Clear Block, one Undo', async () => {
    await run.menu('selectAll');
    await run.until('all marked', w, () => document.querySelectorAll('#board .tile.chosen').length > 1);
    await run.menu('clear'); await fewer(0, 'no block'); await back();
  });
  await part('clear preset', async () => run.leave('the menu has none; HX Edit\'s Clear does nothing on a preset (PROTOCOL.md)'));
}

// (preset 2/21 of the backups the made-up Floor is made from has a NAM Full; on a real Floor the loaded preset is taken)
const WITH_FULL = {setlist: 2, number: 21};
async function goTo(run, setlist, number) {
  await run.drawer(0);
  await run.w.locator('#drawer select.slpick').selectOption(String(setlist));
  const row = run.w.locator('#drawer .prow').nth(number);
  await run.until('the names of that setlist', run.w, n => document.querySelectorAll('#drawer .prow').length > n, number);
  await row.click();
  await run.until('that preset', run.w, ([s, n]) => state.preset.setlist === s && state.preset.number === n && state.blocks.length,
                  [setlist, number]);
  await run.drawer(0, false);
}

async function s218(run, part) {
  const {w} = run;
  const full = () => w.evaluate(() => state.blocks.some(b => /NAMA2Full|NAMEngine/.test(b.model)));
  let went = false;
  try {
    if (!await full() && run.FAKE) { went = true; await goTo(run, WITH_FULL.setlist, WITH_FULL.number); }
    const skip = async () => { if (!await full()) run.leave('this preset has no NAM Full block: load one that has, and give --only=S2-18'); };
    await part('with a NAM Full on path 1, path 2 offers no place', async () => {
      await skip();
      run.sure(await w.locator('#board .slot.locked').count() > 0, 'no place of path 2 is locked');
      run.sure(!await w.locator('#board .slot:not(.locked)[data-dsp="1"]').count(), 'path 2 still offers a place');
    });
    // (a refused gesture leaves no sign of its own: the next one that does show says it has been dealt with)
    const theFull = async () => (await run.blocks()).find(b => b.model === 'HD2_AmpNAMA2Full');
    await part('the engine is not removed by Delete, and the NAM Full is not copied', async () => {
      await skip();
      const before = await run.chain();
      const engine = (await run.blocks()).find(b => b.model === 'HD2_AmpNAMEngine');
      run.sure(engine && engine.dsp === 1, 'no engine on path 2');
      await run.select(engine); await run.press('Delete');
      await run.select(await theFull());
      await run.menu('copy');
      await run.until('said', w, () => /cannot be copied/.test(document.body.innerText));
      await run.chainIs('the chain as it was', before);
    });
    await part('a block of path 1 dragged to path 2 stays where it was', async () => {
      await skip();
      const before = await run.chain();
      const block = (await run.blocks()).find(b => b.dsp === 0 && b.model !== 'HD2_AmpNAMA2Full');
      run.sure(block, 'no other block on path 1');
      const drag = async place => {
        const from = await run.tile(block.id).boundingBox(), to = await w.locator(place).first().boundingBox();
        await w.mouse.move(from.x + from.width / 2, from.y + from.height / 2); await w.mouse.down();
        await w.mouse.move(to.x + to.width / 2, to.y + to.height / 2, {steps: 8}); await w.mouse.up();
      };
      await drag('#board .slot.locked');
      // (the same gesture to a free place of path 1 does move it: so it is a drag, and the one before has been dealt with)
      await drag('#board .slot:not(.locked):not(.offered)[data-dsp="0"]');
      await run.wait('moved on path 1', async () => !run.same(await run.chain(), before));
      await run.undo();
      await run.chainIs('one Undo and the chain is as before the two drags', before);
    });
    await part('the NAM Full among several takes its engine with it, and one Undo brings both', async () => {
      await skip();
      const before = await run.chain(), other = (await run.blocks()).find(b => b.dsp === 0 && b.model !== 'HD2_AmpNAMA2Full');
      run.sure(other, 'no other block on path 1');
      await run.tile(other.id).click();
      await run.tile((await theFull()).id).click({modifiers: ['Control']});
      await run.press('Delete');
      await run.until('all three gone', w, n => state.blocks.filter(b => /^block/.test(b.id)).length === n && !state.blocks.some(b => /NAMA2Full|NAMEngine/.test(b.model)),
                      (await run.blocks()).length - 3);
      await run.undo();
      await run.chainIs('one Undo and the chain is as before', before);
    });
    await part('every other change (model, add, paste, a NAM Full added beside path 2\'s blocks)', async () =>
      run.leave('only a loaded NAM Full preset is tried here (the made-up Floor has no Full capture to add one); the changes are tests/test_full_guard.py\'s'));
  } finally {
    if (went) await goTo(run, run.start.setlist, run.start.number);
  }
}

async function x04(run, part) {
  const {w} = run;
  const amp = (await run.blocks()).find(b => isAmp(b) && b.dsp === 0);
  run.sure(amp, 'no amp or drive on path 1');
  const meter = () => w.evaluate(() => (document.body.innerText.match(/DSP 1\s*·?\s*(\d+)\s*%/) || [])[1]);
  await part('the meter is shown and follows a change', async () => {
    const before = await meter();
    run.sure(before !== undefined, 'no "DSP 1 n%" on the ' + await w.evaluate(() => layout) + ' layout with nothing open');
    await run.select(amp); await run.press('Delete');
    await run.wait('the meter moves', async () => await meter() !== before);
    await run.undo();
    await run.wait('and back', async () => await meter() === before);
  });
  await part('the list says what room there is', async () => {
    await picker(run, amp);
    await category(run, 'Amp').click();
    await run.until('room', w, () => /Room on DSP 1[^%]*\d+%/.test(document.querySelector('#insp').innerText));
  });
  await part('a block that does not fit is refused', async () => {
    await picker(run, amp);
    await category(run, 'Amp').click();
    const big = w.locator('#insp .mc.full').first();
    if (!await big.count()) run.leave('every amp fits on this preset\'s path: load a fuller one');
    const before = await run.chain();
    const why = await big.getAttribute('title');
    run.sure(/not enough room/.test(why), 'it does not say why: ' + why.split('\n')[0]);
    await big.dblclick();
    const end = Date.now() + 700;                       // (nothing is to happen: time for it to happen)
    await run.wait('a moment', async () => Date.now() > end);
    run.sure(run.same(await run.chain(), before), 'the chain changed');
  });
}

async function x07(run, part) {
  const {w, s} = run;
  const blocks = async (n, what) => run.until(what, w, k => state.blocks.filter(b => b.id.startsWith('block')).length === k, n);
  const count = await run.count();
  const amp = () => run.pick(isAmp, 'an amp or a drive');
  const changed = () => run.chainIs('as at the start', run.startChain);
  await part('Delete, Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z', async () => {
    await amp(); await run.press('Delete'); await blocks(count - 1, 'Delete');
    for (const redo of ['Control+y', 'Control+Shift+Z']) {
      await run.undoKey('Control+z'); await changed();
      await run.undoKey(redo, 'redo'); await blocks(count - 1, redo);
    }
    await run.undoKey('Control+z'); await changed();
  });
  await part('Ctrl+X, Ctrl+C, Ctrl+V', async () => {
    await amp(); await run.press('Control+x'); await blocks(count - 1, 'Ctrl+X');
    await run.undoKey('Control+z'); await changed();
    // (a cheap block over another: an amp's copy would not fit everywhere)
    const [, old, other] = (await run.blocks()).filter(b => b.dsp === 0);
    await run.select(old);
    await run.press('Control+c');
    await run.select(other);
    await run.press('Control+v');
    await run.until('Ctrl+V onto another block', w, ([i, m]) => state.blocks.find(b => b.id === i && b.dsp === 0).model === m, [other.id, old.model]);
    await run.undoKey('Control+z'); await changed();
  });
  await part('Ctrl+V at a clicked empty place pastes there', async () => {
    await amp(); await run.press('Control+c');
    await w.locator('#board .slot:not(.offered):not(.locked)').first().click();
    await run.until('the place is picked', w, () => !!document.querySelector('#board .slot.picking'));
    await run.press('Control+v');
    await run.until('a block more', w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n + 1, count, 3000)
      .catch(() => { throw Error('nothing is pasted: the empty place is the page\'s own pick, the host still has the block before selected'); });
    await run.undoKey('Control+z'); await changed();
  });
  await part('Ctrl+1 to Ctrl+8 pick a snapshot', async () => {
    const first = (await run.view()).snapshot;
    for (const n of [2, 8, first + 1]) {
      await run.press('Control+' + n);
      await run.until('snapshot ' + n, w, k => state.snapshot === k, n - 1);
    }
  });
  await part('Ctrl+Shift+C, Ctrl+Shift+V copy and paste a snapshot', async () => {
    const first = (await run.view()).snapshot;
    await run.press('Control+Shift+C');
    await run.press('Control+' + (first === 1 ? 3 : 2));
    await run.until('another snapshot', w, k => state.snapshot !== k, first);
    const at = await w.evaluate(() => state.undoAt);
    await run.press('Control+Shift+V');
    await run.until('pasted (an Undo step)', w, a => state.undoAt !== a, at);
  });
  await part('F2 and Ctrl+R name the preset, Escape ends it', async () => {
    await amp();
    for (const key of ['F2', 'Control+r']) {
      await run.press(key);
      await run.until(key + ' opens the name box', w, () => !!document.querySelector('.namebox input'));
      await run.press('Escape');
      await run.until('gone', w, () => !document.querySelector('.namebox input'));
    }
  });
  await part('Enter replaces with what is lined up, Escape closes the list', async () => {
    const block = await amp(), before = await run.chain(), old = block.model;
    await picker(run, block);
    await w.locator(`#insp .mc[data-choice^="m:"]:not(.full):not([data-choice="m:${old}"])`).first().click();
    await run.press('Enter');
    await run.until('replaced', w, ([i, m]) => state.blocks.find(b => b.id === i && b.dsp === 0).model !== m, [block.id, old]);
    await run.undoKey('Control+z'); await run.chainIs('back', before);
    await picker(run, block);
    await run.press('Escape');
    await run.until('closed', w, () => !document.querySelector('#insp .mc'));
  });
  for (const [key, kindOf] of [['Control+Shift+L', 'presets'], ['Control+Shift+S', 'saveAs']]) {
    await part(key + ' opens ' + kindOf, async () => {
      await run.press(key);
      await run.until('it is open', s, k => kind === k, kindOf);
      await s.keyboard.press('Escape');
      await run.until('closed', s, () => !kind);
    });
  }
  for (const [key, letter, words] of [['Control+Shift+M', 'M', 'Command'], ['Control+Shift+G', 'G', 'Global EQ']]) {
    await part(key + ' opens ' + words, async () => {
      await run.windowKey(letter, ['control', 'shift']);
      const page = await run.page('command.html');
      await run.until(words, page, t => document.readyState === 'complete' && document.body.innerText.includes(t), words);     // (its script has run)
      await run.until('it is in front', w, () => visible === false);
      await page.keyboard.press('Escape');
      await run.until('the Workbench again', w, () => visible === true, undefined, 3000);
    });
  }
  await part('Ctrl+I and Ctrl+E ask for a file', async () => {
    await run.app.evaluate(({app}) => { app.files = 0; for (const name of ['showOpenDialog', 'showSaveDialog']) app.dialogs[name] = async () => { app.files++; return {canceled: true, filePaths: []}; }; });
    for (const [n, key] of ['Control+i', 'Control+e'].entries()) {
      await run.press(key);
      await run.wait(key, () => run.app.evaluate(({app}, k) => app.files >= k, n + 1), 4000);
    }
  });
  await part('F1 shows the help', async () => {
    await run.app.evaluate(({app}) => { app.answer = 0; });      // (Close, not HX Edit's guide)
    await run.windowKey('F1');
    await run.wait('the help', () => run.app.evaluate(({app}) => app.asked.some(a => /How the editor works/.test(a))), 3000);
    await run.app.evaluate(({app}) => { app.answer = 1; });
  });
  await part('Ctrl+S saves the preset', async () => {
    if (!run.STORE || !run.FAKE) run.leave('needs --store and the made-up Floor: the steps before changed the player\'s preset');
    await amp();
    const power = w.locator('#insp .btn.power'), was = await power.getAttribute('aria-pressed');
    const shows = v => run.until('the bypass', w, x => document.querySelector('#insp .btn.power').getAttribute('aria-pressed') === x, v);
    await power.click(); await shows(String(was !== 'true'));
    await power.click(); await shows(was);            // (twice: what is saved is what was stored)
    await run.until('changed', w, () => !document.getElementById('edited').hidden);
    await run.press('Control+s');
    await run.until('saved', w, () => document.getElementById('edited').hidden && state.changed === false);
  });
  await part('F11 full screen', async () => run.leave('it would bring the test window onto the screen'));
  await part('Ctrl+Q closes the editor', async () => {
    const closed = new Promise(done => run.app.once('close', done));
    await run.app.evaluate(({app}) => { app.answer = 0; });
    await run.windowKey('Q', ['control']).catch(() => {});
    await Promise.race([closed, new Promise((_, no) => setTimeout(() => no(Error('the window stays')), 6000))]);
    run.app = null;
    await run.launch();
  });
}

module.exports = [
  ['S2-08', 'change model (categories, Amp+Cab, Guitar/Bass)', s208], ['S2-09', 'add a block; insert between two', s209],
  ['S2-13', 'copy and paste of presets', s213], ['S2-14', 'clear block(s), all blocks, preset', s214],
  ['S2-18', 'NAM Full rules', s218], ['X-04', 'DSP meter; a block that does not fit', x04], ['X-07', 'keyboard shortcuts', x07],
];
