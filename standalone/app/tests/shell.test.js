'use strict';
// What the window does around the pages: what is wrong, the host started again, dialogs, keys, closing.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {_electron} = require('playwright');
const {crash} = require('./crash.js');

const APP = path.join(__dirname, '..');
let app, folder, workbench, status, log = '';

const until = async (what, check, ms = 8000) => {
  const end = Date.now() + ms;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-2000));
    await new Promise(done => setTimeout(done, 25));
  }
};
const sent = () => {
  try { return fs.readFileSync(path.join(folder, 'sent.jsonl'), 'utf8').split('\n').filter(Boolean).map(line => JSON.parse(line)); }
  catch (_) { return []; }
};
const chosen = () => sent().filter(line => line.name === 'chosen').map(line => line.value);
const ask = (name, value) => workbench.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
const title = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].getTitle());
const words = () => status.locator('#text').innerText();
// Puts an answer of the test's in the place of a dialog, and keeps what it was asked.
const answer = (name, value) => app.evaluate(({app: main}, [n, v]) => {
  main.asked = main.asked || [];
  main.dialogs[n] = async (_window, options) => { main.asked.push([n, options]); return v; };
}, [name, value]);
const asked = () => app.evaluate(({app: main}) => main.asked || []);

test.before(async () => {
  folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-shell-'));
  const env = {...process.env, HXU_OFFSCREEN: '1',
               HXU_HOST: JSON.stringify([process.execPath, path.join(__dirname, 'talk_host.js'), path.join(folder, 'sent.jsonl')])};
  delete env.ELECTRON_RUN_AS_NODE;
  app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(folder, 'profile')], cwd: APP, env});
  app.process().stderr.on('data', data => { log += data; });
  const at = file => until(file, () => app.windows().find(page => page.url().endsWith('/' + file)));
  workbench = await at('workbench.html');
  status = await at('status.html');
  await until('a state', () => workbench.evaluate(() => typeof state !== 'undefined' && !!state && !!state.preset));
});
test.after(async () => {
  if (app) await app.close().catch(() => {});             // (the last test has closed it)
  if (folder) fs.rmSync(folder, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
});

test('what is wrong stands in the window until it is not', async () => {
  await until('nothing once there is a preset', async () => await words() === '');
  await ask('sick', 'No Helix Floor found.');
  await until('the words', async () => await words() === 'No Helix Floor found.');
  await ask('sick', '');
  await until('gone', async () => await words() === '');
});

test('a host that ends is started again and told of the pages', async () => {
  await ask('answers', [{type: 'device', name: 'Helix Floor', connected: true, firmware: 'HX Unbound'}]);
  await until('the Floor', async () => / - Helix Floor connected/.test(await title()));
  await ask('die');
  await until('none in the title', async () => / - no Helix Floor connected/.test(await title()));
  await until('said', async () => /connects again by itself/.test(await words()));
  await until('a second host', () => sent().filter(line => line.started).length === 2);
  await until('told again', () => sent().filter(line => line.type === 'ready').length === 2);
  await until('clear', async () => await words() === '');
});

test('the title says which Floor is connected, and its firmware as far as it is known', async () => {
  const is = words => until(words, async () => await title() === 'HX Unbound - ' + words);
  const device = (connected, firmware) => ask('answers', [{type: 'device', name: 'Helix Floor', connected, firmware}]);
  await is('no Helix Floor connected');
  await device(true, 'HX Unbound');
  await is('Helix Floor connected, firmware: HX Unbound');
  await device(true, 'Line 6');
  await is('Helix Floor connected, firmware: Line 6');
  await device(true, '');
  await is('Helix Floor connected, firmware not known');
  await device(false, '');
  await is('no Helix Floor connected');
});

test('a host that ends while Levels is open: the next one is asked to open it, and not once it is closed', async () => {
  const opens = () => sent().filter(line => line.name === 'levels' && line.value.do === 'open').length;
  const hosts = () => sent().filter(line => line.started).length;
  const again = async () => {
    const before = hosts();
    await ask('die');
    await until('another host', () => hosts() === before + 1);
    await until('clear', async () => await words() === '');
  };
  await ask('levels', {do: 'open', page: 'level'});
  await until('asked', () => opens() === 1);
  await again();
  await until('asked again', () => opens() === 2);
  assert.deepEqual(sent().filter(line => line.name === 'levels').at(-1).value, {do: 'open', page: 'level'});
  await ask('levels', {do: 'close'});
  await again();
  assert.equal(opens(), 2);
});

test('choose and export send what the dialogs gave, and nothing when cancelled', async () => {
  await answer('showOpenDialog', {canceled: false, filePaths: ['C:\\x\\a.nam']});
  await ask('choose', {kind: 'nam'});
  await until('chosen', () => chosen().length === 1);
  assert.deepEqual(chosen()[0], {kind: 'nam', id: null, paths: ['C:\\x\\a.nam']});
  await answer('showSaveDialog', {canceled: false, filePath: 'C:\\x\\p.hlx'});
  await ask('export', 'preset');
  await until('exported', () => chosen().length === 2);
  assert.deepEqual(chosen()[1], {kind: 'exportPreset', id: null, paths: ['C:\\x\\p.hlx'], seen: {setlist: 0, number: 0}});
  assert.equal((await asked()).at(-1)[1].defaultPath, 'Made_Up.hlx');
  await answer('showSaveDialog', {canceled: true});
  await ask('export', 'setlist');
  await until('asked', async () => (await asked()).at(-1)[1].defaultPath === 'Set.hls');
  await ask('chosen', {kind: 'nam', paths: ['C:\\forged']});
  await ask('select', 1);                                             // (something after them, to wait for)
  await until('after', () => sent().some(line => line.name === 'select'));
  assert.equal(chosen().length, 2);
  assert.ok(!sent().some(line => line.name === 'choose' || line.name === 'export'));
});

test('a question of the host is a message box, and its answer goes back', async () => {
  await answer('showMessageBox', {response: 0});
  const before = chosen().length;
  await ask('question');
  await until('answered', () => chosen().length === before + 1);
  assert.deepEqual(chosen().at(-1), {kind: 'answer', id: 'q1', button: 0});
  const [, options] = (await asked()).at(-1);
  assert.deepEqual([options.message, options.detail, options.buttons, options.cancelId, options.defaultId], ['Really?', 'D', ['Yes', 'Cancel'], 1, 1]);
});

test('Check for Updates asks the host, and a page opens only by its button', async () => {
  const choose = id => app.evaluate(({app: main}, which) => main.menu.getMenuItemById(which).click(), id);
  const opened = () => app.evaluate(({app: main}) => main.opened);
  const page = 'https://github.com/made/up/releases/tag/v2', found = {type: 'updates', text: 'Newer', detail: 'D', pages: [{label: 'Open', url: page}]};
  await app.evaluate(({app: main}) => { main.opened = []; main.outside = url => { main.opened.push(url); }; });
  assert.ok(!sent().some(line => line.name === 'updates'), 'never by itself');
  await choose('updates');
  await until('asked', () => sent().some(line => line.name === 'updates'));
  assert.equal(sent().find(line => line.name === 'updates').value, require('../package.json').version);
  const shown = async () => (await asked()).filter(([, options]) => options.message === 'Newer').length;
  await answer('showMessageBox', {response: 1});
  await ask('answers', [found]);
  await until('the box', async () => await shown() === 1);
  assert.deepEqual(await opened(), []);
  await answer('showMessageBox', {response: 0});
  await ask('answers', [found]);
  await until('the page', async () => (await opened()).length === 1);
  assert.deepEqual(await opened(), [page]);
  await choose('releaseNotes');
  await until('asked for the notes', () => sent().some(line => line.name === 'releaseNotes'));
  await ask('answers', [{type: 'releasePage', url: 'https://example.org/a/b/releases'}, {type: 'releasePage', url: 'https://github.com/made/up/releases'}]);
  await until('the notes', async () => (await opened()).length === 2);
  assert.equal((await opened())[1], 'https://github.com/made/up/releases');
});

test('a dialog the host asks for is opened, and what was picked goes back', async () => {
  await answer('showOpenDialog', {canceled: false, filePaths: ['C:\\x\\a.live.json']});
  const before = chosen().length;
  await ask('wants', 'liveJson');
  await until('chosen', () => chosen().length === before + 1);
  assert.deepEqual(chosen().at(-1), {kind: 'liveJson', id: null, paths: ['C:\\x\\a.live.json']});
});

test('a picture is made a small PNG in the temp folder', async () => {
  const width = 600, height = 300, row = width * 3, bmp = Buffer.alloc(54 + row * height, 90);
  bmp.fill(0, 0, 54);
  bmp.write('BM'); bmp.writeUInt32LE(bmp.length, 2); bmp.writeUInt32LE(54, 10); bmp.writeUInt32LE(40, 14);
  bmp.writeInt32LE(width, 18); bmp.writeInt32LE(height, 22); bmp.writeUInt16LE(1, 26); bmp.writeUInt16LE(24, 28);
  fs.writeFileSync(path.join(folder, 'big.bmp'), bmp);
  await answer('showOpenDialog', {canceled: false, filePaths: [path.join(folder, 'big.bmp')]});
  await ask('choose', {kind: 'picture', id: 'abc'});
  await until('chosen', () => chosen().at(-1).kind === 'picture');
  const [made] = chosen().at(-1).paths;
  assert.equal(path.dirname(made), path.resolve(os.tmpdir()));
  assert.match(path.basename(made), /^workbench-picture-[0-9a-f]{32}\.png$/);
  const png = fs.readFileSync(made);
  assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [256, 128]);
  fs.rmSync(made);
});

test('F1 is the help, whose second button opens the guide the host found', async () => {
  await answer('showMessageBox', {response: 1});
  await app.evaluate(({app: main}) => { main.opened = []; main.openFolder = file => { main.opened.push(file); return ''; }; });
  // (a key as the window gets it: the test driver's own never passes the window)
  await app.evaluate(({webContents}) => {
    const page = webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html'));
    page.sendInputEvent({type: 'keyDown', keyCode: 'F1'});
  });
  const box = await until('Help', async () => (await asked()).map(([, options]) => options).find(options => options && options.title === 'Help'));
  assert.equal(box.buttons.length, 2);
  await until('the guide', () => app.evaluate(({app: main}) => main.opened.length === 1 && /made-up\.pdf$/.test(main.opened[0])));
  await answer('showMessageBox', {response: 0});
});

test('files dropped on the window go where their kind belongs, anything else is left', async () => {
  const drop = path.join(folder, 'dropped'), at = name => path.join(drop, name);
  fs.mkdirSync(at('Folder'), {recursive: true});
  for (const name of ['One.nam', 'Two.NAM', 'Room.wav', 'Lead.HLX', 'Best.fav', 'Notes.txt', 'Go.pgp']) fs.writeFileSync(at(name), 'x');
  const page = await workbench.context().newCDPSession(workbench), before = chosen().length;
  const drag = (type, files) => page.send('Input.dispatchDragEvent', {type, x: 400, y: 300, data: {items: [], files, dragOperationsMask: 1}});
  const files = ['One.nam', 'Room.wav', 'Notes.txt', 'Folder', 'Lead.HLX', 'Best.fav', 'Go.pgp', 'Two.NAM'].map(at);
  await drag('dragEnter', files);
  await drag('dragOver', files);
  await until('the mark', () => workbench.locator('#hxuDrop').isVisible());
  await drag('drop', files);
  await until('all', () => chosen().length === before + 5);
  assert.deepEqual(chosen().slice(before), [{kind: 'nam', id: null, paths: [at('One.nam'), at('Two.NAM')]}, {kind: 'importPresets', id: null, paths: [at('Lead.HLX'), at('Go.pgp')]},
    {kind: 'irs', id: null, paths: [at('Room.wav')]}, {kind: 'importFavourites', id: null, paths: [at('Best.fav')]}, {kind: 'namFolder', id: null, paths: [at('Folder')]}]);
  assert.equal(await workbench.locator('#hxuDrop').count(), 0);
  await until('the rest is said', () => workbench.evaluate(() => /1 of the files dropped was left alone/.test(document.getElementById('toast').innerText)));
  // (a drop the page makes up itself carries nothing)
  await workbench.evaluate(() => {
    const data = new DataTransfer();
    data.items.add(new File(['x'], 'Made.nam'));
    window.dispatchEvent(new DragEvent('drop', {dataTransfer: data, cancelable: true}));
  });
  await workbench.waitForTimeout(200);
  assert.equal(chosen().length, before + 5);
  assert.match(workbench.url(), /workbench\.html$/);
});

test('more files than one drop may bring are refused in words, not in silence', () => {
  const {MOST, good, tooMany} = require('../lib/dropped.js'), many = Array(MOST + 1).fill('C:\\a.nam');
  assert.ok(good(many));
  assert.match(tooMany(many), /2001 files were dropped, and nothing was taken/);
  assert.equal(tooMany(many.slice(1)), '');
});

test('what only the window may ask is dropped when a page sends it, whatever is behind the name', async () => {
  const names = ['places', 'places:names', 'places:go', 'edit', 'edit:clearAll', 'chosen', 'updates', 'releaseNotes'];
  for (const name of names) await ask(name, {what: 'names', setlist: 0});
  await ask('undo');
  await until('the last one', async () => sent().some(line => line.name === 'undo'));
  // (the window's own small windows cancel their question when they close)
  assert.deepEqual(sent().filter(line => names.includes(line.name) && line.value && line.value.what === 'names').map(line => line.name), []);
});

test('Save As that crashed does not stay in the way, and opens again', async () => {
  const at = run => app.evaluate(({webContents}, code) => {
    const contents = webContents.getAllWebContents().find(c => c.getURL().endsWith('/sheet.html'));
    return Promise.race([contents.executeJavaScript(code), new Promise(done => setTimeout(done, 300, false))]).catch(() => false);
  }, run);
  const lies = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children
    .find(view => view.webContents.getURL().endsWith('/sheet.html')).getVisible());
  const saveAs = () => app.evaluate(({app: main}) => main.menu.getMenuItemById('saveAs').click());
  const open = `!document.getElementById('form').hidden && document.getElementById('title').textContent === 'Save Preset As'`;
  await saveAs();
  await until('it is open', () => at(open));
  await crash(app, '/sheet.html');
  await until('it is out of the way', async () => !await lies());
  await saveAs();
  await until('it is open again', () => at(open));
  await at(`document.getElementById('cancel').click(), true`);
  await until('it has closed', async () => !await lies());
});

test('Save As that crashes during a write: the window still stays, and a write that failed is said', async () => {
  const contents = code => app.evaluate(({webContents}, text) => {
    const page = webContents.getAllWebContents().find(c => c.getURL().endsWith('/sheet.html'));
    return Promise.race([page.executeJavaScript(text), new Promise(done => setTimeout(done, 300, false))]).catch(() => false);
  }, code);
  const lies = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children
    .find(view => view.webContents.getURL().endsWith('/sheet.html')).getVisible());
  const presets = () => app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  const last = async () => (await asked()).at(-1)[1];
  await answer('showMessageBox', {response: 0});
  await presets();
  await until('it is open', () => contents(`!document.getElementById('form').hidden`));
  await contents(`send({what: 'go', ticket: 'c'}), true`);
  await until('it is asked', async () => sent().some(line => line.name === 'places' && line.value.ticket === 'c'));
  await crash(app, '/sheet.html');
  await until('it is out of the way', async () => !await lies());
  let before = (await asked()).length;
  await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].close());
  await until('it is said', async () => (await asked()).length > before);
  assert.match((await last()).message, /being written/);
  assert.equal(await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().length), 1);
  before = (await asked()).length;
  await presets();                                        // (nor is another one begun meanwhile)
  await until('it is said again', async () => (await asked()).length > before);
  assert.equal(await lies(), false);
  await ask('answers', [{type: 'post', page: 'workbench', message: {type: 'places', what: 'done', ok: false, text: 'Two presets are missing.'}}]);
  await until('the failure is said', async () => /Two presets are missing/.test((await last()).message + (await last()).detail));
  await presets();
  await until('it opens again', () => contents(`!document.getElementById('form').hidden`));
  await contents(`send({what: 'close'}), true`);
  await until('it has closed', async () => !await lies());
});

test('the window stays while presets are being written', async () => {
  const inSheet = code => app.evaluate(({webContents}, text) => webContents.getAllWebContents()
    .find(c => c.getURL().endsWith('/sheet.html')).executeJavaScript(text), code);
  await answer('showMessageBox', {response: 0});          // (to "changes that are not saved" this would be Close)
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  await until('it is open', () => inSheet(`!document.getElementById('form').hidden`));
  await inSheet(`send({what: 'go', ticket: 't'})`);
  await until('it is asked', async () => sent().some(line => line.name === 'places' && line.value.what === 'go'));
  const before = (await asked()).length;
  await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].close());
  await until('it is said', async () => (await asked()).length > before);
  assert.match((await asked()).at(-1)[1].message, /being written/);
  assert.equal(await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().length), 1);
  // (a host that ended writes no more)
  await ask('die');
  const lies = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children
    .find(view => view.webContents.getURL().endsWith('/sheet.html')).getVisible());
  await until('it has closed', async () => !await lies());
  await until('the host is back', () => workbench.evaluate(() => typeof state !== 'undefined' && !!state && !!state.preset));
});

test('why a write failed stays to be read when the Floor went with it', async () => {
  const inSheet = code => app.evaluate(({webContents}, text) => webContents.getAllWebContents()
    .find(c => c.getURL().endsWith('/sheet.html')).executeJavaScript(text), code);
  const lies = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children
    .find(view => view.webContents.getURL().endsWith('/sheet.html')).getVisible());
  const places = more => ({type: 'post', page: 'workbench', message: {type: 'places', ...more}});
  const asks = async () => {
    await until('a preset', () => app.evaluate(({app: main}) => main.menu.getMenuItemById('saveAs').enabled), 40000);    // (a host that ended often is started again later each time)
    const before = sent().filter(line => line.name === 'places').length;
    await app.evaluate(({app: main}) => main.menu.getMenuItemById('saveAs').click());
    await until('it is open', () => inSheet(`!document.getElementById('form').hidden && document.getElementById('title').textContent === 'Save Preset As'`));
    await until('it has asked for the names', () => sent().filter(line => line.name === 'places').length > before);
    await ask('answers', [places({what: 'names', setlist: 0, names: Array(128).fill('New Preset')})]);
    await until('the names are there', () => inSheet(`!document.getElementById('next').disabled`));
    await inSheet(`document.getElementById('next').click()`);
    await ask('answers', [places({what: 'ask', ticket: 't', title: 'Really?', lines: [], button: 'Save here'})]);
    await until('it asks', () => inSheet(`!document.getElementById('question').hidden`));
    await inSheet(`document.getElementById('yes').click()`);
    await until('it writes', () => sent().at(-1).value.what === 'go');
  };
  await asks();
  await ask('answers', [places({what: 'done', ok: false, text: 'Look at 003 before you go on.'}), {type: 'problem', text: 'The connection is lost.'}]);
  await until('the loss', async () => await words() === 'The connection is lost.');
  assert.equal(await lies(), true);
  assert.equal(await inSheet(`document.getElementById('note').innerText`), 'Look at 003 before you go on.');
  await inSheet(`document.getElementById('cancel').click()`);
  await until('it has closed', async () => !await lies());
  await ask('sick', '');
  // (what was not answered was not written: nothing to read, and nothing to wait for)
  await asks();
  await ask('sick', 'The connection is lost.');
  await until('it has closed', async () => !await lies());
  await ask('sick', '');
});

const post = message => ask('answers', [{type: 'post', page: 'workbench', message}]);
const notices = () => workbench.evaluate(() => { const box = document.getElementById('toast'); return box.hidden ? [] : [...box.children].map(line => line.textContent); });
const placed = async (number, name) => post({type: 'state', state: {...await workbench.evaluate(() => state), preset: number === null ? null : {setlist: 0, number, name}}});

test('a preset chosen at the Floor is marked in the open list, and the rest of the list stays as it is', async () => {
  const inSheet = code => app.evaluate(({webContents}, text) => webContents.getAllWebContents()
    .find(c => c.getURL().endsWith('/sheet.html')).executeJavaScript(text), code);
  const marked = () => inSheet(`[...document.querySelectorAll('#grid .loaded')].map(row => row.id).join()`);
  await until('a preset', () => app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').enabled), 40000);
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  await until('it is open', () => inSheet(`!document.getElementById('form').hidden`));
  await post({type: 'places', what: 'names', setlist: 0, names: Array.from({length: 128}, (_, n) => 'Preset ' + n)});
  await until('the first mark', async () => await marked() === 'p0');
  await inSheet(`pick(3, {}); pick(5, {shift: true}); act('rename'); pick(4, {}); act('rename'); document.getElementById('name').value = 'Half ty'`);
  await placed(9, 'Preset 9');
  await until('the other mark', async () => await marked() === 'p9');
  assert.deepEqual(await inSheet(`[[...picked], renaming, document.getElementById('name').value]`), [[4], 4, 'Half ty']);
  await inSheet(`back(), back()`);
  await placed(0, 'Made/Up');
});

test('a restore that was stopped is told of once the Floor is there again, once', async () => {
  const told = async () => (await notices()).filter(text => /A restore was stopped/.test(text)).length;
  const files = (running, stopped) => ask('answers', [{type: 'files', running, stopped}]);
  await files(false, true);
  await placed(0, 'Made/Up');
  assert.equal(await told(), 0);                          // (the Floor was there all the time)
  const away = async () => { await placed(null); await ask('sick', 'No Helix Floor found.'); await until('gone', async () => await words() !== ''); };
  await away();
  await placed(0, 'Made/Up');
  await ask('sick', '');
  await until('it is said', async () => await told() === 1);
  assert.match((await notices()).join(), /File > Continue the Stopped Restore/);
  await workbench.evaluate(() => { document.getElementById('toast').hidden = true; });
  await placed(1, 'Other');
  await files(false, true);
  assert.equal(await told(), 0);
  // (the job that the cable ended is over only after the Floor is back)
  await away();
  await files(true, true);
  await placed(0, 'Made/Up');
  await ask('sick', '');
  assert.equal(await told(), 0);
  await files(false, true);
  await until('it is said then', async () => await told() === 1);
  await files(false, false);
});

test('words said close together are all to be read, on the page and in the preset list', async () => {
  await workbench.evaluate(() => { document.getElementById('toast').hidden = true; });
  await ask('answers', ['One thing.', 'Another.', 'Another.'].map(text => ({type: 'post', page: 'workbench', message: {type: 'notice', text}})));
  await until('both', async () => (await notices()).join('|') === 'One thing.|Another.');
  const inSheet = code => app.evaluate(({webContents}, text) => webContents.getAllWebContents()
    .find(c => c.getURL().endsWith('/sheet.html')).executeJavaScript(text), code);
  await app.evaluate(({app: main}) => main.menu.getMenuItemById('presets').click());
  await until('it is open', () => inSheet(`!document.getElementById('form').hidden`));
  await ask('answers', ['One thing.', '3 of 40 ...', '4 of 40 ...'].map(text => ({type: 'post', page: 'workbench', message: {type: 'notice', text}})));
  await until('there too', async () => await inSheet(`[...document.getElementById('note').children].map(line => line.textContent).join('|')`) === 'One thing.|4 of 40 ...');
  await inSheet(`back()`);
});

test('a page that crashed is loaded again and gets everything anew', async () => {
  const alive = () => app.evaluate(({webContents}) => Promise.race([
    webContents.getAllWebContents().find(c => c.getURL().endsWith('/workbench.html')).executeJavaScript('typeof state !== "undefined" && !!state && !!state.preset'),
    new Promise(done => setTimeout(done, 300, false))]).catch(() => false));
  await until('it is there', alive);
  for (let n = 1; n <= 3; n++) {
    await crash(app, '/workbench.html');
    await until('it is there again, ' + n, alive);
  }
  assert.doesNotMatch(await words(), /stopped working/);
  // (one that crashes over and over is left alone, and the window says so)
  await crash(app, '/workbench.html');
  await until('said', async () => /stopped working/.test(await words()));
});

test('closing with changes that are not saved asks, and can be taken back', async () => {
  await answer('showMessageBox', {response: 1});
  const before = (await asked()).length;
  await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].close());
  await until('asked', async () => (await asked()).length === before + 1);
  assert.match((await asked()).at(-1)[1].message, /not saved/);
  assert.equal(await app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows().length), 1);
  await answer('showMessageBox', {response: 0});
  const gone = new Promise(done => app.process().once('exit', done));
  await app.evaluate(({BaseWindow}) => { setTimeout(() => BaseWindow.getAllWindows()[0].close(), 10); });
  await gone;
});
