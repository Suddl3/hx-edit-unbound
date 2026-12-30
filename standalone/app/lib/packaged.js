'use strict';
// The host of the packaged program: the Python in its folder, never one of the PC's, and nothing of the user's environment
// that would change which. The program's own --fake= --hx-edit= --data= --library= go on to it.
const path = require('node:path');

const PASSED = /^--(fake|hx-edit|data|library)=./;
const DROPPED = /^(PYTHON.*|VIRTUAL_ENV|HXU_HOST|HXU_PYTHON|ELECTRON_RUN_AS_NODE)$/i;

// platform: as process.platform
function packagedHost(resources, argv, env, platform = process.platform) {
  const kept = Object.fromEntries(Object.entries(env).filter(([name]) => !DROPPED.test(name)));
  return {
    command: [path.join(resources, 'python', ...(platform === 'win32' ? ['python.exe'] : ['bin', 'python3'])), path.join(resources, 'app', 'standalone', 'hxhost', 'main.py'),
              ...argv.filter(a => PASSED.test(a))],
    env: {...kept, PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1'},
  };
}

module.exports = {packagedHost};
