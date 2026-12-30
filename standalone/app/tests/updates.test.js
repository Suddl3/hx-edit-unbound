'use strict';
// lib/updates.js: the box after a check for updates, and which pages it may open.
const test = require('node:test');
const assert = require('node:assert');
const {box, isReleasePage} = require('../lib/updates.js');

const PAGE = 'https://github.com/Suddl3/hx-unbound-floor/releases';

test('only pages of releases on GitHub are opened', () => {
  for (const good of [PAGE, PAGE + '/tag/v0.1.0', 'https://github.com/made/up/releases/tag/v1.0-rc.1+2']) assert.ok(isReleasePage(good), good);
  for (const bad of ['http://github.com/a/b/releases', 'https://github.com.example.org/a/b/releases', 'https://github.com@example.org/a/b/releases', 'https://u:p@github.com/a/b/releases',
                     'https://github.com:444/a/b/releases', 'https://github.com/a/b', PAGE + '/download/v1/x.exe', PAGE + '/tag/../../../x', PAGE + '?x=1', PAGE + '#x', ' ' + PAGE,
                     'file:///c:/x', 'javascript:1', '', null, 3, [PAGE]]) assert.ok(!isReleasePage(bad), String(bad));
});

test('a button for each page that may be opened, Close is the last and the one Enter presses', () => {
  const {options, urls} = box({text: 'T', detail: 'D', pages: [{label: 'Open', url: PAGE}, {label: 'Bad', url: 'https://example.org'}, null]});
  assert.deepEqual([options.message, options.detail, options.buttons, options.defaultId, options.cancelId, urls], ['T', 'D', ['Open', 'Close'], 1, 1, [PAGE]]);
  assert.deepEqual(box({text: 'T'}).options.buttons, ['Close']);
});
