'use strict';
// lib/packaged.js: what the packaged program starts as its host.
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const {packagedHost} = require('../lib/packaged.js');

test('the host is the Python in the program folder, with the program\'s own switches', () => {
  const {command} = packagedHost('R', ['x.exe', '--fake=C:\\p q', '--user-data-dir=u', '--inspect=0', '--hx-edit=H'], {}, 'win32');
  assert.deepEqual(command, [path.join('R', 'python', 'python.exe'), path.join('R', 'app', 'standalone', 'hxhost', 'main.py'),
                             '--fake=C:\\p q', '--hx-edit=H']);
});

test('nothing of the user\'s environment chooses another Python or host', () => {
  const {env} = packagedHost('R', [], {PYTHONHOME: 'a', PythonPath: 'b', HXU_HOST: '[]', VIRTUAL_ENV: 'c', HXU_DATA: 'd', PATH: 'p'});
  assert.deepEqual(env, {HXU_DATA: 'd', PATH: 'p', PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1'});
});
