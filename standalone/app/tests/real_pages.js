'use strict';
// Driven by standalone/tests/test_real_pages.py: opens the window on the host in HXU_HOST and writes down what each page shows of
// presets 0..count-1. Arguments: profile folder, count, output file, a folder for two pictures of the pages (or nothing).
const fs = require('node:fs');
const path = require('node:path');
const {_electron} = require('playwright');

const APP = path.join(__dirname, '..');
const [profile, count, out, shots] = process.argv.slice(2);
const settled = `[...document.images].every(i => !i.getAttribute('src') || i.complete)`;
const looks = {
  workbench: () => ({
    rail: [...document.querySelectorAll('#rail button')].map(b => b.innerText.trim()), metronome: !document.querySelector('#metro').hidden,
    name: document.querySelector('#presetButton').innerText,
    tiles: [...document.querySelectorAll('#board .tile[data-id]')].map(t => {
      const picture = t.querySelector('img'), strip = t.querySelector('.strip');
      return {dsp: Number(t.dataset.dsp), id: t.dataset.id, lane: Number(t.dataset.lane), place: Number(t.dataset.place), on: !t.classList.contains('off'),
              chosen: t.classList.contains('on'), name: strip.firstChild.textContent, picture: !!picture && picture.naturalWidth > 0};
    }),
    knobs: [...document.querySelectorAll('.knob[data-id]')].map(k => [k.dataset.id, k.querySelector('.val') ? k.querySelector('.val').innerText : '']),
  }),
  focus: () => ({
    over: document.querySelector('.bar').getBoundingClientRect().right - innerWidth,
    name: document.querySelector('#presetButton').innerText,
    tiles: [...document.querySelectorAll('#chain .blk')].map(t => ({name: t.querySelector('.nm').textContent, on: !t.classList.contains('off'),
                                                                   chosen: t.classList.contains('sel'), picture: t.querySelector('img').naturalWidth > 0})),
    knobs: [...document.querySelectorAll('.ctl[data-id]')].map(k => [k.dataset.id, k.innerText]),
  }),
};

(async () => {
  const env = {...process.env, HXU_OFFSCREEN: '1'};
  delete env.ELECTRON_RUN_AS_NODE;
  const app = await _electron.launch({args: [APP, '--user-data-dir=' + profile], cwd: APP, env});
  const seen = {workbench: [], focus: []};
  const page = async file => { while (!app.windows().some(p => p.url().endsWith(file))) await new Promise(d => setTimeout(d, 20)); return app.windows().find(p => p.url().endsWith(file)); };
  const ask = (at, name, value) => at.evaluate(text => window.chrome.webview.postMessage(text), JSON.stringify({name, value}));
  try {
    const pages = {workbench: await page('workbench.html')};
    await pages.workbench.waitForFunction(() => typeof state !== 'undefined' && !!state, null, {timeout: 15000});
    for (const which of ['workbench', 'focus']) {
      if (which === 'focus') { await ask(pages.workbench, 'menu', 'focus'); pages.focus = await page('focus_view.html'); }
      for (let n = 0; n < Number(count); n++) {
        await ask(pages[which], 'preset', {setlist: 0, number: n});
        await pages[which].waitForFunction(name => typeof state !== 'undefined' && state && state.preset && state.preset.name === name
                                           && document.querySelector('#presetButton').innerText.includes(name), 'Preset ' + n, {timeout: 8000});
        await pages[which].evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
        await pages[which].waitForFunction(settled, null, {timeout: 8000});
        seen[which].push(await pages[which].evaluate(looks[which]));
      }
      if (shots) await pages[which].screenshot({path: path.join(shots, which + '.png')});
    }
    seen.problems = await app.evaluate(({app: main}) => main.problems);
  } finally { await app.close(); }
  fs.writeFileSync(out, JSON.stringify(seen));
})().catch(error => { console.error(error); process.exit(1); });
