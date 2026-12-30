'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {say, sayAll} = require('../lib/words.js');

const SRC = path.join(__dirname, '..', '..', '..', 'src');

test('a sentence is said in this program\'s words, the longest phrase first', () => {
  assert.equal(say('Your Floor did not answer when HX Edit opened.'), 'Your Floor did not answer when the editor connected to it.');
  assert.equal(say('HX Edit closed, or its script went away'), 'The editor closed, or its link went away');
  const note = /'(Changes go to HX Edit as its own[^']*)'/.exec(fs.readFileSync(path.join(SRC, 'workbench.html'), 'utf8'))[1];
  assert.equal(say(note), 'Changes go to the Floor at once. Undo takes them back.');
  assert.equal(say('HX Edit is not installed.'), 'HX Edit is not installed.');
});

test('every text in a message is said, names of the user and folders stay', () => {
  const said = sayAll({type: 'x', n: 3, none: null, rows: [{name: 'HX Edit take', words: 'HX Edit was busy with the Floor'}],
                       folders: {a: 'C:\\Program Files (x86)\\Line6\\HX Edit'}});
  assert.deepEqual(said, {type: 'x', n: 3, none: null, rows: [{name: 'HX Edit take', words: 'The editor was busy with the Floor'}],
                          folders: {a: 'C:\\Program Files (x86)\\Line6\\HX Edit'}});
});

test('the pages of src still read as a script once they are served', () => {
  let changed = 0;
  for (const name of fs.readdirSync(SRC).filter(n => /\.(js|html)$/.test(n))) {
    const text = fs.readFileSync(path.join(SRC, name), 'utf8');
    const scripts = name.endsWith('.js') ? [text] : [...text.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
    for (const script of scripts) {
      let before = true;
      try { new vm.Script(script); } catch (_) { before = false; }          // (not a script of a page)
      if (!before) continue;
      const after = say(script);
      changed += after !== script;
      assert.doesNotThrow(() => new vm.Script(after), name);
    }
  }
  assert.ok(changed >= 5, String(changed));
  // (what a preview does with an IR in slot 128 is another thing here)
  const page = say(fs.readFileSync(path.join(SRC, 'workbench.html'), 'utf8'));
  assert.ok(page.includes('put back when the preview ends') && !page.includes('takes it off the Floor for good') && !page.includes('Deletes the profile in that slot'));
  // (a text the page takes out of another: both sides have to be said)
  assert.ok(!say(fs.readFileSync(path.join(SRC, 'floor_packs.js'), 'utf8')).includes("when you close'"));
});
