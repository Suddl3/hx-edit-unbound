// Versions, Hear, whole amps, Lite captures in IR slots and Levels, with the programs the editor starts for them run as they
// are: rows1.js ... --fake FOLDER --store --real. Sound is made up (rows_host.py): no device of this PC is opened, nothing is
// heard. Not for a real Floor: these rows refuse there, but for the made versions, the whole amps, the move and a scan. Each needs up to 100 s: one or two rows a run (--only=).
'use strict';
const path = require('path'), fs = require('fs');
const lib = require('./rows4_rig.js');
const {GUITARS} = require('./rows4_seed.js');
const {detail, toChain, pickCard, takeAllOff, takeOff, freeNumber, dragNew, playsNumber} = require('./rows4_floor.js').tools;

const real = run => {
  if (!run.REAL || !run.STORE) run.leave('needs --real --store and the made-up Floor');
};
// The rows of made versions: on a real Floor too. What they send is the check's own, to a free number, and taken off again.
const onAFloorToo = run => {
  if (run.FAKE) return real(run);
  if (!run.STORE) run.leave('writes to the Floor\'s storage: give --store');
  if (!process.env.HX_EDIT_NAM_TRAIN_PYTHON) run.leave('give HX_EDIT_NAM_TRAIN_PYTHON: nothing is downloaded here');
};
const status = run => run.w.evaluate(() => floorStatus);
const version = (run, name) => detail(run).locator('.vers .ver').filter({has: run.w.locator('b', {hasText: name})});
const slotsView = async run => {
  await lib.library(run);
  await run.w.locator('#vbody .libtabs button', {hasText: 'Floor slots'}).click();
};

// The capture's own page, once the training tools are known to be there: nothing here may lead to a download.
async function versionsOf(run, name) {
  await pickCard(run, name);
  await run.until('the training tools are there', run.w, () => floorStatus && floorStatus.tools && floorStatus.tools.ready && floorStatus.can_optimize);
}
async function make(run, name, button) {
  await versionsOf(run, name);
  await detail(run).locator('button', {hasText: 'Make another version'}).click();
  await run.w.locator('.modal button', {hasText: button}).first().click();
  await run.until('its making is shown', run.w, () => /Making a .* version.*step \d+ of \d+/.test(document.querySelector('#vbody aside.cd').innerText));
}
const made = (run, key, ms) => run.until('the version is there', run.w, k => {
  const making = floorStatus && floorStatus.optimize;
  if (making && making.error) throw Error('not made: ' + making.error);
  return making && !making.running && making.key === k && lib.rows.some(r => r.id === making.id && (r.versions || []).some(v => v.key === k));
}, key, ms);

// The send window for a capture: its number and which versions go; -> the number, once sent (or `stop` was called).
async function sendAll(run, sent, name, wanted, during) {
  await pickCard(run, name);
  await detail(run).locator('button', {hasText: /^Send/}).last().click();
  const box = run.w.locator('.modal .ampsend');
  await run.until('the send window', run.w, () => !!document.querySelector('.modal .ampsend'));
  const ticked = await box.locator('label.ck:has(input:checked) b').allInnerTexts();
  run.sure(run.same(ticked, wanted), 'ticked: ' + ticked);
  const number = await freeNumber(run, box);
  sent.push(name);
  (run.sent ||= new Map()).set(name, number);
  await box.locator('.sf button.pri').click();
  if (during) return during(box, number);
  await done(run, box);
  return number;
}
async function done(run, box) {
  await run.wait('sent, and said so', () => box.locator('.sf button', {hasText: 'Done'}).count(), 40000);
  await box.locator('.sf button', {hasText: 'Done'}).click();
}
const held = (run, name, versions) => run.until(`${name} on the Floor in ${versions}`, run.w, ([n, all]) => {
  const row = lib.rows.find(r => r.name === n), amp = row && lib.amps?.rows[row.id];
  return amp && all.every(v => (amp.versions[v] || {}).state === 'floor');
}, [name, versions]);

async function pedal(run, part) {
  onAFloorToo(run);
  const {w} = run, sent = [];
  let number, block;
  await part('a Pedal version made by the real fitter, with its progress', async () => {
    await make(run, 'Made Boost', 'Pedal version');
    await run.until('a step', w, () => floorStatus.optimize.step > 0, undefined, 45000);
    await made(run, 'pedal', 60000);
    await run.wait('it is listed', () => version(run, 'Pedal').count());
  }, 90000);
  await part('all three versions sent to one number, each through its real converter', async () => {
    number = await sendAll(run, sent, 'Made Boost', ['A2 Lite', 'Pedal', 'Full']);
    await held(run, 'Made Boost', ['original', 'pedal', 'full']);
  }, 50000);
  if (number) await part('the block\'s Version: Pedal and back, its number stays, one Undo each', async () => {
    block = await dragNew(run, 'Made Boost', number);
    const model = name => run.until('the block is ' + name, w, ([b, m]) => state.blocks.some(x => x.dsp === b.dsp && x.id === b.id && x.model === m), [block, name]);
    const was = await w.evaluate(b => state.blocks.find(x => x.dsp === b.dsp && x.id === b.id).model, block);
    const other = was === 'HD2_AmpNAMPedal' ? ['original', 'HD2_AmpNAMLite'] : ['pedal', 'HD2_AmpNAMPedal'];
    await w.locator(`#insp .vsw .vs-${other[0]}`).click();
    await model(other[1]);
    await playsNumber(run, block, number);
    await run.undo();
    await model(was);
  }, 20000);
  await takeAllOff(run, part, sent);
  await part('the ticked version is kept, and the version deleted from this PC', async () => {
    await toChain(run);
    await versionsOf(run, 'Made Boost');
    await version(run, 'Pedal').locator('.rd').click();
    await run.until('ticked', w, () => lib.rows.find(r => r.name === 'Made Boost').defaultVersion === 'pedal');
    await version(run, 'Pedal').locator('button', {hasText: 'Delete from PC'}).click();
    await lib.answer(run, 'Delete version');
    await run.wait('gone', async () => !await version(run, 'Pedal').count());
    run.sure(await w.evaluate(() => (lib.rows.find(r => r.name === 'Made Boost').defaultVersion || 'original') === 'original'), 'the tick stays on what is gone');
  }, 15000);
}

async function lite(run, part) {
  onAFloorToo(run);                                         // (a real Floor: with quick_host.py as the host)
  const sent = [];
  await part('Cancel stops the training, and nothing is kept', async () => {
    await make(run, 'Made Twin', 'Lite 16');
    await detail(run).locator('button', {hasText: /^Cancel$/}).click();
    await run.until('cancelled', run.w, () => floorStatus.optimize && !floorStatus.optimize.running && !floorStatus.optimize.error && /^Cancelled the/.test(floorStatus.text));
    run.sure(!await version(run, 'Lite 16').count(), 'a version was kept');
  }, 20000);
  await part('a Lite 16 made by the real trainer (40 steps here, 3000 for a player)', async () => {
    await make(run, 'Made Twin', 'Lite 16');
    await made(run, 'light16', 85000);
    await run.wait('it is listed', () => version(run, 'Lite 16').count());
  }, 95000);
  await part('it is sent beside the A2 Lite and the Full, through the real converter', async () => {
    await sendAll(run, sent, 'Made Twin', ['A2 Lite', 'Lite 16', 'Full']);
    await held(run, 'Made Twin', ['original', 'light16', 'full']);
  }, 40000);
  await takeAllOff(run, part, sent);
}

async function hear(run, part) {
  real(run);
  const {w} = run;
  await part('without another version Hear says so', async () => {
    await versionsOf(run, 'Made Boost');
    await version(run, 'A2 Lite').locator('button', {hasText: 'Hear'}).click();
    await run.until('why', w, () => /no other version to compare/.test(document.getElementById('toast')?.innerText + floorStatus.text));
  });
  await part('a Pedal version to compare', async () => { await make(run, 'Made Boost', 'Pedal version'); await made(run, 'pedal', 60000); }, 70000);
  await part('Hear: the real renderer plays the guitar through both, and Stop', async () => {
    await version(run, 'Pedal').locator('button', {hasText: 'Hear'}).click();
    await run.until('rendering', w, () => floorStatus.listen && (floorStatus.listen.running || floorStatus.listen.playing));
    await run.until('it plays', w, () => { const l = floorStatus.listen; if (l.error) throw Error(l.error); return l.playing === 'pedal' && l.match && Number.isFinite(l.match.lufs); }, undefined, 45000);
    run.sure((await status(run)).listen.source === 'Made Strat', 'through ' + (await status(run)).listen.source);
    await version(run, 'Pedal').locator('button', {hasText: 'Stop'}).click();
    await run.until('stopped', w, () => !floorStatus.listen.playing);
    await version(run, 'A2 Lite').locator('button', {hasText: 'Hear'}).click();
    await run.until('the original, at once', w, () => floorStatus.listen.playing === 'original', undefined, 2500);
  }, 55000);
  await part('what is heard', async () => run.leave('that Windows plays the file: the player is made up here, and only the file it is given is seen'));
}

// On a real Floor: two versions to a free number, and another amp in their place. Nobody pulls the cable or damages a capture there.
async function ampsOnFloor(run, part) {
  if (!run.STORE) run.leave('writes to the Floor\'s storage: give --store');
  const {w} = run, sent = [];
  let number;
  await part('two versions of an amp sent to one free number', async () => {
    number = await sendAll(run, sent, 'Made Twin', ['A2 Lite', 'Full']);
    await held(run, 'Made Twin', ['original', 'full']);
  }, 58000);
  if (number) await part('another amp at that number: asked, and the first is off the Floor', () => replaced(run, sent, number), 58000);
  await takeAllOff(run, part, sent);
}

async function replaced(run, sent, number) {
  const {w} = run;
  await pickCard(run, 'Made Clean');
  await detail(run).locator('button', {hasText: 'Send to a number'}).click();
  await w.locator('.modal .numrow .numpick').click();
  await w.locator('.numlist [role=option]').filter({hasText: new RegExp('^\\s*' + number + '(?!\\d)')}).first().click();
  await run.until('it says what it replaces', w, () => /Replaces Made Twin/.test(document.querySelector('.modal .ampsend').innerText));
  sent.push('Made Clean');
  run.sent.set('Made Clean', number);
  await w.locator('.modal .ampsend .sf button.pri').click();
  await done(run, w.locator('.modal .ampsend'));
  await held(run, 'Made Clean', ['original']);
  await run.until('the first is off', w, () => lib.amps && !lib.amps.rows[lib.rows.find(r => r.name === 'Made Twin').id]?.num);
}

async function amps(run, part) {
  if (!run.FAKE) return ampsOnFloor(run, part);
  real(run);
  const {w} = run, sent = [], kept = {};
  await part('a send cut off by the cable says so, and "Send" again finishes it', async () => {
    kept.twin = await sendAll(run, sent, 'Made Twin', ['A2 Lite', 'Full'], async (box, number) => {
      await run.until('the first one there', w, () => /[1] of 2 versions/.test(document.querySelector('.modal .ampsend')?.innerText || ''), undefined, 20000);
      await run.foot('install', []);
      await run.until('stopped, in words', w, () => /Stopped|Nothing was sent/.test(document.querySelector('.modal .ampsend')?.innerText || ''), undefined, 20000);
      await run.until('the Floor is back', w, () => lib.amps && lib.amps.read !== false && state.connected !== false && state.preset, undefined, 15000);
      await box.locator('.sf button.pri').click();
      await done(run, box);
      return number;
    });
    await held(run, 'Made Twin', ['original', 'full']);
  }, 58000);
  if (kept.twin) await part('a damaged version is said, and sent again', async () => {
    await run.foot('damage', [kept.twin, 'original']);
    await run.until('damaged', w, () => lib.amps?.rows[lib.rows.find(r => r.name === 'Made Twin').id]?.versions.original?.state === 'damaged', undefined, 15000);
    await pickCard(run, 'Made Twin');
    run.sure(/Damaged/.test(await detail(run).innerText()), 'its page does not say so');
    await detail(run).locator('button', {hasText: /^Send A2 Lite/}).click();
    await done(run, w.locator('.modal .ampsend'));
    await held(run, 'Made Twin', ['original', 'full']);
  }, 40000);
  if (kept.twin) await part('another amp at that number: asked, and the first is off the Floor', () => replaced(run, sent, kept.twin), 40000);
  await part('a send cancelled on its way', async () => run.leave('the page has no button for it, though the host takes ampCancel'));
  await takeAllOff(run, part, sent);
}

// On a real Floor: the two that lites1.py put into IR slots are found, moved, cleared and taken off again. Move takes all it can: it is
// pressed only when it offers these two and no more (the player's own must be ones it cannot move). lites1.py clears what a failure leaves.
async function movedOnFloor(run, part) {
  if (!run.STORE) run.leave('writes to the Floor\'s storage: give --store');
  const {w} = run, slots = [[121, 'Made Clean'], [122, 'Made Crunch']], notice = w.locator('#litemig');
  let say = [];
  const there = await run.until('they are there', w, all => all.every(([slot]) => (lib.liteMigration?.pending || []).includes(slot)), slots, 30000).then(() => true, () => false);
  if (!there) return part('captures in IR slots moved into the store', async () => run.leave('nothing in slots 121 and 122: python live/lites1.py LIBRARY put --go comes first, clear --go after'));
  await w.removeLocatorHandler(notice);
  await part('captures in IR slots are found and counted', async () => {
    await run.until('both', w, all => all.every(([slot]) => (lib.liteMigration?.pending || []).includes(slot)), slots, 30000);
    await run.until('the notice', w, () => document.getElementById('litemig').innerText.startsWith(lib.liteMigration.count + ' Lite captures are still'));
    await notice.getByText('Not now').click();
  }, 40000);
  await part('one that is not in the store yet is not cleared', async () => {
    await slotsView(run);
    await clearSlot(run, 121);
    await run.until('kept, and why', w, () => /not in the store yet/.test(document.querySelector('.modal')?.innerText || ''));
  }, 40000);
  await part('the Review lists them', async () => {
    await w.locator('.modal button', {hasText: 'Review the move'}).click();
    const box = w.locator('.modal .litemigbox'), check = box.locator('button', {hasText: 'Check Floor slots'});
    await run.wait('something to do', async () => await check.count() || box.locator('li').count(), 15000);
    if (await check.count()) await check.click();
    await run.wait('Move offered', () => box.locator('button', {hasText: /^Move \d+ capture/}).count(), 50000);
    const listed = await box.locator('li').allInnerTexts();
    run.sure(slots.every(([, name]) => listed.some(text => text.includes(name))), 'listed: ' + listed.length);
    say = listed.filter(text => !slots.some(([, name]) => text.includes(name))).map(text => text.replace(/\s+/g, ' '));
  }, 58000);
  const box = w.locator('.modal .litemigbox');
  await part('Move puts these two in the store at their numbers, and no other', async () => {
    const offered = await box.locator('button', {hasText: /^Move \d+ capture/}).allInnerTexts();
    if (offered.length !== 1 || !/^Move 2 captures/.test(offered[0])) run.leave('it offers more than the two of this check: ' + offered);
    console.log('    not moved: ' + (say.join(' | ') || 'none'));
    const before = await w.evaluate(() => lib.storeSlots.slots.map(s => s.idx));
    run.sure(slots.every(([slot]) => !before.includes(slot)), 'a number is taken');
    await box.locator('button', {hasText: 'Move 2 captures'}).click();
    run.sent ||= new Map();
    for (const [slot, name] of slots) run.sent.set(name, slot);
    await run.until('moved', w, () => lib.liteMigration.state === 'done', undefined, 100000);
    const said = await w.evaluate(() => JSON.stringify([lib.liteMigration.summary, lib.liteMigration.error, lib.liteMigration.rows.map(r => [r.slot, r.action, r.to, r.result])]));
    console.log('    ' + said);
    run.sure(/^2 moved and verified/.test(await w.evaluate(() => lib.liteMigration.summary)), 'said: ' + said);
    await box.locator('button', {hasText: 'Close'}).click();
    const from = Date.now(), listed = () => w.evaluate(() => JSON.stringify([lib.storeSlots.state, lib.storeSlots.source, lib.storeSlots.problem, lib.storeSlots.slots.map(s => [s.idx, s.name])]).slice(0, 500));
    const first = await listed();
    try { await run.until('at their numbers', w, all => all.every(([slot, name]) => lib.storeSlots.slots.some(s => s.idx === slot && s.name === name)), slots, 60000); }
    catch (e) { throw Error(e.message + ' | ' + first + ' | ' + await listed()); }
    console.log('    listed ' + ((Date.now() - from) / 1000).toFixed(1) + ' s after the move');
    run.same(await w.evaluate(() => lib.storeSlots.slots.map(s => s.idx).sort((a, b) => a - b)), [...before, 121, 122].sort((a, b) => a - b));
  }, 60000);
  await part('now the two slots are cleared', async () => {
    if (!run.sent?.size) run.leave('nothing was moved');
    await slotsView(run);
    for (const [slot] of slots) {
      await clearSlot(run, slot);
      await clearSaid(run, slot);
      await run.until('cleared', w, s => !state.captures.some(c => c.slot === s) && !(state.clearing || []).includes(s), slot, 15000);
    }
    await toChain(run);
  }, 45000);
  await part('both taken off the store again', async () => { for (const [, name] of slots) if (run.sent?.has(name)) await takeOff(run, name); }, 40000);
}

async function moved(run, part) {
  if (!run.FAKE) return movedOnFloor(run, part);
  real(run);
  const {w} = run, slots = [[111, 'Made Clean'], [112, 'Made Crunch']], notice = w.locator('#litemig');
  await part('two captures in IR slots from before the store are found and said', async () => {
    await w.removeLocatorHandler(notice);
    await run.foot('lites', slots);
    await run.until('the notice', w, () => /2 Lite captures are still in IR slots/.test(document.getElementById('litemig').innerText), undefined, 25000);
  }, 30000);
  await part('"Not now" takes the notice away; "Floor slots" lists them, not among the IRs', async () => {
    await notice.getByText('Not now').click();
    await run.until('gone', w, () => document.getElementById('litemig').hidden);
    // (the library knows them once its own captures were converted, in the background)
    await run.until('listed as its captures', w, all => all.every(([slot, name]) => state.captures.some(c => c.slot === slot && c.name === name) && !state.irs.some(i => i.slot === slot)), slots, 20000);
  });
  await part('the menu\'s "Check Floor slots" finds one that came there unsaid', async () => {
    await run.foot('litesUnsaid', [[113, 'Made Twin']]);
    await run.menu('checkSlots').catch(async () => {
      await w.locator('#menuButton').click();
      await w.locator('#menu button', {hasText: 'Check Floor slots'}).click();
    });
    await run.until('the third is found', w, () => state.captures.some(c => c.slot === 113), undefined, 20000);
    slots.push([113, 'Made Twin']);
  }, 25000);
  await part('a capture not in the store yet is not cleared: the page says to move it first', async () => {
    await slotsView(run);
    await clearSlot(run, 111);
    await run.until('kept, and why', w, () => /not in the store yet/.test(document.querySelector('.modal')?.innerText || ''));
    await w.locator('.modal button', {hasText: 'Review the move'}).click();
  }, 15000);
  await part('the Review lists them; Move puts them in the store at their numbers', async () => {
    const box = w.locator('.modal .litemigbox');
    await run.wait('the list', async () => await box.locator('li').count() === 3, 15000);
    const go = box.locator('button', {hasText: 'Move 3 captures'});
    if (!await go.count()) await box.locator('button', {hasText: 'Check Floor slots'}).click();
    await run.wait('Move offered', () => go.count(), 15000);
    await go.click();
    await run.until('moved', w, () => /moved into the store/.test(document.querySelector('.modal .litemigbox')?.innerText || ''), undefined, 30000);
    run.sent ||= new Map();
    for (const [slot, name] of slots) run.sent.set(name, slot);
    await box.locator('button', {hasText: 'Close'}).click();
    await run.until('at their numbers', w, all => all.every(([slot, name]) => lib.storeSlots.slots.some(s => s.idx === slot && s.name === name)), slots);
  }, 60000);
  await part('now the slots are cleared, and stay so after a restart', async () => {
    await slotsView(run);
    for (const [slot] of slots) {
      await clearSlot(run, slot);
      await clearSaid(run, slot);
      await run.until('cleared', w, s => !state.captures.some(c => c.slot === s) && !(state.clearing || []).includes(s), slot, 15000);
    }
    await toChain(run);
    await run.restart();
    await w.removeLocatorHandler(notice).catch(() => {});
    await lib.library(run);
    await run.until('the store read', run.w, all => lib.storeSlots && all.every(([slot, name]) => (lib.storeSlots.slots || []).some(s => s.idx === slot && s.name === name)), slots, 15000);
    run.sure(await run.w.evaluate(() => !state.captures.length && document.getElementById('litemig').hidden), 'the slots or the notice are back');
    await toChain(run);
  }, 45000);
  await part('all taken off again', async () => { for (const [, name] of slots) await takeOff(run, name); }, 40000);
}
// The question's Clear is off until every preset is read.
async function clearSaid(run, slot) {
  const clear = run.w.locator('.modal button', {hasText: 'Clear slot ' + slot});
  await run.wait('Clear can be pressed', async () => await clear.count() && clear.isEnabled(), 150000);
  await clear.click();
}

async function clearSlot(run, slot) {
  await run.w.locator('#vbody .fs .lf button.fr', {hasText: /Lite captures/}).first().click();
  const row = run.w.locator('#vbody .fs .rows .r').filter({has: run.w.locator('.no', {hasText: new RegExp('^' + slot + '$')})});
  await row.locator('button', {hasText: 'Clear…'}).click();
}

const levels = async run => {
  await toChain(run);
  await run.drawer(lib.RAIL.levels);
  await run.until('its panel', run.w, () => !!document.querySelector('#toolBody .lvl'));
  await run.w.locator('button', {hasText: 'Full view'}).first().click();
  await run.until('the whole page', run.w, () => !!document.querySelector('#vbody .lvl aside.ls') && !!leveling);
};
const button = (run, words) => run.w.locator('#vbody .lvl button', {hasText: words});
const guitars = run => run.w.evaluate(() => leveling.guitars.map(g => g.name));
const idle = (run, what, ms) => run.until(what, run.w, () => {
  if (leveling && leveling.error) throw Error(leveling.error);
  return leveling && !leveling.running && !levelBusy;
}, undefined, ms);

async function recordings(run, part) {
  real(run);
  const {w} = run, pick = w.locator('#vbody .lvl aside.ls select.lvpick').first();
  await part('HX Edit Unbound\'s recordings are there; another one chosen stays chosen', async () => {
    await levels(run);
    run.sure(run.same(await guitars(run), GUITARS.map(g => g[1])), 'there: ' + await guitars(run));
    await pick.selectOption({label: 'Made Tele'});
    await run.until('chosen', w, () => levelSignal() === 'g2');
  });
  await part('one recorded by the real measurer (made-up sound), after the countdown', async () => {
    await button(run, 'Record again').click();
    await w.locator('.modal input').fill('Made Bass Guitar');
    await w.locator('.modal button', {hasText: /^Record$/}).click();
    await run.until('it counts', w, () => /Get ready to play|Recording: play now/.test(leveling.progress || ''), undefined, 20000);
    await run.until('it is there', w, () => { if (leveling.error) throw Error(leveling.error); return !leveling.running && leveling.guitars.some(g => g.name === 'Made Bass Guitar'); }, undefined, 30000);
    run.sure(await w.evaluate(() => levelSignal() === leveling.guitars.find(g => g.name === 'Made Bass Guitar').id), 'it is not the one used');
  }, 50000);
  await part('one deleted, and all as left after a restart', async () => {
    await pick.selectOption({label: 'Made Strat'});
    await button(run, /^Delete$/).click();
    await lib.answer(run, 'Delete');
    await run.until('gone', w, () => !leveling.guitars.some(g => g.name === 'Made Strat'));
    await run.restart();
    await levels(run);
    run.sure(run.same(await guitars(run), ['Made Tele', 'Made Bass Guitar']), 'after the restart: ' + await guitars(run));
  }, 25000);
}

const outputs = run => run.w.evaluate(() => JSON.stringify(state.blocks.filter(b => /^(input|output)/.test(b.id)).map(b => [b.dsp, b.id, b.input, b.output])));

async function scan(run, part) {
  onAFloorToo(run);                                         // (silent there: the preset plays to USB only, meanwhile)
  const {w} = run;
  let before;
  const start = async () => {
    await button(run, /^Scan/).click();
    await lib.answer(run, 'Scan').catch(() => {});
    await run.until('it measures', w, () => /Measuring/.test(leveling.progress || ''), undefined, 20000);
  };
  await part('Cancel in a scan puts the inputs and outputs back', async () => {
    before = await outputs(run);
    await levels(run);
    await start();
    await run.until('on USB meanwhile', w, was => JSON.stringify(state.blocks.filter(b => /^(input|output)/.test(b.id)).map(b => [b.dsp, b.id, b.input, b.output])) !== was, before);
    await button(run, /^Cancel$/).click();
    await idle(run, 'stopped', 20000);
    run.sure(await outputs(run) === before, 'the routing is not back: ' + await outputs(run));
    // (the Floor calls the preset edited after it, as after any edit that was made and taken back)
    run.sure((await run.view()).changed, 'the Floor does not call it edited');
  }, 45000);
  await part('a scan of four snapshots by the real measurer', async () => {
    await button(run, '1 to 4').click();
    await start();
    await idle(run, 'measured', 60000);
    const rows = await w.evaluate(() => leveling.rows.map(r => [r.snapshots, r.lufs, r.level]));
    if (!run.FAKE) {
      run.sure(rows.length && rows.every(r => Number.isFinite(r[1]) && r[1] < 0 && r[1] > -60), 'measured: ' + JSON.stringify(rows));
      run.sure(run.same(rows.flatMap(r => r[0]).sort(), [1, 2, 3, 4]), 'snapshots: ' + JSON.stringify(rows));
      return run.sure(await outputs(run) === before, 'the routing is not back');
    }
    // (the made-up sound is at 0, -6, -3 and -9 dB in turn, begun wherever the cancelled scan stopped)
    const heard = rows.map(r => r[1]).sort((a, b) => b - a).map((v, i, all) => Math.round(all[0] - v));
    run.sure(run.same(heard, [0, 3, 6, 9]), 'measured: ' + JSON.stringify(rows));
    run.sure(await outputs(run) === before, 'the routing is not back');
  }, 75000);
  if (run.FAKE) await part('the host crashes in a scan: Levels opens again by itself and puts the inputs and outputs back', async () => {
    await start();
    await run.foot('die', []);
    await run.until('Levels open again', w, () => levelSession === 'open' && !!leveling && !leveling.running && !!leveling.current, undefined, 20000);
    await run.wait('as before', async () => await outputs(run) === before);
  }, 45000);
}

// Path 1's output Level of the loaded preset ("now") and the first stored ones, out of the made-up Floor itself.
let asks = 0;
async function floorLevels(run) {
  const file = path.join(run.OUT, 'data', `levels${++asks}.json`);
  fs.rmSync(file, {force: true});                         // (of an earlier run in this folder)
  await run.foot('levels', [path.basename(file)]);
  await run.wait('the Floor\'s levels', () => { try { return !!JSON.parse(fs.readFileSync(file)); } catch { return false; } });
  return Object.fromEntries(JSON.parse(fs.readFileSync(file)));
}

async function apply(run, part) {
  real(run);
  const {w} = run, near = (a, b) => Math.abs(a - b) < 0.06;
  let before, wanted;
  await part('three presets, one snapshot each, scanned', async () => {
    before = await floorLevels(run);
    await levels(run);
    await button(run, '1 only').click();
    await button(run, 'A range').click();
    for (const [id, n] of [['from', 0], ['to', 2]]) { const box = w.locator(`#vbody .lvl input[data-id=${id}]`); await box.fill(String(n)); await box.press('Enter'); }
    await button(run, /^Scan/).click();
    await lib.answer(run, 'Scan');
    await run.until('it measures', w, () => /Measuring/.test(leveling.progress || ''), undefined, 20000);
    await idle(run, 'measured', 55000);
    wanted = await w.evaluate(() => workbenchLevelPlan(leveling.rows, levelChoice()).map(r => [r.preset, r.change || 0]));
    run.sure(run.same(wanted.map(r => r[0]), [0, 1, 2]) && wanted.filter(r => r[1]).length > 1, 'to change: ' + JSON.stringify(wanted));
    run.sure(run.same(await floorLevels(run), before), 'a level moved by the scan alone');
  }, 65000);
  if (wanted) await part('Apply asks, then the Floor holds each new level: each preset saved, the loaded one too', async () => {
    await button(run, /^Apply \d/).click();
    await lib.answer(run, 'Apply and save');
    await run.until('applied', w, () => !!leveling.undo && !leveling.running, undefined, 30000);
    const now = await floorLevels(run), all = JSON.stringify([before, wanted, now]);
    for (const [number, change] of wanted) run.sure(near(now[number] - before[number], change), `preset ${number}: ` + all);
    run.sure(near(now.now, now[0]), 'the loaded preset plays another level than it holds: ' + all);
  }, 40000);
  if (wanted) await part('Undo puts each back', async () => {
    await button(run, 'Undo last Apply').click();
    if (await w.locator('.modal').count()) await lib.answer(run, 'Undo');
    await run.until('undone', w, () => { if (leveling.error) throw Error(leveling.error); return !leveling.undo && !leveling.running; }, undefined, 30000);
    const now = await floorLevels(run);
    for (const name of ['now', 0, 1, 2, 3]) run.sure(near(now[name], before[name]), name + ' is not back: ' + JSON.stringify([before, now]));
  }, 40000);
}

async function said(run, part) {
  real(run);
  await part('the blocks and versions this Floor names are those the pages offer', async () => {
    for (const [name, wanted] of [['Made Boost', ['A2 Lite', 'Pedal', 'Full']], ['Made Twin', ['A2 Lite', 'Lite 16', 'Lite 14', 'Full']]]) {
      await pickCard(run, name);
      const lines = await detail(run).locator('.ampbox .vr b').allInnerTexts();
      run.sure(run.same(lines, wanted), name + ' is offered ' + lines);
    }
    await toChain(run);
  }, 15000);
  await part('a Floor that says its store takes no Pedal versions: the page knows it, and that the others are taken', async () => {
    const taken = () => run.w.evaluate(() => Object.entries(lib.floorStore?.variants || {}).filter(([, v]) => v.state === 'ready').map(([key]) => key).join());
    run.sure(await taken() === 'original,light16,light14,pedal', 'at first: ' + await taken());
    await run.foot('kinds', [1, 2]);
    await run.wait('the new answer', async () => await taken() === 'original,light16,light14', 15000);
    const store = await run.w.evaluate(() => lib.floorStore.state);
    run.sure(store === 'ready', 'the store is ' + store);
  }, 40000);
}

// The tool that reads what art the Floor has, a program of its own on the host's link. The made-up Floor holds no art.
async function tool(run, part) {
  real(run);
  await part('the real Floor tool runs when the Floor has come and by "Check the Floor again", and its answer is said', async () => {
    await run.drawer(lib.RAIL.look);
    await run.w.locator('#tool button', {hasText: /^Art packs$/}).click();
    const check = run.w.locator('#tool button', {hasText: 'Check the Floor again'});
    const read = () => run.w.evaluate(() => (((floorNow || {}).connection || {}).last || {}).at || 0);
    const now = () => run.w.evaluate(() => { const {rows, ...rest} = floorNow || {}; return document.getElementById('tool').innerText.slice(0, 500) + JSON.stringify(rest).slice(0, 700); });
    await run.wait('its button', () => check.count()).catch(async e => { throw Error(e.message + ': ' + await now()); });
    await run.until('no reading at work', run.w, () => !(floorNow && floorNow.within), undefined, 25000);      // (the one of a Floor that has come)
    const before = await read();
    await check.click();
    // (this Floor has no art: that is the answer the tool gives)
    await run.until('an answer', run.w, at => floorNow.connection.last && floorNow.connection.last.at > at && !floorNow.within &&
      /firmware can.t say which pictures it has/.test(document.getElementById('tool').innerText), before, 25000).catch(async e => { throw Error(e.message + ': ' + await now()); });
    await run.drawer(lib.RAIL.look, false);
  }, 35000);
}

module.exports = [
  ['S3-14-tool', 'The Floor tool that reads the art', tool],
  ['S4-05-names', 'What the Floor says: its versions', said],
  ['S4-08', 'Lite captures from IR slots into the store; slots checked, remembered, cleared (S4-07)', moved, 110000],
  ['S4-09-pedal', 'A Pedal version: made, sent, on the block, deleted', pedal, 110000],
  ['S4-09-lite', 'A Lite 16 version: cancelled, made', lite, 110000],
  ['S4-10', 'Hear a version beside the original', hear, 110000],
  ['S4-11-all', 'All versions to one number; cable pulled; damaged; replaced', amps, 110000],
  ['S4-21-scan', 'Levels: scan and cancel', scan, 110000],
  ['S4-21-apply', 'Levels: Apply and Undo over three presets', apply, 110000],
  ['S4-28', 'Levels: guitar recordings', recordings, 110000],
];
