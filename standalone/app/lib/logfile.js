'use strict';
// The editor's log, a file of limited size: a full one becomes the older copy, of which there is one.
const fs = require('node:fs');
const path = require('node:path');

const MOST = 1024 * 1024, FILE = 'editor.log', OLDER = 'editor.old.log';

// folder(): asked for at the first line. A log that cannot be written stops nothing.
function logFile(folder, most = MOST) {
  let file = null, size = 0;
  const begin = () => {
    file = path.join(folder(), FILE);
    fs.mkdirSync(path.dirname(file), {recursive: true});
    size = fs.existsSync(file) ? fs.statSync(file).size : 0;
  };
  return {
    write(line) {
      try {
        if (!file) begin();
        const data = Buffer.from(`${new Date().toISOString()} ${line}\n`);
        if (size && size + data.length > most) {
          fs.renameSync(file, path.join(path.dirname(file), OLDER));
          size = 0;
        }
        fs.appendFileSync(file, data);
        size += data.length;
      } catch (_) { file = null; }
    },
  };
}

module.exports = {logFile};
