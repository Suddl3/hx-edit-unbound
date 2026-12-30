'use strict';
// Help > Check for Updates: what the host found, and the pages of a release, which open in the user's own browser.

// Whether an address is of a project's releases on GitHub, and nothing else. (Which project: hxhost/releases.py.)
function isReleasePage(url) {
  let at;
  try { at = new URL(url); } catch (_) { return false; }
  return typeof url === 'string' && at.href === url && at.origin === 'https://github.com' && !at.username && !at.password && !at.search && !at.hash &&
    /^\/[\w-][\w.-]*\/[\w-][\w.-]*\/releases(\/tag\/[\w.+-]+)?$/.test(at.pathname);
}

// {options for showMessageBox, urls: the page behind each button}
function box({text, detail, pages}) {
  const good = (Array.isArray(pages) ? pages : []).filter(page => page && isReleasePage(page.url));
  const buttons = [...good.map(page => String(page.label)), 'Close'];
  return {urls: good.map(page => page.url),
          options: {type: 'info', title: 'Check for Updates', message: String(text), detail: String(detail || ''), buttons, defaultId: buttons.length - 1, cancelId: buttons.length - 1}};
}

module.exports = {isReleasePage, box};
