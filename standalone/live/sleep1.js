// node sleep1.js APPFOLDER OUTFOLDER HOSTJSON PYTHON SECONDS... : the program and all it started frozen for some seconds, as the PC's
// sleep does it, and what works after each. The Floor stays on. Edit buffer only; it ends on the preset it began with, as stored.
'use strict';
const path = require('path'), fs = require('fs'), {execFile} = require('child_process');
const [, , APP, OUT, HOST, PYTHON, ...SECONDS] = process.argv;
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: HOST};
  delete env.ELECTRON_RUN_AS_NODE;
  fs.mkdirSync(OUT, {recursive: true});
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(OUT, 'profile')], cwd: APP, env});
  let bad = 0, log = '';
  app.process().stderr.on('data', d => { log += d; });
  const step = async (name, run) => {
    const from = Date.now();
    try { const said = await run(); console.log('ok  ', name, (Date.now() - from) + ' ms', said || ''); }
    catch (e) { bad++; console.log('FAIL', name, String(e.message).split('\n')[0].slice(0, 200), knob); }
  };
  const page = async file => {
    for (const end = Date.now() + 15000; Date.now() < end; await new Promise(d => setTimeout(d, 50))) {
      const found = app.windows().find(p => p.url().endsWith(file));
      if (found) return found;
    }
    throw Error('no ' + file);
  };
  const ask = (p, name, value) => p.evaluate(t => window.chrome.webview.postMessage(t), JSON.stringify({name, value}));
  const until = (p, check, arg, ms = 15000) => p.waitForFunction(check, arg, {timeout: ms, polling: 50});
  let w, home, knob = '';
  try {
    w = await page('workbench.html'); const panel = await page('status.html');
    await until(w, () => typeof state !== 'undefined' && state && state.preset && state.blocks.length);
    if (await w.evaluate(() => state.changed === true)) throw Error('the preset has changes that are not saved: save or reload it first');
    home = await w.evaluate(() => state.preset.number);
    const chain = () => w.evaluate(() => JSON.stringify(state.blocks.map(b => [b.dsp, b.id, b.model, b.bypassed ?? b.enabled])));
    app.on('window', p => p.on('crash', () => console.log('     crashed:', p.url().split('/').pop())));
    for (const p of app.windows()) p.on('crash', () => console.log('     crashed:', p.url().split('/').pop()));
    const before = await chain(), pid = await app.evaluate(() => process.pid);
    const block = await w.evaluate(() => { const b = state.blocks.find(b => /^HD2_(Amp|Preamp|Drive|Dist)/.test(b.model)); return {dsp: b.dsp, id: b.id}; });
    for (const seconds of SECONDS) {
      await step(`frozen for ${seconds} s`, () => new Promise((good, wrong) =>
        execFile(PYTHON, ['-B', path.join(__dirname, 'freeze.py'), String(pid), seconds], (e, out) => e ? wrong(e) : good(out.trim()))));
      // (it finds the link silent and makes a new one; what is asked in that second is lost, as with a cable pulled)
      await new Promise(d => setTimeout(d, 6000));
      await step('the window has the Floor, and no problem is said', async () => {
        await until(panel, () => !document.getElementById('text').innerText.trim(), undefined, 40000);
        await until(w, () => state && state.preset && state.blocks.length);
        if (await chain() !== before) throw Error('another chain');
      });
      await step('a knob moves on the Floor, one Undo puts it back', async () => {
        await ask(w, 'select', block);
        await until(w, id => state.selected && state.selected.id === id && Object.values(state.values).some(v => typeof v === 'number'), block.id);
        const [key, was] = await w.evaluate(() => Object.entries(state.values).find(([, v]) => typeof v === 'number' && v <= 1));
        knob = `${key} was ${was}`;
        const to = was > 0.5 ? was - 0.2 : was + 0.2;
        await ask(w, 'set', {...block, key, value: to, phase: 'single'});
        await until(w, ([k, v]) => Math.abs(state.values[k] - v) < 1e-3, [key, to]).catch(async e => { throw Error('the knob does not move: ' + await w.evaluate(k => state.values[k], key)); });
        await ask(w, 'undo');
        await until(w, ([k, v]) => Math.abs(state.values[k] - v) < 1e-3, [key, was]);
        return knob;
      });
      await step('another preset loads, and the first again', async () => {
        await ask(w, 'preset', {setlist: 0, number: home + 1});
        await until(w, n => state.preset.number === n && state.blocks.length, home + 1);
        await ask(w, 'preset', {setlist: 0, number: home});
        await until(w, n => state.preset.number === n && state.blocks.length, home);
        if (await chain() !== before) throw Error('another chain');
      });
    }
  } catch (e) { bad++; console.log('FAIL', e.message.split('\n')[0]); }
  await Promise.race([app.close(), new Promise(d => setTimeout(d, 8000))]);
  if (bad) console.log(log.slice(-1500));
  console.log(bad ? bad + ' FAILED' : 'all ok');
  process.exit(bad ? 1 : 0);
})();
