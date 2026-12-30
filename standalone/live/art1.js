'use strict';
// The art packs' downloads and "Show gear as", by the page's own buttons, on the made-up Floor. Downloads about 290 MB into OUT/data.
//   node live/art1.js APP OUT HOSTJSON        (as rows1.js, with --fake)
const path = require('path'), fs = require('fs');
const [APP, OUT, HOST] = process.argv.slice(2);
const {_electron} = require(path.join(APP, 'node_modules', 'playwright'));
const rig = require('./rows1_rig.js'), lib = require('./rows4_rig.js');
const command = JSON.parse(HOST);
if (!command.includes('--fake')) { console.log('only on a made-up Floor'); process.exit(1); }
command[1] = path.join(__dirname, 'rows_host.py');
command.push('--data', path.join(OUT, 'data')); fs.mkdirSync(OUT, {recursive: true});
const ART = path.join(OUT, 'data', 'editor', 'HX Edit NAM', 'art');
const pngs = folder => { try { return fs.readdirSync(folder, {recursive: true}).filter(f => String(f).endsWith('.png')).length; } catch (_) { return 0; } };
setTimeout(() => { console.log('out of time'); process.exit(1); }, 480000);
(async () => {
  const run = await rig.open({_electron, APP, OUT, command, FAKE: true, STORE: false, STATE: path.join(OUT, 'fake-state.json')});
  await run.begin();
  let failed = 0;
  const check = (ok, what) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failed++; };
  const w = run.w, words = () => w.evaluate(() => document.getElementById('tool').innerText.replace(/\s+/g, ' '));
  const art = () => w.evaluate(() => JSON.stringify(floorNow && floorNow.packs || floorNow && floorNow.art || null));
  const press = async text => { const b = w.locator('#tool button:visible', {hasText: text}).first(); await run.wait('"' + text + '"', async () => await b.count() && b.isEnabled(), 20000); await b.click(); };
  try {
    await run.drawer(lib.RAIL.look);
    await press(/^Art packs$/);
    await w.waitForTimeout(1500);
    console.log('     ' + (await words()).slice(0, 1500));
    console.log('     buttons ' + JSON.stringify(await w.locator('#tool button:visible').allInnerTexts()));
    const downloads = () => w.locator('#tool button:visible', {hasText: /^Download$/});
    const chain = () => w.evaluate(() => [...document.images].filter(i => i.offsetParent && /focus\.example/.test(i.currentSrc)).map(i => i.currentSrc.split('.')[0].slice(8) + (i.currentSrc.split('?')[1] ? ' ' + i.currentSrc.split('?')[1] : '') + ' ' + i.naturalWidth).join(', '));
    const seconds = async (what, done, limit) => { const t = Date.now(); await run.wait(what, done, limit); return ((Date.now() - t) / 1000).toFixed(0) + ' s'; };
    const installed = text => async () => new RegExp(text + '[^·]* Installed|' + text + '.{0,90}Installed').test(await words());
    await downloads().last().click();
    let took = await seconds('the capture pictures', installed('Gear art for captures'), 150000);
    check(pngs(path.join(ART, 'nam-gear-art')) === 108, `${pngs(path.join(ART, 'nam-gear-art'))} capture pictures in ${took}`);
    const named = path.join(ART, 'real-gear');
    await downloads().first().click();
    await w.locator('#tool button:visible', {hasText: /^Stop$/}).click({timeout: 5000});        // (on a fast line it takes a second in all)
    await run.wait('Download is offered again', async () => !/Downloading|Unpacking/.test(await words()), 30000);
    console.log('     after Stop: ' + ((await words()).match(/PACK .{0,260}/) || [''])[0]);
    check(pngs(named) === 0, 'a stopped download leaves nothing half unpacked');
    const left = () => fs.readdirSync(ART, {recursive: true}).filter(f => /zip|part|tmp|staging/i.test(String(f)));
    check(!left().length, 'and no file behind: ' + left().join(', '));
    const before = await chain();
    await w.locator('#tool button:visible', {hasText: /^(Download|Try again)$/}).first().click();
    took = await seconds('the large pack', installed('with logos 270'), 300000);
    check(pngs(named) > 250, `${pngs(named)} pictures of real gear in ${took}`);
    check(await chain() === before, 'the chain is as it was: Show gear as stays what it is');
    await press(/^Real gear · with logos$/);
    await run.wait('all that has a picture shows real gear, the look\'s too', async () => { const all = (await chain()).split(', '); return all.length > 5 && all.every(each => /named/.test(each)); }, 15000);
    check(true, 'Real gear: ' + await chain());
    await w.screenshot({path: path.join(OUT, 'real.png')});
    await press(/^Helix names · 3D$/);
    await run.wait('3D again', async () => await chain() === before, 15000);
    check(true, '3D renders again: ' + before);
    await w.screenshot({path: path.join(OUT, 'art.png')});
  } catch (error) { check(false, error.message.split('\n')[0]); console.log(await words().catch(() => '')); }
  await run.end();
  process.exit(failed ? 1 : 0);
})().catch(error => { console.log('FAIL ' + error.message); process.exit(1); });
