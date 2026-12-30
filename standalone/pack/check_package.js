'use strict';
// Checks a made package on a made-up Floor. Never a real one: the program is given --fake and HXU_NO_USB.
//   node check_package.js <zip, .tar.gz or program folder> --presets FOLDER --work FOLDER [--hx-edit FOLDER] [--minutes N]
//   node check_package.js <the same> --no-hx-edit --work FOLDER       only what needs neither HX Edit's files nor presets
// The package is unpacked (or copied) under "<work>/with spaces", held against what its build meant to make (packed.js), started with a PATH without Python, looked at, changed and
// closed (on Linux and a Mac with a PATH that has only the few system programs its start file uses); its icon and shortcuts (into folders under --work); then without HX Edit; then the modules it loads only later. --minutes: keeps editing and writes <work>/memory.csv.
// Needs playwright (NODE_PATH, or app/node_modules).
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync, spawnSync} = require('node:child_process');
const {_electron} = require('playwright');
const packed = require('./packed.js');

const args = process.argv.slice(2);
const option = (name, or) => { const at = args.indexOf('--' + name); return at < 0 ? or : args.splice(at, 2)[1]; };
const bareCheck = args.includes('--no-hx-edit') && !!args.splice(args.indexOf('--no-hx-edit'), 1);
const presets = option('presets', process.env.HXU_TEST_PRESETS), minutes = Number(option('minutes', 0));
const hxEdit = option('hx-edit', process.env.HX_EDIT_DIR || 'C:\\Program Files (x86)\\Line6\\HX Edit');
const work = path.resolve(option('work', 'check work')), given = args[0] && path.resolve(args[0]);
if (!given || !presets && !bareCheck) { console.error('usage: node check_package.js <zip or folder> --presets FOLDER --work FOLDER'); process.exit(2); }

const SYSTEM = process.env.SystemRoot || 'C:\\Windows', WINDOWS = process.platform === 'win32', MAC = process.platform === 'darwin';
const base = path.join(work, 'with spaces'), root = path.join(base, MAC ? 'HX Unbound.app' : 'HX Unbound');
const exe = path.join(root, ...(WINDOWS ? ['HX Unbound.exe'] : MAC ? ['Contents', 'MacOS', 'HX Unbound'] : ['hx-unbound']));
const resources = path.join(root, ...(MAC ? ['Contents', 'Resources'] : ['resources']));
const python = path.join(resources, 'python', ...(WINDOWS ? ['python.exe'] : ['bin', 'python3']));
const isHost = p => WINDOWS ? p.name === 'python.exe' : p.line.includes('hxhost');
const fakes = path.join(base, 'made up presets');
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failures++; return ok; };
const sleep = ms => new Promise(done => setTimeout(done, ms));
const until = async (what, probe, ms = 30000) => {
  for (const end = Date.now() + ms; ; await sleep(25)) {
    const found = await probe();
    if (found) return found;
    if (Date.now() > end) throw new Error('not seen in time: ' + what);
  }
};

function unpack() {
  for (const own of ['with spaces', 'local data', 'profile', 'sweep', 'memory.csv']) fs.rmSync(path.join(work, own), {recursive: true, force: true});
  fs.mkdirSync(fakes, {recursive: true});
  if (given.endsWith('.tar.gz')) execFileSync('tar', ['-xzf', given, '-C', base]);
  else if (given.endsWith('.zip') && MAC) execFileSync('ditto', ['-x', '-k', given, base]);
  else if (given.endsWith('.zip')) execFileSync(path.join(SYSTEM, 'System32', 'tar.exe'), ['-xf', given, '-C', base]);
  else fs.cpSync(given, root, {recursive: true, verbatimSymlinks: true});
  const wrong = packed.wrong(root, resources);
  if (!check(!wrong.length, 'it is as its build meant it' + wrong.map(line => '\n     ' + line).join(''))) { console.log('1 FAILED'); process.exit(1); }
  // The made-up Floor is for tests: it is not in the package, it is put beside the host here.
  const fake = path.join(__dirname, '..', 'fakefloor');
  fs.cpSync(fake, path.join(resources, 'app', 'standalone', 'fakefloor'), {recursive: true, filter: at => !at.endsWith('__pycache__')});
  if (!bareCheck) for (const name of fs.readdirSync(presets)) if (/^(\d_\d+\.bin|lists\.json)$/.test(name)) fs.copyFileSync(path.join(presets, name), path.join(fakes, name));
}

// The user's environment without any Python, and with a data folder of the check's own
function environment(data = 'local data') {
  const own = {HXU_OFFSCREEN: '1', HXU_NO_USB: '1'};
  if (!WINDOWS) {
    const bin = path.join(work, 'bin'), home = path.join(work, data);
    fs.mkdirSync(bin, {recursive: true});
    fs.mkdirSync(home, {recursive: true});
    for (const name of ['sh', 'cat', 'dirname', 'readlink', 'stat']) {
      const real = ['/bin/', '/usr/bin/'].map(at => at + name).find(at => fs.existsSync(at));
      if (real && !fs.existsSync(path.join(bin, name))) fs.symlinkSync(real, path.join(bin, name));
    }
    const kept = Object.fromEntries(['DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR', 'TMPDIR', 'LANG', 'LD_LIBRARY_PATH'].filter(name => process.env[name]).map(name => [name, process.env[name]]));
    return {...kept, ...own, PATH: bin, HOME: home, XDG_DATA_HOME: path.join(home, 'share'), XDG_CONFIG_HOME: path.join(home, 'config')};
  }
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^(path|localappdata)$|^(HXU_|PYTHON|VIRTUAL_ENV|ELECTRON_|NODE_)/i.test(name)));
  return {...env, PATH: `${SYSTEM}\\System32;${SYSTEM}`, LOCALAPPDATA: path.join(work, data), ...own};
}

// Every process whose program is under the unpacked folder: [{id, name, mb, line}]
function processes() {
  if (!WINDOWS) {
    const out = execFileSync('ps', ['-axww', '-o', 'pid=,rss=,command='], {encoding: 'utf8'});
    return out.split('\n').map(line => /^\s*(\d+)\s+(\d+)\s+(.*)$/.exec(line)).filter(found => found && found[3].startsWith(base + path.sep))
      .map(([, id, kb, line]) => ({id: Number(id), name: path.basename(line.split(' --')[0]), mb: kb / 1024, line}));
  }
  const script = '$r = $env:CHECK_ROOT; @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ' +
    "$_.ExecutablePath.StartsWith($r, 'OrdinalIgnoreCase') } | ForEach-Object { @{id=$_.ProcessId; name=$_.Name; mb=$_.WorkingSetSize/1MB; line=$_.CommandLine} }) | ConvertTo-Json -Compress";
  const out = execFileSync(path.join(SYSTEM, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoProfile', '-Command', script],
                           {env: {...process.env, CHECK_ROOT: work + path.sep}, encoding: 'utf8'}).trim();
  return out ? [].concat(JSON.parse(out)) : [];
}

const stop = each => { if (WINDOWS) spawnSync(path.join(SYSTEM, 'System32', 'taskkill.exe'), ['/PID', String(each.id), '/F']); else try { process.kill(each.id, 'SIGKILL'); } catch (_) { /* gone */ } };

async function start(editFolder, data) {
  const began = Date.now();
  const app = await _electron.launch({executablePath: exe, env: environment(data), cwd: base, timeout: 60000,
                                      args: ['--fake=' + fakes, '--hx-edit=' + editFolder, '--user-data-dir=' + path.join(work, 'profile')]});
  const page = file => until(file, () => app.windows().find(p => p.url().endsWith('/' + file)));
  return {app, page, began};
}

async function close(app) {
  await app.close();
  let left = [];
  for (let n = 0; n < 10 && (left = processes()).length; n++) await sleep(500);
  check(!left.length, 'closed, no process of the program left' + (left.length ? ': ' + left.map(p => `${p.name} ${p.id}`).join(', ') : ''));
  for (const each of left) stop(each);                    // (ours, by their folder)
}

const ask = (page, name, value) => page.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
const first = page => page.evaluate(() => { const b = state.blocks.find(x => isChain(x) && model(x) && model(x).bypass); return b && {dsp: b.dsp, id: b.id, enabled: b.enabled}; });
const enabled = (page, block, value) => page.waitForFunction(([b, v]) => state.blocks.some(x => x.dsp === b.dsp && x.id === b.id && x.enabled === v),
                                                              [block, value], {timeout: 8000});
const shown = (page, number) => page.waitForFunction(n => window.words = window.words || (t => t.replace(/\s+/g, ' ').trim()), null)
  .then(() => page.waitForFunction(n => typeof state !== 'undefined' && state && state.preset && (n === null || state.preset.number === n)
                                                          && words(document.querySelector('#presetButton').innerText).includes(words(state.preset.name)), number, {timeout: 60000}));

async function change(page) {
  const block = await first(page);
  if (!block) return false;
  await ask(page, 'set', {dsp: block.dsp, id: block.id, key: '@enabled', value: !block.enabled, phase: 'single'});
  await enabled(page, block, !block.enabled);
  await ask(page, 'undo', null);
  await enabled(page, block, block.enabled);
  return true;
}

// A knob of some block of this preset: chosen, turned, seen, undone
async function turn(page) {
  const blocks = await page.evaluate(() => state.blocks.filter(isChain).map(b => ({dsp: b.dsp, id: b.id})));
  for (const block of blocks) {
    await ask(page, 'select', block);
    await page.waitForFunction(b => state.selected && state.selected.dsp === b.dsp && state.selected.id === b.id, block, {timeout: 8000});
    const knob = await page.evaluate(() => {
      const b = current(), m = b && model(b);
      const p = m && (m.params || []).find(p => typeof p.min === 'number' && typeof p.max === 'number' && p.max > p.min && !p.sync && p.id !== 'Index'
                                             && Number.isFinite(state.values[p.id]));
      return p && {key: p.id, from: state.values[p.id], to: state.values[p.id] === p.min ? p.max : p.min};
    });
    if (!knob) continue;
    const now = value => page.waitForFunction(([k, v]) => Math.abs(state.values[k] - v) <= 1e-4 * Math.max(1, Math.abs(v)), [knob.key, value], {timeout: 8000});
    await ask(page, 'set', {...block, key: knob.key, value: knob.to, phase: 'single'});
    await now(knob.to);
    await ask(page, 'undo', null);
    await now(knob.from);
    return true;
  }
  return false;
}

const numbers = () => fs.readdirSync(fakes).map(n => /^0_(\d+)\.bin$/.exec(n)).filter(Boolean).map(m => Number(m[1])).sort((a, b) => a - b);

async function soak(app, page) {
  const log = path.join(work, 'memory.csv'), all = numbers(), end = Date.now() + minutes * 60000, began = Date.now();
  fs.writeFileSync(log, 'seconds,rounds,window_mb,host_mb,window_private_mb,private_mb_by_process\n');
  let rounds = 0, next = 0, seen = [];
  while (Date.now() < end) {
    await ask(page, 'preset', {setlist: 0, number: all[rounds % all.length]});
    await shown(page, all[rounds % all.length]).catch(async error => {
      const at = await page.evaluate(() => [state.preset && state.preset.number, state.preset && state.preset.name, document.querySelector('#presetButton').innerText, state.changed]);
      const said = await app.evaluate(({app: main}) => main.problems.slice(-6));
      throw new Error(`preset ${all[rounds % all.length]} not shown (round ${rounds}): page ${JSON.stringify(at)}; ${said.join(' | ')}; ${error.message}`);
    });
    await change(page);
    rounds++;
    if (Date.now() >= next) {
      const metrics = await app.evaluate(({app: main}) => main.getAppMetrics().map(m => [m.type, m.memory.workingSetSize / 1024, (m.memory.privateBytes || 0) / 1024]));
      const window = metrics.reduce((sum, m) => sum + m[1], 0), own = metrics.reduce((sum, m) => sum + m[2], 0);
      const each = metrics.map(([type, , mb]) => `${type}=${mb.toFixed(0)}`).join(' ');
      const host = processes().filter(isHost).reduce((sum, p) => sum + p.mb, 0);
      seen.push([window, host]);
      fs.appendFileSync(log, `${Math.round((Date.now() - began) / 1000)},${rounds},${window.toFixed(1)},${host.toFixed(1)},${own.toFixed(1)},${each}\n`);
      next = Date.now() + 30000;
    }
  }
  const mb = ([w, h]) => `window ${w.toFixed(0)} MB, host ${h.toFixed(0)} MB`;
  check(rounds > 0, `${rounds} rounds of preset, change and undo in ${minutes} min; first ${mb(seen[0])}; last ${mb(seen[seen.length - 1])}; ${log}`);
}

async function good(label, long) {
  const {app, page, began} = await start(hxEdit);
  try {
    const workbench = await page('workbench.html');
    await shown(workbench, null);
    check(true, `${label}: a preset on the screen after ${((Date.now() - began) / 1000).toFixed(1)} s`);
    const host = processes().filter(isHost);
    check(host.length === 1 && host[0].line.includes('--fake='), 'its host is the package\'s own Python, on the made-up Floor');
    if (fs.existsSync(path.join(resources, 'app', 'art'))) {
      const wide = await workbench.evaluate(() => Promise.all(['full.focus.example/io_input.png', 'plates.focus.example/stage.png'].map(at =>
        new Promise(done => { const image = new Image(); image.onload = () => done(image.naturalWidth); image.onerror = () => done(0); image.src = 'https://' + at; }))));
      check(wide.every(width => width > 400), 'the large pictures are there: ' + wide.join(', ') + ' wide');
    }
    check(await change(workbench), 'a block switched off or on, and undone');
    check(await turn(workbench), 'a knob turned, and undone');
    const other = numbers()[1];
    if (other !== undefined) { await ask(workbench, 'preset', {setlist: 0, number: other}); await shown(workbench, other); check(true, 'another preset loaded'); }
    if (long) await soak(app, workbench);
    const problems = await app.evaluate(({app: main}) => main.problems.filter(p => !/^\[host\] (INFO|WARNING)/.test(p)));
    check(!problems.length, 'nothing went wrong' + (problems.length ? ': ' + problems.slice(0, 5).join(' | ') : ''));
    check(await app.evaluate(({app: main}) => main.getVersion()) === require('../app/package.json').version, 'the version is app/package.json\'s');
  } finally { await close(app); }
}

// The icon in the exe, and the File menu's shortcuts, written into folders of the check's own and never the user's
async function shortcutsAndIcon() {
  if (MAC) return check(fs.existsSync(path.join(resources, 'hx-unbound.icns')), 'the app has its own icon');
  if (!WINDOWS) return entriesOnLinux();
  const drawn = spawnSync(python,
    ['-B', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import icon; sys.exit(icon.images()[48] not in open(sys.argv[2], "rb").read())', __dirname, exe], {env: environment()});
  check(drawn.status === 0, 'the exe has the program\'s own icon');
  const places = {desktop: path.join(base, 'made up desktop'), startMenu: path.join(base, 'made up start menu')};
  for (const folder of Object.values(places)) fs.mkdirSync(folder, {recursive: true});
  const {app, page} = await start(hxEdit);
  try {
    await shown(await page('workbench.html'), null);
    const links = await app.evaluate(async ({app: main, shell}, folders) => {
      main.shortcutPlaces = () => folders;
      main.dialogs = {...main.dialogs, showMessageBox: async () => ({response: 0})};
      main.menu.getMenuItemById('shortcuts').click();
      const found = [];
      for (const folder of [folders.startMenu, folders.desktop]) {
        const file = folder + '\\HX Unbound.lnk';
        for (let n = 0; n < 200; n++) {
          try { found.push(shell.readShortcutLink(file).target); break; } catch { await new Promise(done => setTimeout(done, 25)); }
        }
      }
      return found;
    }, places);
    check(links.length === 2 && links.every(target => path.resolve(target).toLowerCase() === exe.toLowerCase()),
          'the File menu makes a start menu and a desktop shortcut that start this program: ' + JSON.stringify(links.map(l => path.basename(l))));
  } finally { await close(app); }
}

async function entriesOnLinux() {
  check(fs.readFileSync(path.join(root, 'hx-unbound.png')).subarray(1, 4).toString() === 'PNG', 'the program has its own icon');
  const places = {desktop: path.join(base, 'made up desktop'), startMenu: path.join(base, 'made up menu')};
  const {app, page} = await start(hxEdit);
  try {
    await shown(await page('workbench.html'), null);
    await app.evaluate(({app: main}, folders) => {
      main.shortcutPlaces = () => folders;
      main.dialogs = {...main.dialogs, showMessageBox: async () => ({response: 0})};
      main.menu.getMenuItemById('shortcuts').click();
    }, places);
    for (const folder of Object.values(places)) {
      const text = await until('a desktop entry', () => { try { return fs.readFileSync(path.join(folder, 'hx-unbound.desktop'), 'utf8'); } catch (_) { return ''; } });
      check(text.includes(`Exec="${exe}"`), 'the File menu makes a desktop entry that starts this program: ' + path.basename(folder));
    }
    const said = await app.evaluate(async ({app: main}) => {
      let box;
      main.dialogs = {...main.dialogs, showMessageBox: async (_window, options) => { box = options; return {response: 1}; }};
      main.menu.getMenuItemById('usb').click();
      for (let n = 0; n < 200 && !box; n++) await new Promise(done => setTimeout(done, 25));
      return box && box.detail;
    });
    const command = `sudo sh '${path.join(root, 'allow-floor.sh')}'`;
    check(said && said.includes(command) && fs.existsSync(path.join(root, 'allow-floor.sh')), 'the Help menu shows the command that lets it at a Floor');
  } finally { await close(app); }
}

async function withoutHxEdit() {
  const {app, page} = await start(path.join(base, 'no HX Edit here'), 'no copy yet');       // (a start before may have made one)
  try {
    const first = await page('first.html');
    const said = await until('the first page', () => first.evaluate(() => document.getElementById('why').textContent));
    check(await first.locator('#download').isVisible() && await first.locator('#choose').isVisible(), `without HX Edit the first page says: "${said}"`);
  } finally { await close(app); }
}

(async () => {
  unpack();
  if (!bareCheck) {
    await good('first start', false);
    await good('second start', minutes > 0);
    await shortcutsAndIcon();
  }
  await withoutHxEdit();
  const swept = spawnSync(python, ['-B', path.join(__dirname, 'sweep.py'), resources, path.join(work, 'sweep')], {env: environment(), encoding: 'utf8', cwd: base});
  for (const line of swept.stdout.split(/\r?\n/).filter(l => l.startsWith('note '))) console.log(line);
  check(swept.status === 0, 'what is loaded only later is all there, with its own Python: ' + (swept.stdout.replace(/^note .*\r?\n/gm, '') + swept.stderr).trim().slice(-1500));
  console.log(failures ? `${failures} FAILED` : 'all ok');
  process.exit(failures ? 1 : 0);
})().catch(error => {
  console.log('FAIL ' + error.stack);
  for (const each of processes()) stop(each);
  process.exit(1);
});
