'use strict';
// wrong(root, resources): what is not right about a package by its own mark (mark.py), in words; [] when it is as its build meant it.
// As a program: node packed.js ROOT RESOURCES.
const fs = require('node:fs');
const path = require('node:path');

const TOOLS = ['helix-lt-nam', 'hx-unbound-floor'];       // (contents.py: TOOLS)

function parts(root, resources) {
  const found = {}, mark = path.join(resources, 'packed.json');
  const look = folder => {
    for (const each of fs.readdirSync(folder, {withFileTypes: true})) {
      const at = path.join(folder, each.name);
      if (each.isDirectory()) { if (each.name !== '_CodeSignature') look(at); }      // (mark.py: SEAL)
      else if (each.isFile() && at !== mark) {
        const inside = path.relative(resources, at).split(path.sep), name = inside[0] !== '..' && inside.length > 1 ? inside[0] : '';
        const part = found[name] = found[name] || [0, 0];
        part[0]++;
        part[1] += fs.statSync(at).size;
      }
    }
  };
  look(root);
  return found;
}

function wrong(root, resources) {
  let meant;
  try { meant = JSON.parse(fs.readFileSync(path.join(resources, 'packed.json'), 'utf8')); }
  catch { return ['its build did not come to its end: no whole resources/packed.json']; }
  const there = parts(root, resources), said = [];
  for (const name of TOOLS) {
    if (meant.withTools && !there[name]) said.push(`made --with-tools, but ${name} is not in it`);
    if (!meant.withTools && fs.existsSync(path.join(resources, name))) said.push(`made without the tools, but ${name} is in it`);
  }
  for (const name of new Set([...Object.keys(meant.parts), ...Object.keys(there)])) {
    const [a, b] = [meant.parts[name] || [0, 0], there[name] || [0, 0]];
    if (a[0] !== b[0] || a[1] !== b[1]) said.push(`${name || 'the rest'}: ${b[0]} files, ${b[1]} bytes; its build made ${a[0]}, ${a[1]}`);
  }
  return said;
}

module.exports = {wrong};
if (require.main === module) {
  const said = wrong(process.argv[2], process.argv[3]);
  said.forEach(line => console.log(line));
  process.exitCode = said.length ? 1 : 0;
}
