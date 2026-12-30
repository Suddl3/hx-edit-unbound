// The library on this PC: listing, import and export, removing. All of it is the check's own scratch library; nothing goes
// to the Floor.
'use strict';
const path = require('path'), fs = require('fs');
const lib = require('./rows4_rig.js');
const {CAPTURES, nam} = require('./rows4_seed.js');

const SEEDED = CAPTURES.map(([name]) => name);
const detail = run => run.w.locator('#vbody aside.cd');
const pickCard = async (run, name) => {
  await lib.card(run, name).click();
  await run.until('its details', run.w, n => document.querySelector('#vbody aside.cd h3')?.textContent.startsWith(n), name);
};

async function s401(run, part) {
  const {w} = run, files = path.join(run.OUT, 'files');
  await part('the made-up captures are listed, with their count', async () => {
    const there = await lib.ownLibrary(run);
    run.sure(SEEDED.every(n => there.includes(n)), 'listed: ' + there.join(', '));
    run.sure(await lib.counted(run, 'All captures') === there.length, 'the count is not the list');
  });
  await part('a kind of gear shows its captures alone', async () => {
    const pedals = await lib.counted(run, 'Pedal');
    await lib.filter(run, 'Pedal').click();
    await run.until('the pedals', w, n => document.querySelectorAll('#vbody .cg5 button.cc').length === n, pedals);
    run.sure((await lib.names(run)).includes('Made Drive'), 'the pedal is not there');
    await lib.filter(run, 'Pedal').click();
  });
  await part('guitar and bass each show theirs', async () => {
    await lib.filter(run, 'Bass').click();
    await run.until('the bass ones', w, () => !document.querySelector('#vbody .cg5 button.cc[title="Made Clean"]'));
    run.sure((await lib.names(run)).includes('Made Bass'), 'the bass amp is not under Bass');
    await lib.filter(run, 'Bass').click();
    await lib.filter(run, 'Guitar').click();
    await run.until('the guitar ones', w, () => !document.querySelector('#vbody .cg5 button.cc[title="Made Bass"]') &&
                    !!document.querySelector('#vbody .cg5 button.cc[title="Made Clean"]'));
    await lib.filter(run, 'Guitar').click();
  });
  await part('search and order', async () => {
    await w.locator('#vbody .head label.search input').fill('crunch');
    await lib.namesAre(run, 'the one found', ['Made Crunch']);
    await w.locator('#vbody .head label.search input').fill('');
    await w.locator('#vbody .head select.lvpick').selectOption('name');
    await run.until('by name', w, () => { const n = [...document.querySelectorAll('#vbody .cg5 button.cc')].map(c => c.title);
      return n.length > 1 && JSON.stringify(n) === JSON.stringify([...n].sort((a, b) => a.localeCompare(b))); });
    await w.locator('#vbody .head select.lvpick').selectOption('newest');
  });
  await part('list and pictures, each card with a picture', async () => {
    const layout = words => w.locator('#vbody .head .layout button', {hasText: words});
    await layout('List').click();
    await run.until('the list', w, () => !document.querySelector('#vbody .cg5 button.cc'));
    await layout('Pictures').click();
    await run.until('the pictures', w, () => { const images = [...document.querySelectorAll('#vbody .cg5 button.cc img')];
      return images.length && images.every(i => i.complete && i.naturalWidth > 0); });
  });
  await part('the kind of a capture changes its place, and back', async () => {
    await pickCard(run, 'Made Clean');
    const gear = detail(run).locator('select').first(), pedals = await lib.counted(run, 'Pedal');
    await gear.selectOption({label: 'Pedal'});
    await run.wait('one more pedal', async () => await lib.counted(run, 'Pedal') === pedals + 1);
    await detail(run).locator('select').first().selectOption({label: 'Amp'});
    await run.wait('as before', async () => await lib.counted(run, 'Pedal') === pedals);
  });
  await part('guitar or bass set by hand, and back to automatic', async () => {
    await pickCard(run, 'Made Clean');
    const bass = await lib.counted(run, 'Bass');
    await detail(run).locator('select').nth(1).selectOption('bass');
    await run.wait('one more bass', async () => await lib.counted(run, 'Bass') === bass + 1);
    await detail(run).locator('select').nth(1).selectOption('');
    await run.wait('as before', async () => await lib.counted(run, 'Bass') === bass);
  });
  await part('a picture chosen for a capture, and back to automatic', async () => {
    await pickCard(run, 'Made Clean');
    const src = () => lib.card(run, 'Made Clean').locator('img').getAttribute('src');
    const before = await src(), change = detail(run).locator('button', {hasText: 'Change picture'});
    await change.click();
    const choices = w.locator('.modal .picks .grid button');
    await run.wait('pictures to choose from', async () => await choices.count() > 5);
    await choices.nth(5).click();
    await run.wait('its picture changed', async () => await src() !== before);
    await change.click();
    await w.locator('.modal button', {hasText: 'Automatic'}).click();
    await run.wait('the automatic picture again', async () => await src() === before);
  });
  await part('a preset pinned goes to the top of the list, and unpinned again (kept on this PC)', async () => {
    // (006 as the first row of the drawer's list, marked pinned)
    const atTop = () => run.w.locator('#drawer .prow').first().evaluate(row => row.classList.contains('pinned') && row.title.startsWith('006 '));
    const star = () => run.w.locator('.pc[title^="006 "] .pin').first();
    const onStar = async () => {
      await run.drawer(lib.RAIL.presets);                 // (the whole setlist on one screen has the stars)
      await run.w.locator('#drawer button[title="The whole setlist on one screen"]').click();
      await run.w.locator('.pc[title^="006 "]').first().hover();
      await star().click();
      await run.w.locator('#vhead button', {hasText: 'Back to the chain'}).click();
      await run.drawer(lib.RAIL.presets, false);
    };
    await run.drawer(lib.RAIL.presets);
    if (await run.w.locator('#drawer .prow.pinned[title^="006 "]').count()) run.leave('preset 006 is pinned already: not touched');
    await run.drawer(lib.RAIL.presets, false);
    await onStar();
    await run.drawer(lib.RAIL.presets);
    await run.wait('at the top', atTop);
    await run.restart();
    await run.drawer(lib.RAIL.presets);
    await run.wait('still at the top after a restart', atTop);
    await run.drawer(lib.RAIL.presets, false);
    await onStar();
    await run.drawer(lib.RAIL.presets);
    await run.wait('the list as it was', async () => !(await run.w.locator('#drawer .prow.pinned[title^="006 "]').count()));
    await run.drawer(lib.RAIL.presets, false);
  });
}

async function s402(run, part) {
  const {w} = run, files = path.join(run.OUT, 'files');
  let before;
  await part('one file by the dialog', async () => {
    before = await lib.ownLibrary(run);
    await lib.importBy(run, 'NAM files', path.join(files, 'Made Import.nam'));
    await lib.namesAre(run, 'it is listed', [...before, 'Made Import']);
  });
  await part('a folder, every file in it', async () => {
    await lib.importBy(run, 'A folder', path.join(files, 'folder'));
    await lib.namesAre(run, 'both listed', [...before, 'Made Import', 'Made Folder A', 'Made Folder B']);
  });
  await part('several files at once, ones already there make no second copy', async () => {
    const count = (await lib.names(run)).length;
    await w.evaluate(() => { const toast = document.getElementById('toast'); if (toast) toast.textContent = ''; });
    await lib.importBy(run, 'NAM files', [path.join(files, 'Made Import.nam'), path.join(files, 'folder', 'Made Folder A.nam')]);
    await run.until('the import says how it went', w, () => !!document.getElementById('toast')?.textContent);
    run.sure((await lib.names(run)).length === count, 'a second copy was listed');
  });
  await part('a capture exported is the file it came as', async () => {
    const folder = path.join(run.OUT, 'exported');
    fs.rmSync(folder, {recursive: true, force: true});
    fs.mkdirSync(folder);
    await pickCard(run, 'Made Import');
    await lib.picks(run, folder);
    await detail(run).locator('button', {hasText: 'Export'}).click();
    const written = await run.wait('the file', async () => fs.readdirSync(folder).find(f => f.endsWith('.nam')));
    await run.wait('all of it', async () => fs.readFileSync(path.join(folder, written)).equals(fs.readFileSync(path.join(files, 'Made Import.nam'))));
  });
  await part('files and a folder dropped on the window go to the library, anything else is left and said', async () => {
    const drop = path.join(run.OUT, 'dropped'), at = name => path.join(drop, name);
    fs.rmSync(drop, {recursive: true, force: true});
    fs.mkdirSync(at('Folder'), {recursive: true});
    fs.writeFileSync(at('Made Drop.nam'), nam(31));
    fs.writeFileSync(path.join(at('Folder'), 'Made Drop In Folder.nam'), nam(32));
    fs.writeFileSync(at('Room.wav'), 'x');
    const there = await lib.names(run), files = ['Made Drop.nam', 'Room.wav', 'Folder'].map(at);
    const page = await w.context().newCDPSession(w);
    const drag = type => page.send('Input.dispatchDragEvent', {type, x: 400, y: 300, data: {items: [], files, dragOperationsMask: 1}});
    await drag('dragEnter');
    await drag('dragOver');
    await run.wait('the mark', () => w.locator('#hxuDrop').isVisible());
    await drag('drop');
    await lib.namesAre(run, 'both listed', [...there, 'Made Drop', 'Made Drop In Folder']);
    run.sure(!await w.locator('#hxuDrop').count(), 'the mark stays');
    await page.detach();
  });
}

async function s427(run, part) {
  const {w} = run, files = path.join(run.OUT, 'files');
  const MINE = ['Made Import', 'Made Folder A', 'Made Folder B'];
  let kept;
  await part('three of its own to remove', async () => {
    const there = await lib.ownLibrary(run);
    await lib.importBy(run, 'NAM files', [path.join(files, 'Made Import.nam'), path.join(files, 'folder', 'Made Folder A.nam'),
                                          path.join(files, 'folder', 'Made Folder B.nam')]);
    kept = there.filter(n => !MINE.includes(n));
    await lib.namesAre(run, 'listed', [...kept, ...MINE]);
  });
  await part('Cancel removes nothing', async () => {
    await pickCard(run, 'Made Import');
    await detail(run).locator('button.danger').click();
    await lib.answer(run, 'Cancel');
    await lib.namesAre(run, 'all there', [...kept, ...MINE]);
  });
  await part('one removed, its file too', async () => {
    await pickCard(run, 'Made Import');
    await detail(run).locator('button.danger').click();
    await lib.answer(run, /^Delete/);
    await lib.namesAre(run, 'gone', [...kept, 'Made Folder A', 'Made Folder B']);
  });
  await part('two picked with Ctrl and removed together', async () => {
    await lib.card(run, 'Made Folder A').click();
    await lib.card(run, 'Made Folder B').click({modifiers: ['Control']});
    const all = detail(run).locator('button.danger', {hasText: 'Delete 2'});
    await all.click();
    await lib.answer(run, /^Delete/);
    await lib.namesAre(run, 'both gone, the others stay', kept);
  });
  await part('gone after a restart too', async () => {
    await run.restart();
    await lib.library(run);
    await lib.namesAre(run, 'still gone', kept);
  });
}

module.exports = [
  ['S4-01', 'Library: list, guitar / bass, gear kind, pictures, pins', s401],
  ['S4-02', 'Import .nam files / folders; export a capture', s402],
  ['S4-27', 'Remove captures from the library', s427],
];
