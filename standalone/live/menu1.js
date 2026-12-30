// node menu1.js APPFOLDER OUTFOLDER HOSTJSON [--fake] : the menu bar and its windows in the whole program. Edit buffer only: Save As and
// Paste are asked and cancelled, nothing is stored. Refuses a preset with changes; ends on the preset it began with. --fake: HOSTJSON
// is the host with --fake, whose Floor is made up: then Save As and Paste are also confirmed.
const path = require('path'), fs = require('fs');
const [, , APP, OUT, HOST, MODE] = process.argv;
const fake = MODE === '--fake' && JSON.parse(HOST).includes('--fake');
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));

(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1', HXU_HOST: HOST};
  delete env.ELECTRON_RUN_AS_NODE;
  fs.mkdirSync(OUT, {recursive: true});
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + path.join(OUT, 'profile')], cwd: APP, env});
  let bad = 0;
  const step = async (name, run) => {
    const from = Date.now();
    try { const said = await run(); console.log('ok  ', name, (Date.now() - from) + ' ms', typeof said === 'string' ? said : ''); }
    catch (e) { bad++; console.log('FAIL', name, String(e.message).split('\n')[0].slice(0, 200)); }
  };
  const page = async file => {
    for (const end = Date.now() + 15000; ;) {
      const found = app.windows().find(p => p.url().endsWith(file));
      if (found) return found;
      if (Date.now() > end) throw Error('no ' + file);
      await new Promise(d => setTimeout(d, 50));
    }
  };
  const until = (p, check, arg, ms = 10000) => p.waitForFunction(check, arg, {timeout: ms, polling: 20});
  const ask = (p, name, value) => p.evaluate(t => window.chrome.webview.postMessage(t), JSON.stringify({name, value}));
  const choose = id => app.evaluate(({app: m}, i) => m.menu.getMenuItemById(i).click(), id);
  const picture = async (p, name) => fs.writeFileSync(path.join(OUT, name), await p.screenshot());
  try {
    const w = await page('workbench.html'), s = await page('sheet.html');
    await step('a preset', () => until(w, () => typeof state !== 'undefined' && state && state.preset && state.presets && state.blocks.length, undefined, 20000));
    if (await w.evaluate(() => state.changed === true)) throw Error('the preset has changes that are not saved: save or reload it first');
    const at = await w.evaluate(() => state.preset);
    const chain = () => w.evaluate(() => JSON.stringify(state.blocks.filter(b => b.id.startsWith('block')).map(b => [b.dsp, b.path, b.position, b.model])));
    const start = await chain();
    const block = await w.evaluate(() => { const b = state.blocks.find(b => b.id.startsWith('block') && !/NAMA2Full|NAMEngine|Looper/.test(b.model)); return b && {dsp: b.dsp, id: b.id}; });
    if (!block) throw Error('no block to copy: pick another preset');
    await step('a block is picked', async () => {
      await ask(w, 'select', block);
      await until(w, id => state.selected && state.selected.id === id, block.id);
    });
    await step('Ctrl+X takes the block away', async () => { await w.keyboard.press('Control+x'); await until(w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n, JSON.parse(start).length - 1); });
    await step('Undo from the menu brings it back', async () => { await choose('undo'); await until(w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n, JSON.parse(start).length); });
    if (await chain() !== start) { bad++; console.log('FAIL the chain is not as before'); }
    await step('Clear All Blocks, and undo', async () => {
      await choose('clearAll');
      await until(w, () => !state.blocks.some(b => b.id.startsWith('block')));
      await w.keyboard.press('Control+z');
      await until(w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n, JSON.parse(start).length);
    });
    await step('Save As: the question names the place; cancelled', async () => {
      await choose('saveAs');
      await until(s, () => names && document.querySelectorAll('#place option').length === 128);
      await picture(s, 'saveas.png');
      await s.locator('#place').selectOption(String(at.number));
      await s.locator('#next').click();
      await until(s, () => stage === 'asked');
      await picture(s, 'question.png');
      const said = await s.locator('#lines').innerText();
      await s.locator('#no').click();
      await s.keyboard.press('Escape');
      return said.replace(/\s+/g, ' ');
    });
    await step('the preset list: two copied, the question for a paste, cancelled', async () => {
      await choose('presets');
      await until(s, () => document.querySelectorAll('#grid div').length === 128);
      const to = at.number < 64 ? 100 : 10;
      await s.locator('#grid div[data-place="0"]').click();
      await s.locator('#grid div[data-place="1"]').click({modifiers: ['Shift']});
      await s.keyboard.press('Control+c');
      await s.locator(`#grid div[data-place="${to}"]`).click();
      await picture(s, 'list.png');
      await s.keyboard.press('Control+v');
      await until(s, () => stage === 'asked' || document.getElementById('note').className === 'bad');
      const said = await s.locator('main:not([hidden])').innerText();
      await s.keyboard.press('Escape');
      await s.keyboard.press('Escape');
      await until(s, () => !kind);
      return said.replace(/\s+/g, ' ').slice(0, 300);
    });
    await step('back on the first preset, not changed', async () => {
      // (away and back: it is read from storage again)
      await ask(w, 'preset', at.number < 127 ? 'next' : 'previous');
      await until(w, n => state.preset && state.preset.number !== n, at.number);
      await ask(w, 'preset', {setlist: at.setlist, number: at.number});
      await until(w, n => state.preset && state.preset.number === n && state.changed === false, at.number);
      if (await chain() !== start) throw Error('the chain is not as before');
    });
    if (fake) {
      const free = 90, yes = async () => { await until(s, () => stage === 'asked'); await s.locator('#yes').click(); };
      await step('Save As, confirmed: the pages are on the new place, saved, with their undo', async () => {
        await w.waitForTimeout(2600);                         // (WORKBENCH_LOAD_SETTLE_MS: what comes sooner the page counts to the load)
        await ask(w, 'select', block);
        await until(w, id => state.selected && state.selected.id === id, block.id);
        await w.keyboard.press('Control+x');
        await until(w, () => state.undo === true && unsaved());
        await w.keyboard.press('Control+Shift+S');
        await until(s, () => names);
        await s.locator('#place').selectOption(String(free));
        await s.locator('#name').fill('Saved As');
        await s.locator('#next').click();
        await yes();
        await until(s, () => !kind);
        await until(w, n => state.preset.number === n && state.preset.name === 'Saved As' && state.presets[n] === 'Saved As' && state.changed === false, free);
        await until(w, () => !unsaved() && state.undo === true);
        await until(w, () => /Saved As/.test(document.getElementById('presetButton').innerText));
        await w.keyboard.press('Control+z');
        await until(w, n => state.blocks.filter(b => b.id.startsWith('block')).length === n && unsaved(), JSON.parse(start).length);
      });
      await step('a paste, confirmed: the list has the new name', async () => {
        await choose('presets');
        await until(s, () => names);
        await s.locator(`#grid div[data-place="${free}"]`).click();
        await s.keyboard.press('Control+c');
        await s.locator(`#grid div[data-place="${free + 1}"]`).click();
        await s.keyboard.press('Control+v');
        await yes();
        await until(s, n => stage === '' && document.querySelector(`#p${n} b`).textContent === 'Saved As', free + 1);
        await s.keyboard.press('Escape');
        await until(w, n => state.presets[n] === 'Saved As', free + 1);
      });
    }
    await picture(w, 'workbench.png');
    console.log('problems', JSON.stringify(await app.evaluate(({app: m}) => m.problems)).slice(0, 900));
  } catch (e) {
    bad++;
    console.log('FAIL', String(e.message).split('\n')[0]);
  } finally {
    await Promise.race([app.close(), new Promise(d => setTimeout(d, 6000))]);
    console.log(bad ? bad + ' FAILED' : 'all ok');
    process.exit(bad ? 1 : 0);
  }
})().catch(e => { console.error(String(e).slice(0, 500)); process.exit(2); });
