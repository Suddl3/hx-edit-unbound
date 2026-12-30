// node restart1.js APPFOLDER OUTFOLDER HOSTJSON [--fake] : the Floor goes away and comes back while the editor runs. Edit
// buffer only: nothing is stored, and it ends on the preset it began with. It refuses to start on a preset with changes.
// It asks you to switch the Floor off (or pull the USB cable) and on again. --fake: HOSTJSON is cut_host.py's, and the script
// pulls the made-up cable itself; every step is the same.
const path = require('path'), fs = require('fs');
const [, , APP, OUT, HOST, MODE] = process.argv;
const fake = MODE === '--fake';
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));

(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: HOST};
  delete env.ELECTRON_RUN_AS_NODE;
  fs.mkdirSync(OUT, {recursive: true});
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(OUT, 'profile')], cwd: APP, env});
  let log = '';
  app.process().stderr.on('data', d => { log += d; });
  let bad = 0;
  const step = async (name, run) => {
    const from = Date.now();
    try { const said = await run(); console.log('ok  ', name, (Date.now() - from) + ' ms', typeof said === 'string' ? said : ''); }
    catch (e) { bad++; console.log('FAIL', name, String(e.message).split('\n')[0].slice(0, 160)); }
  };
  const page = async file => {
    const end = Date.now() + 15000;
    for (;;) {
      const found = app.windows().find(p => p.url().endsWith(file));
      if (found) return found;
      if (Date.now() > end) throw Error('no ' + file);
      await new Promise(d => setTimeout(d, 50));
    }
  };
  const ask = (p, name, value) => p.evaluate(t => window.chrome.webview.postMessage(t), JSON.stringify({name, value}));
  const until = (p, check, arg, ms = 8000) => p.waitForFunction(check, arg, {timeout: ms, polling: 20});
  try {
    const w = await page('workbench.html'), panel = await page('status.html');
    const panelSays = () => panel.locator('#text').innerText();
    await step('state on the page', () => until(w, () => typeof state !== 'undefined' && state && state.preset && state.blocks.length));
    const at = await w.evaluate(() => state.preset);
    if (await w.evaluate(() => state.changed === true)) throw Error('the preset has changes that are not saved: save or reload it first');
    await step('nothing is wrong in the window', async () => { if (await panelSays()) throw Error(await panelSays()); });
    const block = await w.evaluate(() => { const b = state.blocks.find(b => /^HD2_(Amp|Preamp|Drive|Dist)/.test(b.model)); return b && {dsp: b.dsp, id: b.id}; });
    if (!block) throw Error('this preset has no amp or drive block: pick another');
    await ask(w, 'select', block);
    await until(w, id => state.selected && state.selected.id === id && Object.values(state.values).some(v => typeof v === 'number'), block.id);
    const key = await w.evaluate(() => Object.keys(state.values).find(k => typeof state.values[k] === 'number' && state.values[k] <= 1));
    const was = await w.evaluate(k => state.values[k], key);
    const set = (value, phase) => ask(w, 'set', {...block, key, value, phase});
    await step('a drag begins', async () => { await set(0.2, 'begin'); await set(0.25, 'move'); await until(w, k => Math.abs(state.values[k] - 0.25) < 1e-3, key); });
    console.log('\n>>> NOW switch the Floor off, or pull its USB cable (60 s)\n');
    if (fake) await ask(w, 'cut', 4);
    await step('the drag goes on until the Floor is gone, and the window says why', async () => {
      const end = Date.now() + 60000;
      for (let n = 0; !(await panelSays()); n++) {
        if (Date.now() > end) throw Error('the window never said it');
        await set(0.25 + (n % 20) / 100, 'move');
        await new Promise(d => setTimeout(d, 200));
      }
      return await panelSays();
    });
    console.log('\n>>> NOW switch it on again / put the cable back (180 s)\n');
    await step('it comes back by itself', async () => {
      const end = Date.now() + 180000;
      while (await panelSays()) {
        if (Date.now() > end) throw Error('still: ' + await panelSays());
        await new Promise(d => setTimeout(d, 200));
      }
      await until(w, () => state.preset && state.blocks.length, undefined, 30000);
      return 'preset ' + await w.evaluate(() => state.preset.number) + ', changed ' + await w.evaluate(() => state.changed);
    });
    const shown = async () => {
      await ask(w, 'select', block);
      await until(w, ([id, k]) => state.selected && state.selected.id === id && k in state.values, [block.id, key]);
      return w.evaluate(k => state.values[k], key);
    };
    await step('the rest of the old drag changes nothing', async () => {
      const before = await shown();
      await set(0.91, 'move');
      await set(0.92, 'end');
      await w.waitForTimeout(800);
      const after = await shown();
      if (after !== before) throw Error(`${before} became ${after}`);
    });
    await step('a knob works again', async () => {
      await ask(w, 'select', block);
      await until(w, id => state.selected && state.selected.id === id, block.id);
      await set(0.55, 'single');
      await until(w, k => Math.abs(state.values[k] - 0.55) < 1e-3, key);
    });
    await step('back on the preset it began with, not changed', async () => {
      // (away and back: the preset is read from storage again, so what was changed here is gone)
      await ask(w, 'preset', at.number < 127 ? 'next' : 'previous');
      await until(w, n => state.preset && state.preset.number !== n, at.number);
      await ask(w, 'preset', {setlist: at.setlist, number: at.number});
      await until(w, n => state.preset && state.preset.number === n && state.changed === false, at.number);
      await ask(w, 'select', block);
      await until(w, ([id, k]) => state.selected && state.selected.id === id && k in state.values, [block.id, key]);
      const now = await w.evaluate(k => state.values[k], key);
      if (Math.abs(now - was) > 1e-3) throw Error(`${key} is ${now}, was ${was}`);
    });
    await w.screenshot({path: path.join(OUT, 'r1.png')});
    console.log('problems', JSON.stringify(await app.evaluate(({app: m}) => m.problems)).slice(0, 900));
  } catch (e) {
    bad++;
    console.log('FAIL', String(e.message).split('\n')[0]);
  } finally {
    const closed = app.close();
    await Promise.race([closed, new Promise(d => setTimeout(d, 6000))]);
    console.log(bad ? bad + ' FAILED' : 'all ok');
    process.exit(bad ? 1 : 0);
  }
})().catch(e => { console.error(String(e).slice(0, 500)); process.exit(2); });
