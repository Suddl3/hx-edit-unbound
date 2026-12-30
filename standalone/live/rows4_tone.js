// TONE3000 in the whole window: the sign-in, a profile, the library, the Floor's store. The site is made up on both sides: its pages
// in `site` below, its answers to the host in rows_host.py. Nothing leaves this PC and there is no account; so only on the
// made-up Floor, and with --real, so that the real converters take what "the site" gave.
'use strict';
const fs = require('fs'), path = require('path');
const lib = require('./rows4_rig.js');
const {toChain} = require('./rows4_floor.js').tools;
const NAME = 'Made Site - Loud';

// The site's pages, put in at each start of the window, before anything can ask for one.
const site = app => app.evaluate(({session}) => {
  session.fromPartition('persist:tone3000').protocol.handle('https', request => {
    const asked = new URL(request.url).searchParams, back = answer => {
      const url = new URL(asked.get('redirect_uri'));
      for (const [key, value] of Object.entries({state: asked.get('state'), ...answer})) url.searchParams.set(key, value);
      return url.href.replace(/&/g, '&amp;');
    };
    if (!asked.get('redirect_uri')) return new Response('<title>elsewhere</title>', {headers: {'content-type': 'text/html'}});
    return new Response(`<title>Made-up site</title><a id="pick" href="${back({code: 'made-up-code', tone_id: '7'})}">pick</a>` +
                        `<a id="cancel" href="${back({canceled: 'true'})}">cancel</a>`, {headers: {'content-type': 'text/html'}});
  });
});

const title = run => run.app.evaluate(({app}) => app.tone.view && app.tone.view.webContents.getTitle());
const onSite = (run, id) => run.app.evaluate(({app}, which) => app.tone.view.webContents.executeJavaScript(`document.getElementById('${which}').click()`), id);
const tray = run => run.w.locator('#vbody .t3v aside.tray');
const says = (run, what, words, ms) => run.wait(what, async () => words.test(await tray(run).innerText()), ms);
const floorNow = run => run.w.evaluate(() => JSON.stringify([state.blocks, state.irs, state.otherCaptures, state.slot128, state.undoAt, state.changed]));
const madeUp = run => { if (!run.FAKE || !run.REAL || !run.STORE) run.leave('needs the made-up site: --real --store and the made-up Floor'); };

async function open(run) {
  await run.drawer(lib.RAIL.tone);
  await run.wait('the site', async () => await title(run) === 'Made-up site');
}
// A tone picked on the site and its second profile taken, unless an earlier row did it.
async function taken(run) {
  await open(run);
  await onSite(run, 'pick');
  await says(run, 'its profiles', /several models/);
  await tray(run).locator('label.profile select').selectOption({label: 'Loud'});
  await says(run, 'it is kept', /In your NAM library on this PC/, 40000);
}
async function leave(run) {
  await toChain(run);
  await run.drawer(lib.RAIL.tone, false);
  await run.wait('the site is closed', async () => await title(run) === null);
}

async function s413(run, part) {
  await part('TONE3000 takes the work area, and gives it back', async () => {
    await run.drawer(lib.RAIL.tone);
    await run.until('its heading', run.w, () => /TONE3000/i.test(document.querySelector('#vhead h2')?.innerText || ''));
    await toChain(run);
    await run.drawer(lib.RAIL.tone, false);
  });
  await part('cancelled on the site: said, and tried again', async () => {
    madeUp(run);
    await open(run);
    await onSite(run, 'cancel');
    await says(run, 'said', /No tone was picked/);
    await tray(run).locator('button', {hasText: 'Try again'}).click();
    await run.wait('the site again', async () => await title(run) === 'Made-up site');
  });
  await part('signed in, a tone picked, one of its profiles chosen: it is in the library', async () => {
    madeUp(run);
    await taken(run);
    await leave(run);
    await lib.ownLibrary(run);
    await run.wait('its card in the library: ' + (await lib.names(run)).join(', '), async () => await lib.card(run, NAME).count() === 1, 4000);
    await toChain(run);
  }, 50000);
}

async function s414(run, part) {
  await part('nothing is played on a block: no such button, and preset, IR slots and slot 128 stay as they are', async () => {
    madeUp(run);
    const before = await floorNow(run);
    await taken(run);
    const offered = await tray(run).locator('button').allInnerTexts();
    run.sure(!offered.some(words => /^(Stop|Preview|Load on Floor|Replace)/.test(words)), 'offered: ' + offered);
    run.sure(await floorNow(run) === before, 'the Floor was changed');
  }, 50000);
  await part('the cable pulled meanwhile: said, the tone stays, and it goes on when the Floor is back', async () => {
    madeUp(run);
    const put = tray(run).locator('button', {hasText: /^Put on Floor as A2 Lite/});
    await run.wait('it can be put', () => put.isEnabled());
    await run.foot('pull', [2]);
    await says(run, 'said why not', /The Floor is not connected/);
    run.sure(!await put.isEnabled(), 'it is still offered');
    await run.wait('offered again', () => put.isEnabled(), 9000);
    await leave(run);
  }, 20000);
  // (the made-up Floor says that its store takes Fulls only, so its Lites play IR slots; preset 11 of setlist 2 has one NAM block)
  await part('Lites in IR slots: a tone is heard on the block and not kept; Stop and leaving put the block and slot 128 back', async () => {
    madeUp(run);
    const kept = () => run.w.evaluate(() => lib.rows.length), nam = () => run.w.evaluate(() => state.blocks.filter(b => b.model === 'HD2_AmpNAMLite').map(b => b.slot).join());
    const slots = () => run.w.evaluate(() => JSON.stringify([state.irs, state.otherCaptures, state.slot128, state.undoAt]));
    try {
      await run.foot('kinds', [1]);
      await run.wait('its answer', () => run.w.evaluate(() => lib.floorStore?.variants?.original?.state !== 'ready'), 15000);
      await run.foot('preset', [2, 11]);
      await run.wait('the preset', async () => await nam() === '125', 9000);
      const before = [await kept(), await slots()];
      await open(run);
      await onSite(run, 'pick');
      await says(run, 'its profiles', /several models/);
      await tray(run).locator('label.profile select').selectOption({label: 'Clean'});
      await says(run, 'it plays', /Playing on/, 40000);
      await run.wait('the block plays slot 128', async () => await nam() === '128');
      run.sure(await kept() === before[0], 'it was kept unasked');
      await run.w.screenshot({path: path.join(run.OUT, 'preview.png')});
      await tray(run).locator('button', {hasText: /^Stop$/}).click();
      await says(run, 'it ended', /Preview ended/);
      await run.wait('as before', async () => await nam() === '125' && await slots() === before[1]);
      await tray(run).locator('button', {hasText: /^Preview$/}).click();
      await run.wait('again', async () => await nam() === '128', 9000);
      await leave(run);
      await run.wait('as before', async () => await nam() === '125' && await slots() === before[1]);
      run.sure(await kept() === before[0], 'it was kept unasked');
      run.sure(!(await run.view()).mark, 'the preset is marked as changed');
    } finally {
      await run.foot('preset', [run.start.setlist, run.start.number]);
      await run.foot('kinds', [1, 2, 3]);
      await run.wait('the store as before', () => run.w.evaluate(() => state.preset && lib.floorStore?.variants?.original?.state === 'ready'), 15000);
    }
  }, 90000);
  await part('the window closed while a tone plays: the block is put back before the program ends', async () => {
    madeUp(run);
    const note = path.join(run.OUT, 'data', 'preview.json');
    const nam = () => run.w.evaluate(() => state.blocks.filter(b => b.model === 'HD2_AmpNAMLite').map(b => b.slot).join());
    await run.foot('kinds', [1]);
    await run.wait('its answer', () => run.w.evaluate(() => lib.floorStore?.variants?.original?.state !== 'ready'), 15000);
    await run.foot('preset', [2, 11]);
    await run.wait('the preset', async () => await nam() === '125', 9000);
    await open(run);
    await onSite(run, 'pick');
    await says(run, 'its profiles', /several models/);
    await tray(run).locator('label.profile select').selectOption({label: 'Clean'});
    await run.wait('it plays', async () => await nam() === '128' && fs.existsSync(note), 40000);
    await run.quit();
    const left = fs.existsSync(note);
    await run.launch();
    try {
      run.sure(!left, 'the note of the preview was left');
      run.sure(await nam() === '125', 'the block plays ' + await nam());
    } finally {
      await run.foot('preset', [run.start.setlist, run.start.number]);
      await run.wait('the first preset', async () => (await run.view()).preset.setlist === run.start.setlist);
    }
  }, 60000);
}

async function s415(run, part) {
  // (it stays there: this Floor is gone with the run, and the lowest free number may be one that a stored preset plays)
  await part('kept on this PC, then put on the Floor: its number is said', async () => {
    madeUp(run);
    await taken(run);
    await tray(run).locator('button', {hasText: /^Put on Floor as A2 Lite/}).click();
    await says(run, 'on the Floor', /On the Floor: Model \d+ \(A2 Lite\)/, 30000);
    await run.until('in the store\'s list', run.w, name => lib.storeSlots.slots.some(s => s.idx === lib.rows.find(r => r.name === name).floorModels.original), NAME);
    await leave(run);
  }, 90000);
}

module.exports = {site, rows: [
  ['S4-13', 'TONE3000: sign in, browse, choose', s413, 110000],
  ['S4-14', 'TONE3000 preview on a block', s414, 118000],
  ['S4-15', 'TONE3000 Put on Floor / Keep', s415, 110000],
]};
