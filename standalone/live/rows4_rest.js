// What is left of stages 2 to 6 and the X rows: what opens and closes is opened and closed, nothing is sent anywhere,
// signed in to or downloaded, and each part that cannot be tried says why.
'use strict';
const lib = require('./rows4_rig.js');

const text = (run, selector = '#app') => run.w.evaluate(s => document.querySelector(s)?.innerText || '', selector);
const says = (run, what, words) => run.wait(what, async () => words.test(await text(run)));
const toChain = async run => {
  const back = run.w.locator('#vhead button', {hasText: 'Back to the chain'});
  if (await back.count() && await back.isVisible()) await back.click();
};
const cannot = why => (run, part) => part('the rest', async () => run.leave(why));

async function s215(run, part) {
  await part('all presets of a setlist, by the button and by Ctrl+A', async () => {
    await run.menu('presets');
    const sheet = await run.page('sheet.html'), picked = () => sheet.locator('#grid div[aria-selected=true]').count();
    await run.until('the list', sheet, () => document.querySelectorAll('#grid div').length === 128);
    run.sure(await picked() === 1, 'not one at first');
    await sheet.locator('#selectAll').click();
    run.sure(await picked() === 128, 'the button: ' + await picked());
    await sheet.locator('#p3').click();
    await sheet.keyboard.press('Control+a');
    run.sure(await picked() === 128, 'Ctrl+A: ' + await picked());
    await sheet.keyboard.press('Escape');
  });
  await part('all IRs', async () => {
    await run.menu('favourites');
    const page = await run.page('command.html');
    await run.until('the IRs', page, () => document.querySelector('.favRow[id^=ir]') && !document.getElementById('irAll').disabled);
    await page.locator('#irAll').click();
    const all = await page.locator('.favRow[id^=ir]').count(), on = await page.locator('.favRow.on[id^=ir]').count();
    await run.menu('workbench');
    run.sure(all === on, on + ' of ' + all);
  });
}

async function s314(run, part) {
  await part('"Floor look" opens under the chain', async () => {
    await run.drawer(lib.RAIL.look);
    await run.until('its panel', run.w, () => /picture/i.test(document.querySelector('#tool')?.innerText || ''));
    await run.drawer(lib.RAIL.look, false);
  });
  await part('"Check the Floor again" reads which pictures the Floor has, and says it', async () => {
    if (run.FAKE) run.leave('the made-up Floor is read by S3-14-tool');
    await run.drawer(lib.RAIL.look);
    await run.w.locator('#tool button', {hasText: /^Art packs$/}).click();
    const words = () => run.w.evaluate(() => document.getElementById('tool').innerText.replace(/\s+/g, ' ').slice(0, 900) + ' | ' +
      JSON.stringify([(floorNow || {}).connection, (floorNow || {}).within, (floorNow || {}).work]).slice(0, 500));
    const check = run.w.locator('#tool button', {hasText: /Check the Floor (again|now)/}).first();
    try {
      await run.wait('its button', async () => await check.count() && check.isEnabled(), 60000);
      const before = await run.w.evaluate(() => ((floorNow.connection || {}).last || {}).at || 0);
      await check.click();
      await run.until('an answer', run.w, at => ((floorNow.connection || {}).last || {}).at > at && !floorNow.within, before, 90000);
    } catch (e) { throw Error(e.message + ' | ' + await words()); }
    console.log('    ' + await words());
    await run.drawer(lib.RAIL.look, false);
  }, 60000);
  await part('send, apply, download Art packs', async () => run.leave('a send and a download are not run: they need the packs'));
}

async function s405(run, part) {
  await part('"Floor slots" says how many of the store\'s numbers are used', async () => {
    await lib.library(run);
    await run.w.locator('#vbody .libtabs button', {hasText: 'Floor slots'}).click();
    await says(run, 'the count', /\d+ of 128 store numbers used/i);
    await run.w.locator('#vbody .libtabs button', {hasText: 'Captures'}).click();
    await toChain(run);
  });
}

async function s411(run, part) {
  const detail = run.w.locator('#vbody aside.cd');
  await part('"Cancel" in the send window sends nothing', async () => {
    await lib.ownLibrary(run);
    await lib.card(run, 'Made Crunch').click();
    const ask = detail.locator('button', {hasText: 'Send to a number'});
    await run.wait('it can be sent', async () => await ask.count() && ask.isEnabled());
    await ask.click();
    await run.w.locator('.modal .ampsend button', {hasText: 'Cancel'}).click();
    await run.until('closed', run.w, () => !document.querySelector('.modal'));
    run.sure(await ask.count(), 'it is not offered to be sent again');
    await toChain(run);
  });
}

async function x03(run, part) {
  const amp = () => run.pick(b => /^HD2_(Amp|Preamp)/.test(b.model) && !/NAM/.test(b.model), 'an amp');
  const name = () => run.w.locator('#insp h4').first().innerText();
  const flip = async () => {
    await run.w.locator('#menuButton').click();
    const item = run.w.locator('#menu button', {hasText: 'Real gear names'});
    const words = await item.innerText();
    if (/Floor/.test(words)) { await run.press('Escape'); run.leave('the Floor\'s own Model Names setting says the names (checked by names1.js)'); }
    await item.click();
    await run.restart();
  };
  await part('"Real gear names" changes a block\'s name at the next start, and back', async () => {
    await amp();
    const before = await name();
    await flip();
    await amp();
    const after = await name();
    await flip();
    await amp();
    run.sure(after !== before, 'the name stayed ' + before);
    run.sure(await name() === before, 'not back to ' + before);
  });
}

async function x06(run, part) {
  await part('"About" says the version and the keys', async () => {
    await run.app.evaluate(({app}) => { app.asked.length = 0; app.answer = 0; });
    await run.menu('about');
    await run.wait('the box', () => run.app.evaluate(({app}) => app.asked.some(m => /HX Unbound, standalone editor \d/.test(m))));
  });
  await part('"Help" says how the editor works', async () => {
    await run.app.evaluate(({app}) => { app.asked.length = 0; app.answer = 0; });
    await run.menu('help');
    await run.wait('the box', () => run.app.evaluate(({app}) => app.asked.includes('How the editor works')));
  });
  await part('check for updates', async () => run.leave('it asks GitHub: chosen by hand only; tests/test_releases.py has a stand-in'));
}

module.exports = [
  ['S2-15', 'Select All in lists', s215],
  ['S3-14', 'Art packs; Show gear as', s314],
  ['S4-05', 'What the Floor says about itself', s405],
  ['S4-11', 'One amp, one number', s411],
  ...require('./rows4_tone.js').rows,
  ['S6-01', 'Hours connected, sleep / wake, no drift', cannot('needs hours on the real Floor')],
  ['S6-02', 'Setup from scratch, packaged build, shortcut', cannot('the packaged program, its icon and shortcuts: pack/check_package.js; a firmware install is not run by a check')],
  ['S6-03', 'No local path, no third-party data', cannot('not a matter of the window: the repo is read for it')],
  ['X-03', 'Real gear names', x03],
  ['X-06', 'About, check for updates, help', x06],
];
