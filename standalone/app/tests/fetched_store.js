'use strict';
// Driven by standalone/tests/test_tools_window.py: a capture put on the Floor by clicks, with none of the tools on the PC. HXU_HOST is
// tests/made_store_host.py. Arguments: a folder for all of it, output file, a folder for pictures (or nothing).
const fs = require('node:fs');
const path = require('node:path');
const {_electron} = require('playwright');
const live = path.join(__dirname, '..', '..', 'live');
const {open} = require(path.join(live, 'rows1_rig.js'));
const {seed} = require(path.join(live, 'rows4_seed.js'));
const {pickCard, detail} = require(path.join(live, 'rows4_floor.js')).tools;

const [OUT, out, shots] = process.argv.slice(2);

(async () => {
  const command = [...JSON.parse(process.env.HXU_HOST), '--data', path.join(OUT, 'data'), '--library', path.join(OUT, 'library')];
  seed(OUT, path.join(OUT, 'data'));
  const run = await open({_electron, APP: path.join(__dirname, '..'), OUT, command, FAKE: true, STORE: true, STATE: path.join(OUT, 'state.json')});
  const seen = {};
  const asked = () => run.app.evaluate(({app}) => app.asked);
  const answer = n => run.app.evaluate(({app}, button) => { app.answer = button; }, n);
  // One capture, the versions ticked, sent. The last click of the player is Send: the question is answered by the dialog.
  const send = async (name, versions) => {
    await pickCard(run, name);
    const button = detail(run).locator('button', {hasText: /^Send/}).last();
    await run.wait('it can be sent', async () => await button.count() && button.isEnabled(), 20000);
    await button.click();
    const box = run.w.locator('.modal .ampsend');
    await run.until('the send window', run.w, () => !!document.querySelector('.modal .ampsend .numrow'));
    for (const each of await box.locator('label.ck').all())
      if (await each.locator('input').isEnabled()) await each.locator('input').setChecked(versions.includes(await each.locator('b').innerText()));
    await box.locator('.sf button.pri').click();
    return box;
  };
  const onTheFloor = (name, version) => run.until(name + ' in the store', run.w, ([n, v]) => {
    const row = lib.rows.find(r => r.name === n), amp = row && lib.amps?.rows[row.id];
    return amp && amp.versions[v]?.state === 'floor';
  }, [name, version], 40000);
  try {
    await run.launch();
    await answer(1);                                        // Not now: nothing goes to the Floor
    let box = await send('Made Clean', ['A2 Lite']);
    await run.wait('the question', async () => (await asked()).length === 1);
    seen.refused = await run.wait('what the page says of it', async () => (/was not downloaded/.test(await run.w.locator('body').innerText()) && await box.innerText()), 15000);
    if (shots) await run.w.screenshot({path: path.join(shots, 'refused.png')});
    await run.w.keyboard.press('Escape');
    await run.until('the send window closed', run.w, () => !document.querySelector('.modal'));

    await answer(0);                                        // Download
    for (const [name, words, version] of [['Made Clean', 'A2 Lite', 'original'], ['Made Twin', 'Full', 'full']]) {
      box = await send(name, [words]);
      await onTheFloor(name, version);
      await box.locator('.sf button', {hasText: 'Done'}).click();
      if (shots) await run.w.screenshot({path: path.join(shots, version + '.png')});
    }
    seen.asked = await asked();
    seen.problems = (await run.app.evaluate(({app}) => app.problems)).filter(text => /ERROR|Traceback|unknown message/.test(text));
  } catch (error) {
    if (run.w) console.error(JSON.stringify(await asked()), (await run.w.locator('body').innerText()).replace(/\s+/g, ' ').slice(-1500), (await run.app.evaluate(({app}) => app.problems)).slice(-15).join('\n'));
    throw error;
  } finally {
    await (run.app && run.quit().catch(() => run.close()));
  }
  fs.writeFileSync(out, JSON.stringify(seen));
})().catch(error => { console.error(error); process.exit(1); });
