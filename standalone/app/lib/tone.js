'use strict';
// TONE3000's site in a view of its own over the Workbench: a session apart from the pages', no node, no preload, and as in HX Edit
// Unbound only the site itself, and the one local address that takes the tone that was picked (the host listens there).
const HOSTS = new Set(['www.tone3000.com', 'tone3000.com']);

function parse(address) { try { return new URL(address); } catch (_) { return null; } }

function isTone(address) {
  const url = parse(address);
  return !!url && url.protocol === 'https:' && !url.port && !url.username && !url.password && HOSTS.has(url.hostname);
}
// The host's address, and nothing that only begins like it.
function isCallback(address, callback) {
  const url = parse(address), own = parse(callback);
  return !!url && !!own && own.protocol === 'http:' && own.hostname === '127.0.0.1' && !!own.port && url.origin === own.origin
    && url.pathname === own.pathname && !url.username && !url.password;
}
// In the page's device pixels -> the window's own
function toWindow(value, scale) {
  const rect = value && ['x', 'y', 'w', 'h'].every(key => Number.isFinite(value[key])) ? value : null;
  return rect && {x: Math.round(rect.x / scale), y: Math.round(rect.y / scale), width: Math.max(0, Math.round(rect.w / scale)), height: Math.max(0, Math.round(rect.h / scale))};
}

// tools: {WebContentsView, session, add(view), remove(view), scale(), closed(left): it ended, left: with Escape; log(text),
//         popped(on): it went into a window of its own, or came back; window({close, resize}): such a window, as
//         {add(view), remove(view), size(), focus(), destroy()}}
function toneSite(tools) {
  let view = null, callback = null, rect = null, hidden = false, page = true, out = null;
  const may = url => isTone(url) || isCallback(url, callback);

  function lock(where) {
    where.webRequest.onBeforeRequest((details, answer) => {
      const url = parse(details.url), web = !!url && (url.protocol === 'https:' || url.protocol === 'wss:' || url.protocol === 'data:' || url.protocol === 'blob:');
      answer({cancel: !(details.resourceType === 'mainFrame' ? may(details.url) : web)});
    });
    where.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
    where.setPermissionCheckHandler(() => false);
    where.on('will-download', event => event.preventDefault());
  }

  function make() {
    const where = tools.session.fromPartition('persist:tone3000');
    if (!where.toneLocked) { where.toneLocked = true; lock(where); }
    view = new tools.WebContentsView({webPreferences: {session: where, contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false, devTools: false}});
    const contents = view.webContents, stay = (event, url) => { if (!may(url)) event.preventDefault(); };
    contents.on('will-navigate', stay);
    contents.on('will-redirect', (event, url, _inPlace, mainFrame) => { if (mainFrame !== false) stay(event, url); });
    contents.setWindowOpenHandler(({url}) => {
      if (may(url)) setImmediate(() => { if (view) view.webContents.loadURL(url).catch(() => {}); });
      return {action: 'deny'};
    });
    contents.on('before-input-event', (event, input) => {
      if (input.type === 'keyDown' && input.key === 'Escape') { event.preventDefault(); if (out) dock(); else tools.closed(true); }
    });
    contents.on('render-process-gone', () => tools.closed());
    tools.add(view);
    draw();
  }
  function draw() {
    if (!view || out) return;
    view.setVisible(page && !hidden && !!rect);
    if (rect) view.setBounds(rect);
  }
  function fill() { if (out) view.setBounds({x: 0, y: 0, ...out.size()}); }
  // Back from its own window into the page's frame: the same view, so the site stays where it is.
  function dock() {
    if (!out) return;
    const window = out;
    out = null;
    window.remove(view);
    tools.add(view);
    draw();
    window.destroy();
    tools.popped(false);
  }
  return {
    get view() { return view; },
    pop() {
      if (!view || out) return;
      tools.remove(view);
      out = tools.window({close: dock, resize: fill});
      out.add(view);
      view.setVisible(true);
      fill();
      tools.popped(true);
    },
    dock,
    front() { if (out) out.focus(); },
    open(url, back) {
      if (!isTone(url) || !isCallback(back, back)) { tools.log('tone: an address that is not the site'); return; }
      callback = back;
      if (!view) make();
      view.webContents.loadURL(url).catch(() => {});      // (a redirect ends it too; the site shows its own errors)
    },
    place(value) {
      const found = toWindow(value, tools.scale());
      if (found) rect = found;
      hidden = !!value && value.hide === true;
      draw();
    },
    shown(on) { page = on; draw(); },                     // whether the Workbench is in front
    close() {
      if (!view) return;
      const old = view;
      view = callback = rect = null;
      if (out) { out.remove(old); out.destroy(); out = null; }
      else tools.remove(old);
      old.webContents.close();
    },
  };
}

module.exports = {toneSite, isTone, isCallback, toWindow};
