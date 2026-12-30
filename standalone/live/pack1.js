'use strict';
// LIVE, on the real Floor (HX Edit and other editors closed): the packaged program sees the loaded preset, switches one block
// and undoes it, closes. Nothing is stored. The window is shown off the screen.
//   node live/pack1.js "<...>\HX Unbound\HX Unbound.exe" <empty folder for a profile>      (NODE_PATH with playwright)
const {_electron} = require('playwright');

const [exe, profile] = process.argv.slice(2);
if (!exe || !profile) { console.error('usage: node pack1.js <HX Unbound.exe> <profile folder>'); process.exit(2); }
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failed++; };
const ask = (page, name, value) => page.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
const enabled = (page, b, value) => page.waitForFunction(([x, v]) => state.blocks.some(y => y.dsp === x.dsp && y.id === x.id && y.enabled === v),
                                                         [b, value], {timeout: 8000});

(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.HXU_NO_USB;
  const began = Date.now();
  const app = await _electron.launch({executablePath: exe, args: ['--user-data-dir=' + profile], env, timeout: 60000});
  try {
    let page;
    while (!(page = app.windows().find(p => p.url().endsWith('/workbench.html')))) await new Promise(d => setTimeout(d, 50));
    await page.waitForFunction(() => typeof state !== 'undefined' && state && state.preset, null, {timeout: 30000});
    check(true, `the Floor's preset after ${((Date.now() - began) / 1000).toFixed(1)} s: ${await page.evaluate(() => state.preset.name)}`);
    const block = await page.evaluate(() => { const b = state.blocks.find(x => isChain(x) && model(x) && model(x).bypass); return b && {dsp: b.dsp, id: b.id, enabled: b.enabled}; });
    if (!block) check(false, 'no block with a bypass in this preset: load another and run again');
    else {
      await ask(page, 'set', {dsp: block.dsp, id: block.id, key: '@enabled', value: !block.enabled, phase: 'single'});
      try {
        await enabled(page, block, !block.enabled);
        check(true, 'a block switched (look at the Floor)');
      } finally {                                       // (put back also when the switch was not seen)
        if (await page.evaluate(([x]) => state.blocks.some(y => y.dsp === x.dsp && y.id === x.id && y.enabled !== x.enabled), [block])) await ask(page, 'undo', null);
        await enabled(page, block, block.enabled);
        check(true, 'and undone');
      }
    }
  } catch (error) { check(false, error.message); }
  await app.close();
  console.log(failed ? `${failed} FAILED` : 'all ok');
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message); process.exit(1); });
