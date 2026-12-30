// What the rows4 checks act with beside rows1_rig.js: the NAM library's screen, the dialogs' picks, and the guards that
// keep a check off anything that is not its own, on a real Floor too.
'use strict';

const RAIL = {presets: 0, captures: 1, irs: 2, tone: 3, look: 4, levels: 5, library: 6, settings: 7};

const card = (run, name) => run.w.locator(`#vbody .cg5 button.cc[title="${name}"]`);
const names = run => run.w.locator('#vbody .cg5 button.cc').evaluateAll(cards => cards.map(c => c.title).sort());
const filter = (run, words) => run.w.locator('#vbody aside.lf button.fr').filter({has: run.w.locator(`span:text-is("${words}")`)});
const counted = async (run, words) => (await filter(run, words).count()) ? +(await filter(run, words).locator('em').innerText()) : 0;
const namesAre = (run, what, wanted) => run.until(what, run.w, w => JSON.stringify([...document.querySelectorAll('#vbody .cg5 button.cc')]
  .map(c => c.title).sort()) === w, JSON.stringify([...wanted].sort()));

// The library screen, showing everything.
async function library(run) {
  await run.drawer(RAIL.library);
  await run.until('the library', run.w, () => !!document.querySelector('#vbody .libtabs button'));
  const captures = run.w.locator('#vbody .libtabs button', {hasText: 'Captures'});   // (or it shows the Floor slots)
  if (!await captures.evaluate(b => b.classList.contains('on'))) await captures.click();
  await run.until('its captures', run.w, () => !!document.querySelector('#vbody .lib2 aside.lf button.fr'));
  await run.w.locator('#vbody .head label.search input').fill('');
  await filter(run, 'All captures').click();
}

// The library, and only if every capture in it is one the check made. Its names.
async function ownLibrary(run) {
  await library(run);
  await run.wait('captures listed', async () => (await names(run)).length);
  const there = await names(run);
  if (!there.every(name => name.startsWith('Made '))) run.leave('the library holds captures that are not the check\'s own: nothing is changed in it');
  return there;
}

// What the next dialogs that open a file give: one path or several.
const picks = (run, paths) => run.app.evaluate(({app}, list) => {
  app.dialogs.showOpenDialog = async () => ({canceled: !list.length, filePaths: list});
}, [].concat(paths || []));

async function importBy(run, words, paths) {
  await picks(run, paths);
  await run.w.locator('#vbody .head button', {hasText: 'Import .nam files'}).click();
  await run.w.locator('#vbody .head .lmenu button', {hasText: words}).click();
}

// The page's own question: answered with its button.
async function answer(run, button) {
  const box = run.w.locator('.modal').last();
  await box.locator('button', {hasText: button}).last().click();
  await run.until('the question gone', run.w, () => !document.querySelector('.modal'));
}

module.exports = {RAIL, card, names, filter, counted, namesAre, library, ownLibrary, picks, importBy, answer};
