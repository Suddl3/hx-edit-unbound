'use strict';
// Driven by standalone/tests/test_tools_window.py: the real window and host on a made-up Floor, with none of the tools on the PC and a made-up
// GitHub (tests/made_tools.py is the host in HXU_HOST). Arguments: profile folder, output file, a folder for pictures (or nothing).
const fs = require('node:fs');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
const [profile, out, shots] = process.argv.slice(2);

(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + profile], cwd: APP, env}), seen = {};
  let log = '';
  app.process().stderr.on('data', data => { log += data; });
  const until = async (what, check, ms = 20000) => {
    const end = Date.now() + ms;
    for (;;) {
      const found = await check();
      if (found) return found;
      if (Date.now() > end) throw new Error('not seen in time: ' + what + '\n' + log.slice(-3000));
      await new Promise(done => setTimeout(done, 30));
    }
  };
  const page = file => until(file, () => app.windows().find(p => p.url().endsWith('/' + file)));
  const picture = async (at, name) => { if (shots) await at.screenshot({path: path.join(shots, name + '.png')}); };
  const boxes = () => app.evaluate(({app: main}) => main.boxes);
  const answers = button => app.evaluate(({app: main}, n) => { main.boxes = main.boxes || []; main.dialogs.showMessageBox = async (_window, options) => { main.boxes.push(options); return {response: n}; }; }, button);
  try {
    const workbench = await page('workbench.html');
    await workbench.waitForFunction(() => typeof state !== 'undefined' && state && state.preset, null, {timeout: 30000});
    await answers(1);
    await app.evaluate(({app: main}) => main.menu.getMenuItemById('preferences').click());
    const prefs = await page('prefs.html'), strip = await page('fetching.html');
    const row = name => prefs.locator('.item', {has: prefs.locator('label', {hasText: new RegExp('^' + name + '$')})});
    await row('Floor tools').waitFor();
    seen.before = await row('Floor tools').innerText();
    await row('Send look changes at once').locator('input').check();
    seen.liveOff = await until('why it is off', async () => /Off for now/.test(await row('Send look changes at once').innerText()));
    await row('Floor tools').scrollIntoViewIfNeeded();
    await picture(prefs, 'preferences');
    await row('Art packs').getByRole('button').click();
    const get = workbench.getByText('Get the Floor tools\u2026');
    await get.waitFor();
    await picture(workbench, 'artpacks');
    seen.unasked = (await boxes()).length;

    await get.click();                                       // Not now
    await until('the question', async () => (await boxes()).length === 1);
    seen.question = (await boxes())[0];
    seen.refused = await get.isVisible();

    await answers(0);                                        // Download, then Cancel
    await get.click();
    const shown = () => app.evaluate(({BaseWindow}) => BaseWindow.getAllWindows()[0].contentView.children.find(v => v.webContents.getURL().endsWith('/fetching.html')).getVisible());
    await until('how far it is', shown);
    seen.far = await until('its words', () => strip.locator('#text').innerText());
    await picture(strip, 'strip');
    await strip.locator('#stop').click();
    await until('the strip gone', async () => !await shown());
    seen.cancelled = await get.isVisible();

    await get.click();                                       // Download, to its end
    await until('how far it is', shown);
    await until('the Floor was read', async () => !await get.isVisible());
    seen.after = await workbench.evaluate(() => document.body.innerText.includes('The Floor tools are not on this PC.'));
    seen.gone = !await shown();
    await app.evaluate(({app: main}) => main.menu.getMenuItemById('preferences').click());
    await until('in Preferences', async () => /Downloaded/.test(await row('Floor tools').locator('.path').innerText()));
    seen.liveOn = !/Off for now/.test(await row('Send look changes at once').innerText());
    seen.boxes = (await boxes()).length;
    await row('Floor tools').getByText('Remove').click();
    await until('removed', async () => /Not on this PC/.test(await row('Floor tools').innerText()));
    seen.problems = await app.evaluate(({app: main}) => main.problems);
  } finally {
    await app.close();
  }
  fs.writeFileSync(out, JSON.stringify(seen));
})().catch(error => { console.error(error); process.exit(1); });
