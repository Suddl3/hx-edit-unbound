'use strict';
// The menu of a right-click, on any page: contextMenu(event, entries) opens it there. entries: null is a line between two; else
//   {label, key, on, ticked, off, do}   key: the key that does the same, only shown; on: false greys it; ticked: what is so now;
//                                       off: words that grey it and say why; do(): what it does
//   {head}                              words over the entries below them
// A click elsewhere, Escape, the wheel or another window closes it; the arrow keys and Enter choose. The menu key and Shift+F10 make the
// same event. Without an entry that can be chosen, or says why not, nothing opens.
const contextMenu = (() => {
  const STYLE = '#contextMenu { position: fixed; z-index: 90; box-sizing: border-box; min-width: 190px; max-width: 340px; max-height: calc(100vh - 8px); overflow: auto; padding: 5px; border: 1px solid #3a3f4b; border-radius: 9px; background: #15171c;' +
    ' color: #eceef2; box-shadow: 0 14px 40px rgb(0 0 0 / .6); font-size: 13px; user-select: none; }' +
    ' #contextMenu button { display: flex; gap: 22px; justify-content: space-between; width: 100%; height: auto; margin: 0; padding: 6px 10px; border: 0; border-radius: 6px; background: none;' +
    ' color: inherit; font: inherit; text-align: left; cursor: pointer; }' +
    ' #contextMenu button:focus { outline: none; background: #2f3542; } #contextMenu button:disabled { opacity: .4; cursor: default; }' +
    ' #contextMenu h6 { margin: 5px 10px 3px; color: #8d93a0; font-size: 11px; font-weight: 500; } #contextMenu small { color: #8d93a0; font-size: 12px; } #contextMenu hr { margin: 5px 8px; border: 0; border-top: 1px solid #2a2e38; }';
  let menu = null, before = null;
  function close(back) {
    if (!menu) return;
    const gone = menu;
    menu = null;
    for (const [name, take] of AWAY) removeEventListener(name, take, true);
    gone.remove();
    if (back && before && before.isConnected) before.focus();
  }
  function keys(e) {
    e.stopImmediatePropagation();                                   // (the page's keys wait)
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Escape', 'Tab', 'Enter', ' '].includes(e.key)) return;
    if (e.key === 'Enter' || e.key === ' ') return;                 // (the button's own click)
    e.preventDefault();
    if (e.key === 'Escape' || e.key === 'Tab') { close(true); return; }
    const all = [...menu.querySelectorAll('button:enabled')], at = all.indexOf(document.activeElement);
    if (all.length) all[e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : (at + (e.key === 'ArrowDown' ? 1 : at < 0 ? 0 : -1) + all.length) % all.length].focus();
  }
  const outside = e => { if (!menu.contains(e.target)) close(false); };
  const AWAY = [['keydown', keys], ['pointerdown', outside], ['wheel', outside], ['blur', e => { if (e.target === window) close(false); }], ['resize', () => close(false)]];
  return function contextMenu(event, entries) {
    event.preventDefault(); event.stopPropagation();
    close(false);
    if (!entries.some(entry => entry && !entry.head && (entry.off || entry.on !== false))) return;
    if (!document.getElementById('contextMenuStyle')) document.head.append(Object.assign(document.createElement('style'), {id: 'contextMenuStyle', textContent: STYLE}));
    before = document.activeElement;
    menu = document.createElement('div');
    menu.id = 'contextMenu'; menu.setAttribute('role', 'menu');
    menu.append(...entries.map(entry => {
      if (!entry) return document.createElement('hr');
      if (entry.head) return Object.assign(document.createElement('h6'), {textContent: entry.head});
      const item = document.createElement('button');
      item.type = 'button'; item.setAttribute('role', 'menuitem'); item.disabled = entry.on === false || !!entry.off; item.title = entry.off || '';
      item.append((entry.ticked ? '\u2713 ' : '') + entry.label, ...(entry.key ? [Object.assign(document.createElement('small'), {textContent: entry.key})] : []));
      item.onpointerenter = () => { if (!item.disabled) item.focus(); };
      item.onclick = e => { e.stopPropagation(); close(true); entry.do(); };
      return item;
    }));
    menu.oncontextmenu = e => { e.preventDefault(); e.stopPropagation(); };
    document.body.append(menu);
    menu.style.left = Math.max(4, Math.min(event.clientX, innerWidth - menu.offsetWidth - 4)) + 'px';
    menu.style.top = Math.max(4, Math.min(event.clientY, innerHeight - menu.offsetHeight - 4)) + 'px';
    for (const [name, take] of AWAY) addEventListener(name, take, true);
    const first = menu.querySelector('button:enabled');
    if (first) first.focus({preventScroll: true});
  };
})();
