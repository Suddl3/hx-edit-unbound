'use strict';
// LIVE, STORAGE: "Update your Floor" of the packaged program on the real Floor: every picture and the look. About 75 minutes.
//   node live/send1.js PROGRAMFOLDER OUT LIVEJSON [--send]        OUT/local/HX Edit NAM: a copy of the player's own (settings, library, art).
// Without --send it only says what the page offers. A send that was cut off goes on when this is run again with the same OUT.
const path = require('path'), fs = require('fs');
const argv = process.argv.slice(2), SEND = argv.includes('--send');
const [ROOT, OUT, LIVE] = argv.filter(a => !a.startsWith('--'));
const {_electron} = require('playwright');
const began = Date.now(), say = text => console.log(new Date().toTimeString().slice(0, 8) + '  ' + text);
const wait = ms => new Promise(done => setTimeout(done, ms));
(async () => {
  const env = Object.fromEntries(Object.entries(process.env).filter(([n]) => !/^(path|localappdata)$|^(HXU_|PYTHON|VIRTUAL_ENV|ELECTRON_|NODE_)/i.test(n)));
  Object.assign(env, {PATH: 'C:\\Windows\\System32;C:\\Windows', LOCALAPPDATA: path.join(OUT, 'local'), HXU_OFFSCREEN: '1'});
  const app = await _electron.launch({executablePath: path.join(ROOT, 'HX Unbound.exe'), cwd: ROOT, env, timeout: 60000,
                                      args: ['--hx-edit=' + process.env.HX_EDIT_DIR, '--user-data-dir=' + path.join(OUT, 'profile')]});
  await app.evaluate(({app: main}, live) => {
    main.said = [];
    main.dialogs = {showMessageBox: async (_, o) => { main.said.push((o.message || '') + ' ' + (o.detail || '')); return {response: 0}; },
                    showOpenDialog: async () => { main.said.push('chosen: the developer file'); return {canceled: false, filePaths: [live]}; },
                    showSaveDialog: async () => ({canceled: true})};
  }, LIVE);
  let w; for (let n = 0; n < 100 && !w; n++) { w = app.windows().find(p => p.url().endsWith('/workbench.html')); await wait(200); }
  await w.waitForFunction(() => typeof state !== 'undefined' && state && state.preset && state.blocks.length, undefined, {timeout: 60000});
  const start = began / 1000 - 5;
  await w.waitForFunction(t => floorNow && ((floorNow.connection || {}).last || {}).at > t && !floorNow.within, start, {timeout: 90000});
  const text = () => w.evaluate(() => document.getElementById('tool').innerText.replace(/\s+/g, ' '));
  const said = () => w.evaluate(() => ((floorNow || {}).said || {}).text || '');
  await w.locator('#rail button', {hasText: 'Floor look'}).click();
  await w.locator('#tool button', {hasText: /^Art packs$/}).click();
  await wait(1500);
  say('the page: ' + (await text()).slice(0, 1800));
  say('buttons: ' + JSON.stringify(await w.locator('#tool button:visible').allInnerTexts()));
  say('floor: ' + JSON.stringify(await w.evaluate(() => ({ready: floorNow.ready, missing: floorNow.missing, headline: floorNow.headline, follow: floorNow.follow, last: floorNow.connection.last}))).slice(0, 900));
  await w.screenshot({path: path.join(OUT, 'before.png')});
  let good = true;
  if (SEND) {
    let words = '', shown = 0;
    const press = async () => {
      await w.evaluate(() => ask('floor', {do: 'send'}));        // (what its button asks: the button's words change with the state)
      await wait(3000);
    };
    await press();
    for (let asks = 0; asks < 3 && !(await w.evaluate(() => !!floorNow.within)); asks++) { say('said: ' + await said() + ' | ' + JSON.stringify(await app.evaluate(({app: main}) => main.said.splice(0)))); await press(); }
    for (let idle = 0; idle < 4;) {
      const now = await said(), at = Date.now();
      if (now !== words && (at - shown > 120000 || !/%/.test(now))) { say(now); shown = at; }
      words = now;
      idle = await w.evaluate(() => !!floorNow.within) ? 0 : idle + 1;
      if (at - began > 170 * 60000) { say('too long: left to the reader'); good = false; break; }
      await wait(2000);
    }
    say('at the end: ' + await said());
    good = good && /Everything is on your Floor/.test(await said());
    say('the page: ' + (await text()).slice(0, 1500));
    await w.screenshot({path: path.join(OUT, 'after.png')});
  }
  say('problems: ' + JSON.stringify((await app.evaluate(({app: main}) => main.problems)).filter(p => !/^\[host\] INFO/.test(p)).slice(-8)));
  await app.close();
  say(good ? 'ok' : 'FAIL');
  process.exit(good ? 0 : 1);
})().catch(error => { say('FAIL ' + error.message.split('\n')[0]); process.exit(1); });
