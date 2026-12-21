// The layouts' panes on the Mac (slice 3-5): the bridge between the launcher and pane_host_macos.m, in place of the
// FocusView.exe process Windows starts for the Workbench and Focus Mode (focus_view.cs). The launcher's stand-in for
// that process (workbench_macos.MacPaneProcess) posts each command as 'paneCommand'; it runs here on HX Edit's main
// thread (hx_nam_dispatch), an "open" with HX Edit's window (hx_pane_window). The panes' events come back as
// 'paneEvent'. The Unbound menu in HX Edit's menu bar (hx_unbound_menu) is made here; a choice in it comes back as
// 'unboundMenu', and the launcher moves its check with 'unboundMenu' {checked, hidden}. The start-up cover (slice 3-7c,
// hx_start_cover): 'startCover' from the launcher, its events back as 'startCover' {event}. HX Edit's own Quit (slice
// 4-8b2, hx_editor_quit): 'editorQuit' from the launcher once the send window has the Floor's link, how it was asked
// back as 'editorQuit' {how: 'menu' | 'terminate'}. The library's file dialogs (slice 4-9, hx_choose): 'choose' {kind,
// id} from the launcher, what was chosen back as 'chosen' {value: {kind, id, paths}} (nothing on Cancel) or {error}.
// The page's Save and Export (slice 4-10, hx_editor_menu): 'editorMenu' {item: save | preset | setlist} from the
// launcher, HX Edit's own File menu item sent from inside; how back as 'editorMenu' {item, how: menu | disabled |
// missing}. The send window to the front (asked 2026-12-12, hx_bring_forward): 'bringForward' {pid} from the launcher,
// HX Edit (the active app) hands activation to the window's process; how back as 'bringForward' {pid, how}. Mac-only.
// Functions only: the script's other files share its top level.

// focus_view.js's view of the library view on the Mac: everything nam_view.js gives, without the status strip's
// colour write (statusStrip searches HX Edit's widget memory for Windows' colours and writes where it finds one; not
// looked at on the Mac). The methods still run on the view itself (its prototype).
function focusNamViewMac(view) {
  return Object.create(view, {statusStrip: {value: undefined}});
}

function installPaneHostMac() {
  const library = Process.getModuleByName('pane-host-macos.dylib');
  const dispatch = new NativeFunction(library.getExportByName('hx_nam_dispatch'), 'void', ['pointer']);
  const paneWindow = new NativeFunction(library.getExportByName('hx_pane_window'), 'long', []);
  const pane = new NativeFunction(library.getExportByName('hx_pane'), 'void', ['pointer', 'pointer']);
  const menu = new NativeFunction(library.getExportByName('hx_unbound_menu'), 'void', ['pointer', 'pointer']);
  const cover = new NativeFunction(library.getExportByName('hx_start_cover'), 'void', ['pointer', 'pointer']);
  const quit = new NativeFunction(library.getExportByName('hx_editor_quit'), 'long', []);
  const choose = new NativeFunction(library.getExportByName('hx_choose'), 'void', ['pointer', 'pointer']);
  const editorMenu = new NativeFunction(library.getExportByName('hx_editor_menu'), 'long', ['pointer']);
  const bringForward = new NativeFunction(library.getExportByName('hx_bring_forward'), 'void', ['pointer', 'pointer']);
  const read = json => { try { return JSON.parse(json.readUtf8String()); } catch (_) { return null; } };
  // (kept alive by the closures below: a collected callback would leave the host calling freed code)
  const paneEvents = new NativeCallback(json => {
    const event = read(json);
    if (event) send({type: 'paneEvent', event});
  }, 'void', ['pointer']);
  const menuEvents = new NativeCallback(json => {
    const event = read(json);
    if (event && event.type === 'menu' && typeof event.name === 'string') send({type: 'unboundMenu', name: event.name});
  }, 'void', ['pointer']);
  // (the start-up cover's events, slice 3-7c: on, shown {window}, off {why})
  const coverEvents = new NativeCallback(json => {
    const event = read(json);
    if (event) send({type: 'startCover', event});
  }, 'void', ['pointer']);
  // (the library's file dialogs, slice 4-9: the panel's answer, {kind, id, paths} or {error})
  const chooseEvents = new NativeCallback(json => {
    const event = read(json);
    if (event && typeof event.error === 'string') send({type: 'chosen', error: event.error});
    else if (event && Array.isArray(event.paths)) send({type: 'chosen', value: {kind: event.kind, id: event.id, paths: event.paths}});
  }, 'void', ['pointer']);
  // (the send window to the front: how it went, {pid, how})
  const forwardEvents = new NativeCallback(json => {
    const event = read(json);
    if (event && Number.isInteger(event.pid) && typeof event.how === 'string') send({type: 'bringForward', pid: event.pid, how: event.how});
  }, 'void', ['pointer']);
  const queue = [];
  const drain = new NativeCallback(() => {
    const run = queue.shift();
    if (run) run();
  }, 'void', []);
  function onMain(run) {
    queue.push(run);
    dispatch(drain);
  }
  function paneCommand(command) {
    if (!command || typeof command !== 'object') return;
    onMain(() => {
      const full = command.type === 'open' ? {...command, window: paneWindow().toNumber()} : command;
      pane(Memory.allocUtf8String(JSON.stringify(full)), paneEvents);
    });
  }
  function menuCommand(command) {
    onMain(() => menu(Memory.allocUtf8String(JSON.stringify(command)), menuEvents));
  }
  function listenPanes() {
    recv('paneCommand', message => {
      paneCommand(message.payload);
      listenPanes();
    });
  }
  function listenMenu() {
    recv('unboundMenu', message => {
      const {checked, hidden, ticked} = message.payload || {};
      const command = {};
      if (typeof checked === 'string') command.checked = checked;
      if (Array.isArray(hidden) && hidden.every(name => typeof name === 'string')) command.hidden = hidden;
      if (ticked && typeof ticked === 'object')
        command.ticked = Object.fromEntries(Object.entries(ticked).filter(([, on]) => typeof on === 'boolean'));
      if (Object.keys(command).length) menuCommand(command);
      listenMenu();
    });
  }
  function listenCover() {
    recv('startCover', message => {
      const command = message.payload;
      if (command && typeof command === 'object') onMain(() => cover(Memory.allocUtf8String(JSON.stringify(command)), coverEvents));
      listenCover();
    });
  }
  function listenQuit() {
    recv('editorQuit', () => {
      onMain(() => send({type: 'editorQuit', how: Number(quit()) === 1 ? 'menu' : 'terminate'}));
      listenQuit();
    });
  }
  function listenChoose() {
    recv('choose', message => {
      const {kind, id} = message.payload || {};
      if (typeof kind === 'string') onMain(() => choose(Memory.allocUtf8String(JSON.stringify({kind, id: typeof id === 'string' ? id : null})), chooseEvents));
      listenChoose();
    });
  }
  function listenEditorMenu() {
    recv('editorMenu', message => {
      const item = (message.payload || {}).item;
      if (['save', 'preset', 'setlist'].includes(item)) onMain(() => {
        const sent = Number(editorMenu(Memory.allocUtf8String(item)));
        send({type: 'editorMenu', item, how: sent === 1 ? 'menu' : sent === -1 ? 'disabled' : 'missing'});
      });
      listenEditorMenu();
    });
  }
  function listenBringForward() {
    recv('bringForward', message => {
      const pid = (message.payload || {}).pid;
      if (Number.isInteger(pid) && pid > 0) onMain(() => bringForward(Memory.allocUtf8String(JSON.stringify({pid, ms: 5000})), forwardEvents));
      listenBringForward();
    });
  }
  // (slice 4-5b: Level presets, as Windows' HX Unbound menu has it; never checked. Hidden until the launcher says
  // Level is on: Windows has the menu only when it is)
  // (slice 4-13: what Windows' Classic HX Unbound button has and the Mac's shared code does; '-' a separator, 'tick' an
  // item ticked on its own, by the launcher's 'ticked'. On the Mac the menu bar is there in every layout, so the switches
  // for both come first (Larger gear pictures is Classic's Large pictures and the Workbench's switch at once,
  // workbench.FILL_PICTURES) and the ones for HX Edit's own screen say Classic)
  menuCommand({items: [['workbench', 'Workbench'], ['focus', 'Focus Mode'], ['classic', 'Classic'],
    ['level', 'Level presets…'], ['-', ''], ['look', 'Floor look…'], ['library', 'NAM library…'], ['checkSlots', 'Check Floor slots'], ['-', ''],
    ['chainLarge', 'Larger gear pictures', 'tick'], ['realNames', 'Real gear names (next start)', 'tick'], ['-', ''],
    ['irDots', 'Classic: Mark NAM slots', 'tick'], ['chainArt', 'Classic: 3D pictures in the signal chain', 'tick'],
    ['chainNames', 'Classic: Block names under large pictures', 'tick'], ['chainGlow', 'Classic: Glow behind them', 'tick']],
    checked: 'classic', hidden: ['level']});
  listenPanes();
  listenMenu();
  listenCover();
  listenQuit();
  listenChoose();
  listenEditorMenu();
  listenBringForward();
  return {paneCommand, menuCommand};
}
