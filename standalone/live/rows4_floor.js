// Captures and IRs on the Floor. Only with --store, only captures the check made, each sent to a number that was free and
// taken off again; blocks added to the preset are never saved (the runner loads the preset again after each row).
'use strict';
const path = require('path'), fs = require('fs');
const lib = require('./rows4_rig.js');

const detail = run => run.w.locator('#vbody aside.cd');
const panel = run => run.w.locator('#insp aside.capt');
const toChain = async run => {
  const back = run.w.locator('#vhead button', {hasText: 'Back to the chain'});
  if (await back.count() && await back.isVisible()) await back.click();
};

async function pickCard(run, name) {
  await lib.ownLibrary(run);
  await lib.card(run, name).click();
  await run.until('its details', run.w, n => document.querySelector('#vbody aside.cd h3')?.textContent.startsWith(n), name);
}

// Which stored presets play a number: {state, presets}, the question the page's own "replace" box asks (it only reads).
const playedBy = (run, number) => run.w.evaluate(num => new Promise((done, no) => {
  const hear = event => {
    const message = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
    if (message.type !== 'session' || message.kind !== 'ampUsers' || message.data.num !== num) return;
    window.chrome.webview.removeEventListener('message', hear);
    done(message.data);
  };
  window.chrome.webview.addEventListener('message', hear);
  ask('library', {do: 'ampUsers', value: {num}});
  setTimeout(() => no(Error('nothing said of who plays ' + num)), 150000);  // (a Floor's 1024 presets are read first: 80 s)
}), number);

// In the send window: a number that is free and surely stays the check's own. -> the number, chosen there.
async function freeNumber(run, box) {
  // A free number can still be played by a stored preset, which would then play the check's capture, and the capture could
  // not be taken off again: the highest free number that no preset plays.
  await box.locator('.numrow .numpick').click();
  const options = run.w.locator('.numlist [role=option]');
  await run.wait('the numbers', () => options.count());
  const free = (await options.allInnerTexts()).map(t => t.match(/^\s*(\d+)[\s\S]*free/i)).filter(Boolean).map(m => +m[1]).reverse();
  let number;
  for (const n of free.slice(0, 12)) {
    const who = await playedBy(run, n);
    if (who.state === 'known' && !who.presets.length) { number = n; break; }
  }
  if (number === undefined) {
    await run.press('Escape');
    await box.locator('button', {hasText: 'Cancel'}).click();
    run.leave('no free number that is surely played by no preset: nothing is sent');
  }
  await options.filter({hasText: new RegExp('^\\s*' + number + '(?!\\d)')}).first().click();
  await run.until('that number chosen', run.w, n => +document.querySelector('.modal .numrow .numpick b')?.textContent === n, number);
  return number;
}

// A capture of the check's own to a free number of the Floor's store. -> the number. Noted in `sent` to be taken off.
async function send(run, sent, name) {
  if (!run.STORE) run.leave('writes to the Floor\'s storage: give --store');
  await pickCard(run, name);
  if (!run.sent?.has(name) && await detail(run).locator('button', {hasText: 'Take off the Floor'}).count()) {
    await takeOff(run, name);                             // (the check's own, left there by a run that was cut off)
    await pickCard(run, name);
  }
  const ask = detail(run).locator('button', {hasText: 'Send to a number'});
  try { await run.wait('it can be sent', async () => await ask.count() && ask.isEnabled()); }
  catch (e) {                                             // (what the page shows instead)
    throw Error(e.message + ' | ' + (await detail(run).innerText()).replace(/\s+/g, ' ').slice(0, 300) + ' | ' +
                await run.w.evaluate(() => JSON.stringify([lib.floorStore, lib.amps && {...lib.amps, rows: undefined}, (lib.storeSlots || {}).state]).slice(0, 300)));
  }
  await ask.click();
  const box = run.w.locator('.modal .ampsend');
  await run.until('the number asked about', run.w, () => !!document.querySelector('.modal .ampsend .numrow .q'));
  const number = await freeNumber(run, box);
  sent.push(name);
  (run.sent ||= new Map()).set(name, number);           // (until it is seen off: the runner sweeps what is left)
  await box.locator('.sf button.pri').click();
  await run.wait('sent, and said so', async () => await box.locator('.sf button', {hasText: 'Done'}).count(), 150000);
  await box.locator('.sf button', {hasText: 'Done'}).click();
  return number;
}

async function takeOff(run, name) {
  await toChain(run);
  await pickCard(run, name);
  const off = detail(run).locator('button', {hasText: 'Take off the Floor'});
  const gone = () => detail(run).locator('button', {hasText: 'Send to a number'}).count();
  if (!await off.count()) {                               // (never arrived, or off already: seen, not assumed)
    await run.wait('it is not on the Floor', gone);
    run.sent?.delete(name);
    return;
  }
  await off.click();
  const yes = run.w.locator('.modal button', {hasText: /^Take off/});
  await run.wait('asked, or off', async () => await yes.count() || gone(), 60000);
  if (await yes.count()) await yes.click();
  try { await run.wait('it is off the Floor', gone, 150000); }
  catch (e) {                                             // (the page says why: a preset that plays the number)
    throw Error(e.message + ' | ' + await run.w.evaluate(() => document.getElementById('toast')?.innerText || ''));
  }
  if (await run.w.locator('.modal').count()) await run.w.locator('.modal button').last().click();
  run.sent?.delete(name);
}

// The runner's last word: whatever is still noted as sent comes off, on the preset as stored.
async function sweep(run) {
  if (!run.sent?.size) return;
  await run.tidy();
  await toChain(run);
  await run.home();
  for (const name of [...run.sent.keys()]) await takeOff(run, name);
  await lib.library(run);
  run.sure(await lib.counted(run, 'On the Floor') === 0, 'the library still shows captures on the Floor');
  await toChain(run);
}

async function takeAllOff(run, part, sent) {
  // (the unsaved preset still plays them, which the program refuses to take away: loaded as stored first)
  if (sent.length) await part('the preset loaded as stored again', async () => { await toChain(run); await run.home(); }, 20000);
  for (const name of sent) await part(`${name} taken off the Floor again`, async () => {
    await run.tidy();
    await takeOff(run, name);
    await toChain(run);
  }, 25000);
}

// ---- dragging from a drawer onto the chain
async function dragOnto(run, row, target) {
  const a = await row.boundingBox(), b = await target.boundingBox(), {mouse} = run.w;
  await mouse.move(a.x + 20, a.y + a.height / 2);
  await mouse.down();
  await mouse.move(a.x + 60, a.y + a.height / 2, {steps: 3});
  await mouse.move(b.x + b.width / 2, b.y + b.height / 2, {steps: 8});
  await mouse.up();
}
// (a slot of a real Floor can hold a capture, listed among the IRs: the first row there is one)
const irRow = run => run.w.locator('#drawer .caprow').filter({hasNotText: /NAM/}).first();
const emptySpot = run => run.w.locator('#board .slot.spot:not(.locked):not(.off-path)[data-dsp="1"]').first();
const namBlocks = run => run.w.evaluate(() => state.blocks.filter(b => /NAM/.test(b.model)).map(b => ({id: b.id, dsp: b.dsp, model: b.model, slot: b.slot})));
const captureRow = (run, name) => run.w.locator('#drawer .caprow').filter({has: run.w.locator(`b:has-text("${name}")`)});
const playsNumber = (run, block, number) => run.until(`the block plays number ${number}`, run.w, ([b, n]) =>
  state.blocks.some(x => x.dsp === b.dsp && x.id === b.id && x.slot === n), [block, number]);

// A NAM block made by dragging `name` onto an empty place of path 2.
async function dragNew(run, name, number) {
  await toChain(run);
  await run.drawer(lib.RAIL.captures);
  const before = (await namBlocks(run)).map(b => b.dsp + b.id);
  await run.wait('it is in the drawer', () => captureRow(run, name).count());
  await dragOnto(run, captureRow(run, name), emptySpot(run));
  const block = await run.wait('a NAM block with it', async () => (await namBlocks(run)).find(b => !before.includes(b.dsp + b.id) && b.slot === number));
  await run.select(block);
  await run.wait('its panel names it', async () => (await panel(run).innerText()).includes(name));
  return block;
}

async function s403(run, part) {
  const {w} = run, sent = [];
  let clean, crunch, block;
  await part('two of its own captures sent to the Floor', async () => {
    clean = await send(run, sent, 'Made Clean');
    crunch = await send(run, sent, 'Made Crunch');
    run.sure(clean !== crunch, 'both at number ' + clean);
  }, 40000);
  if (crunch !== undefined) {
    await part('a capture dragged onto an empty place makes its NAM block', async () => { block = await dragNew(run, 'Made Clean', clean); });
    await part('a click in the drawer puts another on the selected block', async () => {
      await captureRow(run, 'Made Crunch').click();
      await playsNumber(run, block, crunch);
      await run.wait('its panel follows', async () => (await panel(run).innerText()).includes('Made Crunch'));
    });
    await part('Undo takes it back', async () => { await run.undo(); await playsNumber(run, block, clean); });
    await part('a capture dragged onto the NAM block changes it', async () => {
      await dragOnto(run, captureRow(run, 'Made Crunch'), run.tile(block.id, block.dsp));
      await playsNumber(run, block, crunch);
    });
    await part('the picker\'s "NAM captures" puts one on', async () => {
      await run.select(block);
      await panel(run).locator('button', {hasText: 'Change amp'}).click();
      await w.locator('#insp').getByText('Made Clean', {exact: true}).last().dblclick();
      await playsNumber(run, block, clean);
    });
  }
  await takeAllOff(run, part, sent);
}

async function s406(run, part) {
  const {w} = run, sent = [];
  const numbers = {};
  await part('an amp and a pedal sent, each to a number of its own', async () => {
    for (const name of ['Made Clean', 'Made Drive']) numbers[name] = await send(run, sent, name);
  }, 40000);
  await part('"Floor slots" lists both with their numbers', async () => {
    await lib.library(run);
    await w.locator('#vbody .libtabs button', {hasText: 'Floor slots'}).click();
    for (const [name, number] of Object.entries(numbers))
      await run.until(`${name} at ${number}`, w, ([n, at]) => [...document.querySelectorAll('#vbody .fs .rows .r')]
        .some(r => r.querySelector('.no')?.textContent === String(at) && r.textContent.includes(n)), [name, number]);
  });
  if (run.FAKE) await part('a send that waits is taken back', async () => {
    const id = name => w.evaluate(n => lib.rows.find(r => r.name === n).id, name), [first, second] = [await id('Made Crunch'), await id('Made Bass')];
    await w.locator('#vbody .libtabs button', {hasText: 'Captures'}).click();
    await run.foot('slow', [3]);
    sent.push('Made Crunch');
    (run.sent ||= new Map()).set('Made Crunch', 0);
    await w.evaluate(ids => ids.forEach((id, n) => ask('library', {do: 'ampSend', id, value: {num: 60 + n, variants: ['original'], replace: false}})), [first, second]);
    await lib.card(run, 'Made Bass').click();
    await detail(run).getByText('Goes to number 61').first().waitFor();
    run.sure(!await detail(run).locator('button', {hasText: 'Take off the Floor'}).count(), 'it is offered to be taken off already');
    await detail(run).locator('button', {hasText: 'Take it back'}).click();
    await run.until('it is not to go anywhere', w, id => lib.amps.rows[id].num === null, second);
    await run.until('the first has arrived', w, id => lib.amps.rows[id].versions.original.state === 'floor', first);
    await run.foot('slow', [0]);
    run.sure(await w.evaluate(id => lib.amps.rows[id].num === null, second), 'it was sent all the same');
  }, 30000);
  await takeAllOff(run, part, sent);
}

async function s407(run, part) {
  const {w} = run, sent = [];
  let number;
  await part('a capture of its own on the Floor', async () => { number = await send(run, sent, 'Made Clean'); }, 40000);
  if (number !== undefined) {
    await part('"Read the Floor\'s store" lists it, and its row says where it is', async () => {
      await lib.library(run);
      await w.locator('#vbody .libtabs button', {hasText: 'Floor slots'}).click();
      await w.locator('#vbody .fs button', {hasText: 'Read the Floor'}).click();
      const row = w.locator('#vbody .fs .rows .r').filter({hasText: 'Made Clean'});
      await row.first().click();
      await run.until('its facts', w, n => document.querySelector('#vbody .fs aside.side')?.innerText.includes('Number ' + n), number);
      await w.locator('#vbody .libtabs button', {hasText: 'Captures'}).click();
    });
  }
  await takeAllOff(run, part, sent);
  await part('the menu\'s "Check Floor slots" is there and can be chosen', async () => {
    await run.w.locator('#menuButton').click();
    await run.w.locator('#menu button', {hasText: 'Check Floor slots'}).click();
    await run.until('the menu closed', run.w, () => document.getElementById('menu').hidden);
  });
}

async function s409(run, part) {
  await part('a capture\'s versions listed, the one it came as marked', async () => {
    await pickCard(run, 'Made Clean');
    const text = await detail(run).innerText();
    for (const words of ['A2 Lite', 'Lite 16', 'Lite 14', 'Versions']) run.sure(text.toLowerCase().includes(words.toLowerCase()), 'no ' + words);
  });
}

async function s412(run, part) {
  const {w} = run, sent = [];
  let clean, crunch, block;
  await part('two captures on the Floor and a NAM block', async () => {
    clean = await send(run, sent, 'Made Clean');
    crunch = await send(run, sent, 'Made Crunch');
    block = await dragNew(run, 'Made Clean', clean);
  }, 40000);
  if (block) await part('in the smallest window every button of a capture can be pressed', () => run.smallest(), 20000);
  if (block) await part('"Amp per snapshot" turned on lists the amp of each snapshot', async () => {
    await run.tab('Snapshot values');
    const on = w.locator('#insp section.sa button', {hasText: 'Amp per snapshot'});
    await run.wait('the switch', () => on.count());
    await on.click();
    await run.until('a line for each snapshot', w, () => (document.querySelector('#insp section.sa')?.innerText.match(/Made Clean/g) || []).length >= 4);
  });
  if (block) await part('another amp on snapshot 2, followed at a change of snapshot', async () => {
    const snapshot = async n => {
      await w.locator('#snaps > button').nth(n).click();
      await run.until('snapshot ' + (n + 1), w, at => state.snapshot === at, n);
    };
    await snapshot(1);
    await run.select(block);                             // (a snapshot's change can pick another block)
    await run.drawer(lib.RAIL.captures);
    await captureRow(run, 'Made Crunch').click();
    await playsNumber(run, block, crunch);
    await snapshot(0);
    await playsNumber(run, block, clean);
    await snapshot(1);
    await playsNumber(run, block, crunch);
    await snapshot(0);
  });
  await takeAllOff(run, part, sent);
}

async function s418(run, part) {
  const {w} = run;
  await part('an IR dragged onto an empty place makes an IR block that says its IR by name', async () => {
    await run.drawer(lib.RAIL.irs);
    const row = irRow(run), name = await row.locator('b').innerText();
    const before = await run.count();
    await dragOnto(run, row, emptySpot(run));
    await run.wait('one more block', async () => await run.count() === before + 1);
    const block = await run.wait('the IR block', async () => (await run.blocks()).find(b => /ImpulseResponse/.test(b.model) && b.dsp === 1));
    await run.select(block);
    await run.wait('it names ' + name, async () => (await w.locator('#insp').innerText()).includes(name));
    await run.undo();
    await run.wait('gone again', async () => await run.count() === before);
  });
  await part('only filled or used IR dots shown', async () => {
    run.leave('the dots are HX Edit\'s own IR list and the slot map of a Floor without a store: neither is in this window');
  });
}

// "Favourites and IR Names": the list on the Command Center's page, shown by the menu; back to the Workbench after.
async function favPage(run) {
  await run.menu('favourites');
  const page = await run.page('command.html');
  await run.until('the list', page, () => !!document.querySelector('.favRow') || [...document.querySelectorAll('button')].some(b => /Import/.test(b.textContent)));
  return page;
}
const toWorkbench = run => run.menu('workbench');

async function s423(run, part) {
  if (!run.FAKE) return part('rename an IR', async () => run.leave('it would rename one of the owner\'s IRs'));
  if (!run.STORE) return part('rename an IR', async () => run.leave('writes to the Floor\'s storage: give --store'));
  const names = () => run.w.locator('#drawer .caprow b').allInnerTexts();
  await part('an IR renamed by "Favourites and IR Names", the drawer follows, and renamed back', async () => {
    await run.drawer(lib.RAIL.irs);
    const was = (await names())[0];
    const rename = async (from, to) => {
      const page = await favPage(run);
      await page.locator('.favRow[id^=ir]').filter({hasText: from}).first().click();
      await page.locator('#irRename').click();
      await page.locator('input:visible').first().fill(to);
      await page.locator('button', {hasText: /^Rename$/}).last().click();
      await toWorkbench(run);
      await run.drawer(lib.RAIL.irs);
      await run.wait(`the drawer says ${to}`, async () => (await names()).includes(to));
    };
    await rename(was, 'Made Room');
    await rename('Made Room', was);
  });
  await part('an IR moved to an empty slot, changed places with another, and moved back', async () => {
    const page = await favPage(run);
    const slots = () => page.locator('.favRow[id^=ir]').evaluateAll(all => all.map(e => [Number(e.id.slice(2)), e.querySelector('b').textContent]));
    const was = await slots(), [first, second] = was;
    if (!second) { await toWorkbench(run); run.leave('one IR only'); }
    const free = [...Array(127).keys()].map(n => n + 1).filter(n => !was.some(([slot]) => slot === n)).pop();
    const move = async (from, to, wanted) => {
      await page.locator('#ir' + from).click();
      await page.locator('#irMove').click();
      await page.locator('#favName').fill(String(to));
      await page.locator('#favYes').click();
      await run.wait(`slot ${from} to ${to}`, async () => JSON.stringify(await slots()) === JSON.stringify(wanted.sort((a, b) => a[0] - b[0])));
    };
    const rest = was.slice(2);
    await move(first[0], free, [second, ...rest, [free, first[1]]]);
    await move(free, first[0], [...was]);
    await move(first[0], second[0], [[first[0], second[1]], [second[0], first[1]], ...rest]);
    await move(second[0], first[0], [...was]);
    await toWorkbench(run);
  }, 30000);
}

async function s426(run, part) {
  const file = path.join(run.OUT, 'favourites.json');
  let page, had;
  const entries = () => page.locator('button.favRow').count();
  const button = words => page.locator('button', {hasText: words}).last();
  const mine = () => page.locator('button.favRow', {hasText: 'Made Fav'});
  const saves = to => run.app.evaluate(({app}, p) => { app.savePath = p; app.dialogs.showOpenDialog = async () => ({canceled: false, filePaths: [p]}); }, to);
  if (!run.FAKE) return part('export and import', async () => run.leave('they write out, and add to, the owner\'s favourites'));
  if (!run.STORE) return part('a favourite of its own', async () => run.leave('writes to the Floor\'s storage: give --store'));
  await part('the picked block saved as a favourite', async () => {
    await run.pick(b => /^HD2_Amp/.test(b.model), 'an amp');
    page = await favPage(run);
    had = await entries();
    await button('Save block').click();
    await page.locator('input:visible').first().fill('Made Fav');
    await button(/^Save$/).click();
    await run.wait('it is listed', async () => await entries() === had + 1);
  });
  await part('the favourites exported to a file', async () => {
    fs.rmSync(file, {force: true});
    await saves(file);
    await page.locator('#favExportAll').click();
    await run.wait('the file, with it', async () => fs.existsSync(file) && fs.readFileSync(file, 'utf8').includes('Made Fav'));
  });
  await part('deleted here, and imported back from the file', async () => {
    await mine().click();
    await button('Delete').click();
    await button(/^Delete$/).click();
    await run.wait('gone', async () => !await mine().count());
    await saves(file);
    await page.locator('#favImport').click();
    await run.wait('back', () => mine().count());
  });
  await part('its own favourite deleted again', async () => {
    while (await mine().count()) {
      const count = await mine().count();
      await mine().first().click();
      await button('Delete').click();
      await button(/^Delete$/).click();
      await run.wait('one gone', async () => await mine().count() < count);
    }
    await toWorkbench(run);
  });
}

async function s429(run, part) {
  const {w} = run;
  await part('the "+" between blocks is hidden while dragging', async () => {
    await run.drawer(lib.RAIL.irs);
    const row = irRow(run), a = await row.boundingBox(), {mouse} = w;
    await mouse.move(a.x + 20, a.y + a.height / 2);
    await mouse.down();
    await mouse.move(a.x + 80, a.y + a.height / 2, {steps: 4});
    await run.until('dragging', w, () => document.getElementById('board').classList.contains('dragging') &&
                    [...document.querySelectorAll('#board .between:not(.off-path)')].every(b => b.getClientRects().length));
    await mouse.move(a.x + 20, a.y + a.height / 2, {steps: 4});           // (let go over the drawer: nothing)
    await mouse.up();
    await run.until('not dragging', w, () => !document.getElementById('board').classList.contains('dragging'));
  });
  await part('an IR dragged onto an IR block changes its IR', async () => {
    await run.drawer(lib.RAIL.irs);
    if (await w.locator('#drawer .caprow').count() < 2) run.leave('the Floor has one IR: nothing to change to');
    const rows = w.locator('#drawer .caprow'), second = await rows.nth(1).locator('b').innerText();
    await dragOnto(run, rows.first(), emptySpot(run));
    const block = await run.wait('the IR block', async () => (await run.blocks()).find(b => /ImpulseResponse/.test(b.model) && b.dsp === 1));
    await dragOnto(run, rows.nth(1), run.tile(block.id, block.dsp));
    await run.select(block);
    await run.wait('it names ' + second, async () => (await w.locator('#insp').innerText()).includes(second));
  });
  await part('an IR dropped between two blocks: the others make room, and one Undo takes it back', async () => {
    await run.home();
    // (a path holds two IRs or cabs, a dual cab is two: those of path 1 are taken out, which makes a free place as well)
    for (;;) {
      const cab = await w.evaluate(() => state.blocks.find(b => b.dsp === 0 && /^block/.test(b.id) && /ImpulseResponse|_Cab/.test(b.model))?.id);
      if (!cab) break;
      const n = await run.count();
      await w.locator(`#board .tile[data-dsp="0"][data-id="${cab}"]`).click();
      await run.press('Delete');
      await run.wait('the cab taken out', async () => await run.count() === n - 1);
    }
    const spot = await w.evaluate(() => {
      for (const plus of document.querySelectorAll('#board .between[data-dsp="0"]')) {
        const lane = +plus.dataset.lane;
        if (state.blocks.filter(b => b.dsp === 0 && b.path === lane && /^block/.test(b.id)).length < 8) return {dsp: 0, lane, place: +plus.dataset.place};
      }
      return null;
    });
    if (!spot) run.leave('path 1 of this preset has no two neighbours and a free place');
    const chain = () => w.evaluate(() => JSON.stringify(state.blocks.filter(b => /^block/.test(b.id)).map(b => [b.dsp, b.path, b.position, b.model])));
    const was = await chain();
    await run.drawer(lib.RAIL.irs);
    await dragOnto(run, irRow(run),
                   w.locator(`#board .between[data-dsp="${spot.dsp}"][data-lane="${spot.lane}"][data-place="${spot.place}"]`));
    await run.until('the IR block between them', w, s => state.blocks.some(b => b.dsp === s.dsp && b.path === s.lane && b.position === s.place && /ImpulseResponse/.test(b.model)), spot);
    run.sure(JSON.parse(await chain()).length === JSON.parse(was).length + 1, 'a block is gone');
    await run.undo();
    await run.wait('as before', async () => await chain() === was);
  }, 40000);
}

async function s430(run, part) {
  const sent = [];
  let block;
  await part('a NAM block with a capture', async () => { block = await dragNew(run, 'Made Clean', await send(run, sent, 'Made Clean')); }, 40000);
  // (the padlock is on HX Edit's own Model slider; here nothing turns the number)
  if (block) await part('no knob or box of the block turns its capture\'s number', async () => {
    await run.select(block);
    await run.wait('its knobs', async () => await run.w.locator('#insp .knob[data-id]').count() > 1);
    const knobs = await run.w.locator('#insp .knob[data-id]').evaluateAll(all => all.map(e => e.dataset.id));
    run.sure(knobs.length > 1, 'no knobs seen');
    run.sure(!knobs.some(id => /^(Index|Model|@model)$/i.test(id)), 'one for the number: ' + knobs);
  });
  if (block) await part('the library marks the version the block plays (X-14), and not on another capture', async () => {
    await run.select(block);
    const marks = () => detail(run).locator('.vers .ver.playing').allInnerTexts();
    await pickCard(run, 'Made Clean');
    try { await run.wait('one version marked', async () => (await marks()).length === 1); }
    catch (e) {
      throw Error(e.message + ' | ' + await run.w.evaluate(() => JSON.stringify([floorStatus && [floorStatus.block_model, floorStatus.block_slot], lib.rows.find(r => r.name === 'Made Clean').floorModels,
        document.querySelectorAll('#vbody aside.cd .vers .ver').length])));
    }
    run.sure(/A2 Lite/.test((await marks())[0]), 'marked: ' + await marks());
    await pickCard(run, 'Made Crunch');
    await run.wait('none marked there', async () => (await marks()).length === 0);
    await toChain(run);
  }, 20000);
  await takeAllOff(run, part, sent);
}

async function s421(run, part) {
  await part('Levels opens under the chain', async () => {
    await run.drawer(lib.RAIL.levels);
    await run.until('its panel', run.w, () => /level/i.test(document.querySelector('#tool')?.innerText || ''));
    await run.drawer(lib.RAIL.levels, false);
  });
}

module.exports = [
  ['S4-03', 'Capture on the selected block (drawer, picker, drag)', s403],
  ['S4-06', 'Store captures; Floor slots view', s406],
  ['S4-07', 'Check Floor slots; remember them; clear slots', s407],
  ['S4-18', 'IR block\'s IR by name; filled / used IR dots', s418],
  ['S4-23', 'IR rename, move', s423],
  ['S4-26', 'Favourites: import, export', s426],
  ['S4-29', 'Drag an IR slot or capture onto the chain', s429],
  ['S4-30', 'Padlock keeps a NAM block on its capture', s430],
  ['S4-12', 'Amp per snapshot', s412],
  ['S4-09', 'Capture versions', s409],
  ['S4-21', 'Level presets: record, scan, apply, cancel, undo', s421],
];
Object.assign(module.exports, {sweep, tools: {detail, toChain, pickCard, freeNumber, takeOff, takeAllOff, dragNew, playsNumber}});
