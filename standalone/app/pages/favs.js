'use strict';
// The favourites and the IRs of the command page. It only asks (hxhost/area_favourites.py; the IRs: area_library.py); every request
// names the entry as it is shown. What deletes or replaces is asked again here before it is sent.
const FavView = (() => {
  const PLACES = [['end', 'at the end'], ['before', 'before the selected one'], ['replace', 'in place of the selected one']];

  const ORDERS = [['device', 'As on the Floor'], ['category', 'By category'], ['name', 'By name']];
  const byText = key => (a, b) => a[key].localeCompare(b[key], undefined, {sensitivity: 'base', numeric: true});

  // The list in the order the player chose; equal ones stay as on the Floor.
  function ordered(list, by) {
    if (by === 'name') return [...list].sort(byText('name'));
    if (by === 'category') return [...list].sort((a, b) => !a.category - !b.category || byText('category')(a, b));
    return list;
  }

  // [what is picked, the one picked last] after a click on n: alone, with Ctrl added or taken away, with Shift all from the one picked
  // last. all: in the order shown.
  function pick(all, was, last, n, {ctrlKey, shiftKey}) {
    if (shiftKey) {
      const [from, to] = [Math.max(0, all.indexOf(last)), all.indexOf(n)].sort((a, b) => a - b);
      return [new Set(all.slice(from, to + 1)), last];
    }
    const now = new Set(ctrlKey ? was : []);
    if (!now.delete(n)) now.add(n);
    return [now, n];
  }

  // What asks for a slot. act(the IRs picked, the slot, the IR there); own: the slot of the one picked may be named too.
  const replaces = name => `It replaces \u201c${name}\u201d: you are asked first.`;
  const toSlot = (send, moved) => ({
    irMove: {word: 'Move', title: ([{slot, name}]) => `Move \u201c${name}\u201d from ${slot} to slot`, over: name => `It changes places with \u201c${name}\u201d.`,
             act([{slot, name}], to, over) { send('irMove', {slot, name, to, over: over ? over.name : null}); moved(to); }},
    irCopy: {word: 'Copy', title: all => all.length === 1 ? `Copy \u201c${all[0].name}\u201d to slot` : `Copy ${all.length} IRs to the slots from`, over: replaces,
             act(all, to) { send('irCopy', {from: all.map(({slot, name}) => [slot, name]), to}); }},
    irInto: {word: 'Choose files...', title: () => 'Import to slot, several files to those behind it too', over: replaces, own: true,
             act(_, slot) { send('choose', {kind: 'irsInto', slot}); }},
  });

  // An element of the page, to be found again after a redraw
  const keyOf = node => node.id ? '#' + node.id : node.dataset.favourite ? `[data-favourite="${node.dataset.favourite}"]` : '';

  function make(send, el) {
    const TO_SLOT = toSlot(send, slot => { irs = new Set([slot]); });
    const element = el('div', {id: 'favs'});
    let data = null, form = null;                       // form: {kind, ...} of the open question, or null
    let picked = new Set(), first = 0;                  // the favourites picked, by number, and the one picked last alone
    let irs = new Set(), anchor = 0;                    // the slots picked in the list of IRs
    let opener = '';                                    // the button that opened the question: it has the keys again after it

    const fav = (what, more = {}) => send('fav', {what, ...more});
    const several = () => data.list.filter((_, n) => picked.has(n));
    const chosen = () => { const all = several(); return all.length === 1 ? all[0] : null; };
    const button = (id, text, act, off = false) => {
      const made = el('button', {id, disabled: off}, text);
      made.onclick = act;
      return made;
    };
    // (a question without a field: the keys are on its button that changes nothing)
    function ask(next) {
      opener = document.activeElement && element.contains(document.activeElement) ? keyOf(document.activeElement) : '';
      form = next;
      draw();
      const input = element.querySelector('input');
      if (input) { input.focus({preventScroll: true}); input.select(); } else element.querySelector('#favNo').focus({preventScroll: true});
    }
    function done() {
      form = null;
      draw();
      if (!element.contains(document.activeElement)) (find(opener) || element.querySelector('.favRow.on'))?.focus({preventScroll: true});
    }
    const find = key => { const found = key && element.querySelector(key); return found && !found.disabled ? found : null; };
    const onFloor = () => ORDERS.findIndex(([id]) => id === data.by) < 1;          // (places mean something only in the Floor's own order)
    const shown = () => ordered(data.list, data.by);

    // {number, over, replace} of a save or a paste; the selected one's name goes along.
    function target(place) {
      const to = chosen();
      return place === 'end' || !to ? {} : {number: to.number, over: to.name, replace: place === 'replace'};
    }

    // In parts a message has room for: the host waits for the one without `more` and takes them as one.
    const PART = 100;
    function deleteAll(entries) {
      for (let at = 0; at < entries.length; at += PART) {
        const several = entries.slice(at, at + PART).map(({number, name}) => [number, name]);
        fav('delete', at + PART < entries.length ? {several, more: true} : {several});
      }
    }
    const askDelete = entries => ask(entries.length === 1 ? {kind: 'delete', entry: entries[0]} : {kind: 'several', entries});

    function question() {
      if (!form) return [];
      const [box, ...rest] = questionParts();
      box.classList.add('question');                    // (it stays in sight over a list that is scrolled)
      return [box, ...rest];
    }
    function questionParts() {
      const cancel = button('favNo', 'Cancel', done);
      if (form.kind === 'delete') {
        const {number, name} = form.entry;
        return [el('div', {className: 'buttons'}, el('b', {}, `Delete the favourite \u201c${name}\u201d?`),
                   el('span', {}, 'It is taken from the Floor at once: Undo does not bring it back.'),
                   button('favYes', 'Delete', () => { fav('delete', {number, name}); done(); }), cancel)];
      }
      if (form.kind === 'several') {
        const {entries} = form, all = entries.length === data.list.length ? 'all ' : '';
        return [el('div', {className: 'buttons'}, el('b', {}, `Delete ${all}${entries.length} favourites?`),
                   el('span', {}, 'They are taken from the Floor at once: Undo does not bring them back. Export keeps them in a file.'),
                   button('favYes', 'Delete', () => { deleteAll(entries); picked = new Set(); done(); }), cancel)];
      }
      if (form.kind === 'irClear') {
        const {slots} = form, one = slots.length === 1 && data.irs.find(ir => ir.slot === slots[0]);
        return [el('div', {className: 'buttons'}, el('b', {}, one ? `Clear the IR \u201c${one.name}\u201d?` : `Clear ${slots.length} IRs?`),
                   el('span', {}, 'Presets that use them play without them.'),
                   button('favYes', 'Clear', () => { send('irClear', {slots}); done(); }), cancel)];
      }
      if (TO_SLOT[form.kind]) {
        const {title, word, over: said, own, act} = TO_SLOT[form.kind], {entries} = form, slot = Number(form.value), over = data.irs.find(ir => ir.slot === slot);
        const good = Number.isInteger(slot) && slot >= 1 && slot <= 127 && (own || slot !== entries[0].slot);
        const input = el('input', {id: 'favName', maxLength: 3, value: form.value, inputMode: 'numeric', size: 4});
        const go = () => { if (good) { act(entries, slot, over); done(); } };
        input.oninput = () => { form.value = input.value; draw(); };
        input.onkeydown = event => {
          if (event.key === 'Enter') go(); else if (event.key === 'Escape') done(); else return;
          event.preventDefault();
          event.stopPropagation();
        };
        return [el('div', {className: 'buttons'}, el('b', {}, title(entries)), input,
                   el('span', {id: 'irOver'}, slot === 128 ? '1 to 127. Slot 128 is kept free: captures are tried there.' : !good ? '1 to 127' : over ? said(over.name) : 'This slot is empty.'),
                   button('favYes', word, go, !good), cancel)];
      }
      const input = el('input', {id: 'favName', maxLength: form.kind === 'ir' ? 31 : 16, value: form.value || '', spellcheck: false});
      const place = el('select', {id: 'favPlace'}, ...PLACES.filter(([id]) => id === 'end' || chosen() && (id === 'replace' || onFloor()))
                       .map(([id, text]) => el('option', {value: id}, text)));
      place.value = form.place || 'end';
      input.oninput = () => { form.value = input.value; };
      place.onchange = () => { form.place = place.value; form.sure = false; draw(); };
      const replaces = (form.kind === 'save' || form.kind === 'paste') && place.value === 'replace';
      const go = () => {
        if (replaces && !form.sure) { form.sure = true; draw(); return; }
        if (form.kind === 'save') fav('save', {new: input.value, block: form.block, ...target(place.value)});
        else if (form.kind === 'paste') fav('paste', target(place.value));
        else if (form.kind === 'rename') fav('rename', {number: form.entry.number, name: form.entry.name, new: input.value});
        else send('irRename', {slot: form.entry.slot, name: form.entry.name, new: input.value});
        done();
      };
      input.onkeydown = event => {
        if (event.key === 'Enter') go(); else if (event.key === 'Escape') done(); else return;
        event.preventDefault();
        event.stopPropagation();
      };
      const words = {save: form.block && `Save \u201c${form.block.name}\u201d as`, paste: `Paste \u201c${data.copied}\u201d`,
                     rename: form.entry && `Rename \u201c${form.entry.name}\u201d to`, ir: form.entry && `Rename IR ${form.entry.slot} to`};
      const word = form.sure ? `Replace \u201c${chosen() && chosen().name}\u201d` : {save: 'Save', paste: 'Paste'}[form.kind] || 'Rename';
      return [el('div', {className: 'buttons'}, el('b', {}, words[form.kind]), ...(form.kind === 'paste' ? [] : [input]),
                 ...(form.kind === 'save' || form.kind === 'paste' ? [place] : []), button('favYes', word, go), cancel)];
    }

    // What puts a favourite into the preset: on the selected block, or in the empty place selected. null: neither.
    function useOf({number, name}) {
      if (data.place) return () => fav('add', {number, name, at: data.place});
      return data.block ? () => fav('use', {number, name}) : null;
    }

    function actions() {
      const one = chosen(), at = one && {number: one.number, name: one.name};
      const move = by => () => { fav('move', {...at, by}); picked = new Set([one.number + by]); };
      const use = one && useOf(one), pairs = several().map(({number, name}) => [number, name]);
      return el('div', {className: 'buttons'},
        button('favUse', data.place ? 'Put in the empty place' : data.block ? `Use on ${data.block.name}` : 'Use on the block', use, !use),
        button('favSave', 'Save block...', () => ask({kind: 'save', block: data.block, value: data.block.name.slice(0, 16)}), !data.block),
        button('favRename', 'Rename...', () => ask({kind: 'rename', entry: one, value: one.name}), !one),
        button('favUp', 'Move up', move(-1), !one || !onFloor() || one.number === 0),
        button('favDown', 'Move down', move(1), !one || !onFloor() || one.number === data.list.length - 1),
        button('favCopy', 'Copy', () => fav('copy', at), !one),
        button('favPaste', 'Paste...', () => ask({kind: 'paste'}), !data.copied),
        button('favDelete', 'Delete...', () => askDelete(several()), !picked.size),
        button('favAll', 'Select all', () => { picked = new Set(data.list.keys()); draw(); }, !data.list.length),
        button('favClear', 'Clear all...', () => askDelete(data.list), !data.list.length),
        button('favExport', 'Export...', () => send('choose', {kind: one ? 'exportFavourite' : 'favExport', picked: pairs}), !picked.size),
        button('favExportAll', 'Export all...', () => send('choose', {kind: 'exportFavourites'}), !data.list.length),
        button('favImport', 'Import...', () => send('choose', {kind: 'importFavourites'})));
    }

    // The buttons over a list as the menu of a right-click on one of its rows, which is picked first unless it is among those picked
    function menuOf(event, there, row, buttons) {
      if (!there) row.onclick({});
      contextMenu(event, [...buttons().children].map(made => ({label: made.textContent, on: !made.disabled, do: () => made.click()})));
    }

    function orders() {
      const box = el('select', {id: 'favBy'}, ...ORDERS.map(([id, text]) => el('option', {value: id}, text)));
      box.value = data.by || 'device';
      box.onchange = () => fav('sort', {by: box.value});
      return box;
    }

    const REST = 250;                                     // ms the pointer stays on a grip before its file is asked for
    let resting = 0;
    // A row's grip, dragged into a folder: its file as Export makes it, or those of all picked when it is one of them.
    function grip(asked) {
      const dragOut = how => send('dragOut', {do: how, ...asked()});
      const handle = el('i', {className: 'grip', title: 'Drag to a folder', draggable: true});
      handle.onpointerenter = () => { resting = setTimeout(() => dragOut('make'), REST); };   // (not for a pointer that only passes)
      handle.onpointerleave = () => clearTimeout(resting);
      handle.onpointerdown = () => { clearTimeout(resting); dragOut('make'); };
      handle.onclick = event => { event.stopPropagation(); dragOut('make'); };
      handle.ondblclick = event => event.stopPropagation();
      handle.ondragstart = event => { event.preventDefault(); dragOut('go'); };
      return handle;
    }
    function dragFavourites(n) {
      const all = picked.has(n) ? several() : [data.list[n]];
      return {what: 'fav', name: all[0].name, items: all.map(({number, name}) => [number, name])};
    }

    function rows() {
      const order = shown(), numbers = order.map(entry => entry.number);
      let heading = null;
      return order.flatMap(entry => {
        const n = entry.number, category = entry.category || 'Other';
        const row = el('button', {className: 'favRow' + (picked.has(n) ? ' on' : '')}, el('span', {}, String(n + 1)),
                       el('b', {}, entry.name), el('span', {}, entry.model), grip(() => dragFavourites(n)));
        row.dataset.favourite = n;
        row.onclick = event => { [picked, first] = pick(numbers, picked, first, n, event); form = null; draw(); if (event.detail === 2 && picked.size === 1) (useOf(entry) || (() => {}))(); };
        row.oncontextmenu = event => menuOf(event, picked.has(n), row, actions);
        if (data.by !== 'category' || category === heading) return [row];
        heading = category;
        return [el('h3', {}, category), row];
      });
    }

    function irActions() {
      const slots = [...irs].sort((a, b) => a - b), entry = slots.length === 1 && data.irs.find(ir => ir.slot === slots[0]);
      const entries = data.irs.filter(ir => irs.has(ir.slot));
      return el('div', {className: 'buttons'},
        button('irImport', 'Import...', () => send('choose', {kind: 'irs'})),
        button('irInto', 'Import to slot...', () => ask({kind: 'irInto', value: String(slots[0] || '')})),
        button('irExport', 'Export...', () => send('choose', {kind: 'irExport', slots}), !slots.length),
        button('irRename', 'Rename...', () => ask({kind: 'ir', entry, value: entry.name}), !entry),
        button('irMove', 'Move...', () => ask({kind: 'irMove', entries, value: ''}), !entry),
        button('irCopy', 'Copy to...', () => ask({kind: 'irCopy', entries, value: ''}), !slots.length),
        button('irClear', 'Clear...', () => ask({kind: 'irClear', slots}), !slots.length),
        button('irAll', 'Select all', () => { irs = new Set(data.irs.map(ir => ir.slot)); draw(); }, !data.irs.length));
    }

    function pickIr(slot, event) {
      [irs, anchor] = pick(data.irs.map(ir => ir.slot), irs, anchor, slot, event);
      form = null;
      draw();
    }

    function irRows() {
      return data.irs.map(ir => {
        const row = el('button', {className: 'favRow' + (irs.has(ir.slot) ? ' on' : ''), id: 'ir' + ir.slot}, el('span', {}, String(ir.slot)), el('b', {}, ir.name),
                       grip(() => ({what: 'ir', items: irs.has(ir.slot) ? [...irs].sort((a, b) => a - b) : [ir.slot], name: ir.name})));
        row.onclick = event => pickIr(ir.slot, event);
        row.ondblclick = () => ask({kind: 'ir', entry: ir, value: ir.name});
        row.oncontextmenu = event => menuOf(event, irs.has(ir.slot), row, irActions);
        return row;
      });
    }

    function draw() {
      if (!data) { element.replaceChildren(el('p', {className: 'note'}, 'Reading\u2026')); return; }
      const scrolled = element.parentNode ? element.parentNode.scrollTop : 0, had = document.activeElement;
      const key = element.contains(had) ? keyOf(had) : '', from = had.type === 'text' ? [had.selectionStart, had.selectionEnd] : null;
      const ofIrs = form && form.kind.startsWith('ir'), asking = question();
      // (two lists, side by side in a wide window)
      element.replaceChildren(
        el('section', {}, actions(), ...(ofIrs ? [] : asking), el('h2', {}, 'Favourites', orders()),
           ...(data.list.length ? rows() : [el('p', {className: 'note'}, 'There are none.')])),
        el('section', {}, el('h2', {}, 'IRs'), irActions(), ...(ofIrs ? asking : []), ...irRows()));
      if (element.parentNode) element.parentNode.scrollTop = scrolled;
      const again = find(key);                          // (what had the keys has them again)
      if (again) { again.focus({preventScroll: true}); if (from) again.setSelectionRange(...from); }
    }

    return {
      element,
      update(next) {
        const was = data ? data.list : [], one = picked.size === 1;
        data = next;
        // (one stays at its place in the list, as after a move; of several only those that are still what they were)
        picked = new Set([...picked].map(n => one ? Math.min(n, data.list.length - 1) : n)
          .filter(n => data.list[n] && (one || was[n] && was[n].name === data.list[n].name)));
        irs = new Set(data.irs.map(ir => ir.slot).filter(slot => irs.has(slot)));
        if (form && form.kind === 'paste' && !data.copied) form = null;
        if (element.querySelector('input') !== document.activeElement || !form) draw();      // (not under the typing)
      },
      draw,
      // The open question is answered no; whether there was one
      cancel() { const open = !!form; if (open) done(); return open; },
    };
  }
  return {make};
})();
if (typeof module !== 'undefined') module.exports = {FavView};
