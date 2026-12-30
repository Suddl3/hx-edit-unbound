// Setlist import and the backup, by the menu. A backup only reads the Floor (its file holds the player's presets: deleted
// again); a setlist import writes over a whole setlist, so it runs on the made-up Floor alone.
'use strict';
const path = require('path'), fs = require('fs');

const LONG = 150000, STEP = 44000;                         // ms to wait for what reads all presets (a real Floor: 80 s), and for its step (rows1.js: five times that there)
const said = (run, what, words, ms = 8000) => run.until(what, run.w, w => new RegExp(w, 'i').test(document.getElementById('toast')?.innerText || ''),
                                                        words.source, ms);
// What the next dialogs answer. The last job's words are taken off the page, so that `said` waits for the new job's.
const dialogs = async (run, asked) => {
  await run.w.evaluate(() => { const toast = document.getElementById('toast'); if (toast) toast.textContent = ''; });
  await answers(run, asked);
};
const answers = (run, {save, open, answer}) => run.app.evaluate(({app}, asked) => {
  if (asked.save) app.savePath = asked.save;
  if (asked.open) {                                        // (one list for each dialog, in the order they come)
    const left = [...asked.open];
    app.dialogs.showOpenDialog = async () => ({canceled: !left.length, filePaths: left.length ? [left.shift()] : []});
  }
  if (asked.answer !== undefined) app.answer = asked.answer;
}, {save, open, answer});
const inMenu = (run, ids) => run.app.evaluate(({app}, list) => list.filter(id => app.menu.getMenuItemById(id)), ids);

async function s503(run, part) {
  const {w} = run, file = path.join(run.OUT, 'setlist.hls'), number = (run.start.number + 1) % 128;
  if (!run.FAKE) return part('import a setlist', async () => run.leave('it writes over a whole setlist of the owner\'s'));
  if (!run.STORE) return part('import a setlist', async () => run.leave('writes to the Floor\'s storage: give --store'));
  let was;
  const name = () => w.evaluate(n => state.presets[n], number);
  await part('the setlist exported', async () => {
    fs.rmSync(file, {force: true});
    await dialogs(run, {save: file});
    await run.menu('exportSetlist');
    await said(run, 'it says so', /exported to/, LONG);
    run.sure(fs.statSync(file).size > 1000, 'the file is empty');
  }, STEP);
  await part('a preset then renamed and saved', async () => {
    await run.load(number);
    was = await name();
    await run.press('F2');
    const box = w.locator('input[aria-label="Preset name"]');
    await box.fill('Made Name');
    await box.press('Enter');
    await run.until('the name typed', w, () => document.getElementById('presetName').innerText === 'Made Name');
    await w.locator('#save').click();
    await run.wait('stored under it', async () => await name() === 'Made Name');
  });
  await part('"Cancel" at the question imports nothing', async () => {
    await dialogs(run, {open: [file], answer: 1});
    await run.menu('importSetlist');
    await said(run, 'stopped', /stopped/, LONG);
    run.sure(await name() === 'Made Name', 'the name changed');
  }, STEP);
  await part('"Replace" puts the file over the setlist', async () => {
    await dialogs(run, {open: [file], answer: 0});
    await run.menu('importSetlist');
    await said(run, 'it says what it did', /presets? imported/, LONG);
    await run.wait('the name from the file is back', async () => await name() === was, LONG);
  }, STEP);
}

async function s507(run, part) {
  const file = path.join(run.OUT, 'floor.hxb');
  await part('a backup of the whole Floor made, with its count of presets said', async () => {
    fs.rmSync(file, {force: true});
    await dialogs(run, {save: file});
    await run.menu('backup');
    await said(run, 'it says so', /backup made: \d+ presets?/, LONG);
    run.sure(fs.statSync(file).size > 10000, 'the file is too small');
  }, STEP);
  await part('the window closed during a backup asks, and stays when told so', async () => {
    fs.rmSync(file, {force: true});
    await dialogs(run, {save: file, answer: 0});
    await run.menu('backup');
    await said(run, 'it reads', /reading/);
    const before = await run.app.evaluate(({app}) => app.asked.length);
    await run.app.evaluate(({BaseWindow}) => { setTimeout(() => BaseWindow.getAllWindows()[0].close(), 0); });
    const asked = await run.wait('the question', () => run.app.evaluate(({app}, n) => app.asked[n], before));
    run.sure(asked === 'A file is being made.', 'it asks: ' + asked);
    await said(run, 'the backup goes on to its end', /backup made/, LONG);
  }, STEP);
  fs.rmSync(file, {force: true});                          // (on a real Floor it holds the player's presets)
}

async function s509(run, part) {
  const file = path.join(run.OUT, 'floor.hxb'), folder = path.join(run.OUT, 'extracted');
  await part('a backup to take from', async () => {
    fs.rmSync(file, {force: true});
    await dialogs(run, {save: file});
    await run.menu('backup');
    await said(run, 'made', /backup made/, LONG);
  }, STEP);
  await part('"Extract Files From Backup" writes setlists, presets and settings into a new folder', async () => {
    fs.rmSync(folder, {recursive: true, force: true});
    fs.mkdirSync(folder);
    await dialogs(run, {open: [file, folder]});
    // (it can always be chosen; the backup is told of just before its job is over)
    await run.wait('no file job runs', () => run.app.evaluate(({app}) => !app.menu.getMenuItemById('filesStop').enabled));
    await run.menu('extractBackup');
    await said(run, 'it says so', /in the folder/, LONG);
    const made = fs.readdirSync(folder, {recursive: true}).map(String);
    for (const kind of ['.hls', '.hlx', 'settings.json'])
      run.sure(made.some(f => f.endsWith(kind)), 'no ' + kind + ' file');
  }, STEP);
  // (the player's presets are in them on a real Floor)
  fs.rmSync(folder, {recursive: true, force: true});
  fs.rmSync(file, {force: true});
}

async function s505(run, part) {
  if (!run.FAKE) return part('presets reordered by dragging', async () => run.leave('it would move the owner\'s presets (live/move1.py does it in blank places)'));
  if (!run.STORE) return part('presets reordered by dragging', async () => run.leave('writes to the Floor\'s storage: give --store'));
  await part('presets reordered by dragging, asked first, and dragged back', async () => {
    await run.menu('presets');
    const sheet = await run.page('sheet.html');
    await run.until('the list', sheet, () => document.querySelectorAll('#grid div').length === 128);
    const names = () => sheet.locator('#grid b').allInnerTexts(), was = await names(), n = run.start.number + 2;
    const drag = async (from, to, right) => {
      const a = await sheet.locator('#p' + from).boundingBox(), b = await sheet.locator('#p' + to).boundingBox();
      await sheet.mouse.move(a.x + 20, a.y + 10);
      await sheet.mouse.down();
      await sheet.mouse.move(b.x + b.width / 2 + (right ? 20 : -20), b.y + 10, {steps: 5});
      await sheet.mouse.up();
      await sheet.locator('#yes').click();
      await run.until('done', sheet, () => document.getElementById('note').textContent === 'Done.');
    };
    await drag(n, n + 3, true);
    const wanted = [...was];
    wanted.splice(n + 3, 0, ...wanted.splice(n, 1));
    run.sure(JSON.stringify(await names()) === JSON.stringify(wanted), 'not in the new order');
    await drag(n + 3, n, false);
    run.sure(JSON.stringify(await names()) === JSON.stringify(was), 'not back');
    await sheet.keyboard.press('Escape');
  }, 30000);
}

async function s506(run, part) {
  await part('in the menu', async () => run.sure((await inMenu(run, ['importBundle'])).length === 1, 'it is not in the menu'));
  await part('import a bundle', async () => run.leave('it writes over whole setlists: checked by live/import1.py'));
}

async function s508(run, part) {
  await part('in the menu', async () => run.sure((await inMenu(run, ['restoreBackup'])).length === 1, 'it is not in the menu'));
  await part('restore from a backup', async () => run.leave('it writes over the whole Floor: checked by live/restore1.py'));
}

module.exports = [
  ['S5-03', 'Import setlist', s503],
  ['S5-05', 'Reorder presets (drag)', s505],
  ['S5-06', 'Import bundle', s506],
  ['S5-07', 'Create backup', s507],
  ['S5-08', 'Restore from backup', s508],
  ['S5-09', 'Extract files from a backup', s509],
];
