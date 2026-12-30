'use strict';
// This program's words. The pages of src/ and the modules of the host are shared with HX Edit Unbound and speak of it;
// what names HX Edit there is said anew here, as a page is served and as the host's messages arrive. words.json: whole
// phrases, [theirs, ours]; in a page that names HX Edit also of what else this program does not have (a setup script).
// The host says that itself (hxhost/words.py). tests/test_words.py holds both against every text of the pages and the host.
const PAIRS = require('./words.json').slice().sort((a, b) => b[0].length - a[0].length);
const WORDS = new Map(PAIRS);
const PHRASES = new RegExp(PAIRS.map(([theirs]) => theirs.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), 'g');   // (one pass, the longest first)
const NAME = 'HX Edit';

// (a reason often follows a colon and starts small: standing alone it gets its capital)
function say(text) {
  if (!text.includes(NAME)) return text;
  const said = text.replace(PHRASES, theirs => WORDS.get(theirs));
  return said !== text && text.startsWith(NAME) ? said.charAt(0).toUpperCase() + said.slice(1) : said;
}

// Every text of a message; the names in it are the user's own.
function sayAll(value, key = '') {
  if (typeof value === 'string') return key === 'name' ? value : say(value);
  if (Array.isArray(value)) return value.map(each => sayAll(each));
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(Object.entries(value).map(([name, each]) => [name, sayAll(each, name)]));
}

module.exports = {say, sayAll};
