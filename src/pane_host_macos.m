// Panes over HX Edit's window on macOS: WKWebViews inside HX Edit's own process, loaded with the hooks
// (DYLD_INSERT_LIBRARIES). The Windows build runs each pane as its own WebView2 process placed over HX Edit's window
// (focus_view.cs, tone_browser.cs); here one library hosts every kind:
//   tone  TONE3000's catalog and the import card (what tone_browser_macos.m was);
//   page  one local page (the library page) served from local folders, with the same contract as focus_view.cs:
//         only that page, no other address, new window, download or external program; messages from the page are
//         JSON {name, value} up to 4096 bytes; messages to it wait until it has loaded.
//   workbench, focus  the layouts' pages (slice 3-5: the Workbench with Classic+ and Rig on stage, Focus Mode), page
//         panes as focus_view.cs's window: dark, told when shown, the keyboard given back when hidden.
//   meter  the DSP meter on Classic's redo row (slice 4-17; Windows: NamLibrary.exe --dsp-meter): a plain view that
//         only draws, never takes a click.
// One pane of each kind at a time: opening a kind again closes its last pane, never another kind's.
// The Unbound menu (hx_unbound_menu) in HX Edit's menu bar is the way to the layouts.
// Commands and events are JSON. Every call runs on the main thread (hx_nam_dispatch).
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#include <pthread.h>
#include <stdatomic.h>
#include <time.h>

typedef void (*PaneMessage)(const char *);

// ---------------------------------------------------------------------------------------------------------------
// The start-up hold (slice 5f-3). HX Edit builds its library (and the NAM tab's list) early in its start-up; the
// view's hooks must be in before that, or the NAM list is a plain list with no slot numbers (Floor test 2, slice 5).
// The gadget's own on_load "wait" does not hold: a client's attach releases it before any script loads (measured with
// Frida 17.5.2). So this library holds HX Edit's main thread in its initializer, which dyld runs before HX Edit's own
// initializers and main, until the hooks call hx_hooks_ready(), or until the launcher's timeout passes (HX Edit then
// starts without waiting, and stderr says so). The launcher sets HX_UNBOUND_HOLD_MS and inserts the gadget before
// this library, so the gadget's initializer (its listener) has run when this one waits. Without the variable (the
// probes, a plain dlopen) nothing is held.

enum { HoldNone, HoldWaiting, HoldReleased, HoldTimedOut };
static _Atomic int holdState = HoldNone;
static dispatch_semaphore_t holdSignal;
static uint64_t holdStart;

static long ElapsedMs(void) {
    return (long)((clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - holdStart) / NSEC_PER_MSEC);
}

__attribute__((constructor)) static void HoldUntilHooks(void) {
    const char *setting = getenv("HX_UNBOUND_HOLD_MS");
    if (!setting) return;
    long timeout = strtol(setting, NULL, 10);
    unsetenv("HX_UNBOUND_HOLD_MS");                          // (never inherited by what HX Edit starts)
    if (timeout <= 0 || !pthread_main_np()) return;
    holdSignal = dispatch_semaphore_create(0);
    holdStart = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    atomic_store(&holdState, HoldWaiting);
    fprintf(stderr, "HX Edit Unbound: start-up hold: HX Edit waits for the hooks (up to %ld ms)\n", timeout);
    long waited = dispatch_semaphore_wait(holdSignal, dispatch_time(DISPATCH_TIME_NOW, (int64_t)timeout * NSEC_PER_MSEC));
    int expected = HoldWaiting;
    if (waited != 0 && atomic_compare_exchange_strong(&holdState, &expected, HoldTimedOut)) {
        fprintf(stderr, "HX Edit Unbound: start-up hold timed out after %ld ms: HX Edit starts before the hooks are in "
                "(the NAM list may show no slot numbers)\n", ElapsedMs());
    } else {
        fprintf(stderr, "HX Edit Unbound: start-up hold released by the hooks after %ld ms\n", ElapsedMs());
    }
}

// Called by the hooks once installed (or after a failed install: HX Edit is never left waiting on them). Answers the
// milliseconds HX Edit was held, -1 when nothing was held, -2 when the hold had already timed out.
long hx_hooks_ready(void) {
    int expected = HoldWaiting;
    if (atomic_compare_exchange_strong(&holdState, &expected, HoldReleased)) {
        long held = ElapsedMs();
        dispatch_semaphore_signal(holdSignal);
        return held;
    }
    return expected == HoldTimedOut ? -2 : -1;
}

void hx_nam_dispatch(void (*run)(void)) {
    dispatch_async(dispatch_get_main_queue(), ^{ run(); });
}

// Floor look's Send to Floor / Apply now / Check the Floor again (slice 4-8b2): HX Edit closes as its own Quit closes it
// (it asks about unsaved changes itself), from inside, with no Apple Events: its app menu's Quit item (the item whose
// action is terminate:) sent as the menu sends it, else terminate:. Called on the main thread; the action runs from
// the run loop once this returns, not inside a main-queue block, so HX Edit's question (a modal loop) sees the main
// queue drain as a Quit chosen from the menu does. 1: its Quit item; 2: terminate:.
long hx_editor_quit(void) {
    NSMenuItem *quit = nil;
    for (NSMenuItem *item in NSApp.mainMenu.itemArray.firstObject.submenu.itemArray) {
        if (item.action == @selector(terminate:)) { quit = item; break; }
    }
    CFRunLoopPerformBlock(CFRunLoopGetMain(), kCFRunLoopDefaultMode, ^{
        if (quit) [NSApp sendAction:quit.action to:quit.target from:quit];
        else [NSApp terminate:nil];
    });
    CFRunLoopWakeUp(CFRunLoopGetMain());
    return quit ? 1 : 2;
}

static NSString *JSONText(id value);

// The send window to the front (asked 2026-12-12; the owner chose the Mac-only way). Windows puts a newly started
// program's window in front by itself; macOS does not for a background Python's Tk window, which came up behind HX Edit.
// HX Edit is the active app when Send to Floor / Apply now / Check the Floor again is pressed, so it hands activation to
// the window's process: NSRunningApplication activateFromApplication (macOS 14's cooperative activation: only the active
// app may) or, before 14, activateWithOptions. The process registers as an app only once Tk is up (0.4 s warm, 2.6 s cold
// measured on this Mac), so it is looked for, and a refusal asked again, every 0.2 s until {"ms"} (5 s) has passed.
// {"pid", "ms"}; the answer once: {"pid", "how": "activated" | "refused" | "missing"}. Called on the main thread.
void hx_bring_forward(const char *json, PaneMessage message) {
    @autoreleasepool {
        if (!json || !message) return;
        NSData *data = [NSData dataWithBytes:json length:strlen(json)];
        NSDictionary *command = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![command isKindOfClass:NSDictionary.class] || ![command[@"pid"] isKindOfClass:NSNumber.class]) return;
        pid_t pid = [command[@"pid"] intValue];
        if (pid <= 0 || pid == getpid()) return;
        double limit = [command[@"ms"] isKindOfClass:NSNumber.class] ? MIN(MAX([command[@"ms"] doubleValue], 0), 30000) : 5000;
        NSDate *until = [NSDate dateWithTimeIntervalSinceNow:limit / 1000.0];
        __block void (^look)(void);
        void (^answer)(NSString *) = ^(NSString *how) {
            NSString *text = JSONText(@{@"pid": @(pid), @"how": how});
            if (text) message(text.UTF8String);
        };
        __block BOOL found = NO;
        look = ^{
            NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
            BOOL done = NO;
            if (app && !app.terminated) {
                found = YES;
                if (@available(macOS 14.0, *))
                    done = [app activateFromApplication:NSRunningApplication.currentApplication options:0];
                else
                    done = [app activateWithOptions:NSApplicationActivateIgnoringOtherApps];
            }
            // (Floor run s87: found as Tk was still making it a regular app, refused, never asked again; a refusal is
            // asked again until the limit, as a process not yet an app is)
            if (done) {
                answer(@"activated");
                look = nil;
            } else if (until.timeIntervalSinceNow <= 0) {
                answer(found ? @"refused" : @"missing");
                look = nil;
            } else {
                void (^again)(void) = look;
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.2 * NSEC_PER_SEC)), dispatch_get_main_queue(), again);
            }
        };
        look();
    }
}

// The Workbench's Save and the Presets view's Export preset / Export setlist (slice 4-10), as focus_view.cs has them on
// Windows (Ctrl+S, File > Export Preset / Export Setlist posted as the menu posts them): HX Edit's own File menu item,
// found by its title (HX Edit 3.82 Mac's MainMenu.nib and its live File menu, read in Floor run s68: MAC-PLAN.md,
// "Slice 4-10, scope"; three dots or an ellipsis), validated by HX Edit first ([menu update]), then sent as the menu sends
// it, from the run loop once this returns (as hx_editor_quit: HX Edit's save dialog runs its own modal loop, and the
// panes' queued commands must not wait behind it). No Apple Events, no keys. Called on the main thread. 1: sent;
// -1: HX Edit does not offer it now (disabled or hidden); 0: no such item (or no File menu).
static NSString *MenuWords(NSString *title) {
    NSString *words = [title stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    if ([words hasSuffix:@"..."]) words = [words substringToIndex:words.length - 3];
    else if ([words hasSuffix:@"…"]) words = [words substringToIndex:words.length - 1];
    return [words stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
}

long hx_editor_menu(const char *item) {
    @autoreleasepool {
        if (!item) return 0;
        NSDictionary<NSString *, NSString *> *titles = @{@"save": @"Save Preset", @"preset": @"Export Preset...",
                                                         @"setlist": @"Export Setlist..."};
        NSString *title = titles[[NSString stringWithUTF8String:item] ?: @""];
        if (!title) return 0;
        NSMenu *file = nil;
        for (NSMenuItem *top in NSApp.mainMenu.itemArray) {
            if (top.submenu && [MenuWords(top.title) isEqualToString:@"File"]) { file = top.submenu; break; }
        }
        if (!file) return 0;
        [file update];
        NSMenuItem *found = nil;
        for (NSMenuItem *candidate in file.itemArray) {
            if (!candidate.isSeparatorItem && [MenuWords(candidate.title) isEqualToString:MenuWords(title)]) { found = candidate; break; }
        }
        if (!found) return 0;
        if (!found.isEnabled || found.isHidden) return -1;
        CFRunLoopPerformBlock(CFRunLoopGetMain(), kCFRunLoopDefaultMode, ^{
            NSInteger index = [file indexOfItem:found];
            if (index >= 0) [file performActionForItemAtIndex:index];
        });
        CFRunLoopWakeUp(CFRunLoopGetMain());
        return 1;
    }
}

// HX Edit's main window: the window a pane opens over.
NSInteger hx_pane_window(void) {
    NSWindow *window = NSApp.keyWindow ?: NSApp.mainWindow;
    if (window.canBecomeMainWindow) return window.windowNumber;
    for (NSWindow *candidate in NSApp.orderedWindows) {
        if (candidate.isVisible && candidate.canBecomeMainWindow) return candidate.windowNumber;
    }
    return 0;
}

NSInteger hx_tone_window(void) { return hx_pane_window(); }

static NSString *JSONText(id value) {
    if (!value || ![NSJSONSerialization isValidJSONObject:@[value]]) return nil;
    NSData *data = [NSJSONSerialization dataWithJSONObject:@[value] options:0 error:nil];
    NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    return text.length >= 2 ? [text substringWithRange:NSMakeRange(1, text.length - 2)] : nil;   // (fragments too)
}

// The Workbench library's file dialogs (slice 4-9), as focus_view.cs Choose has them on Windows: {"kind", "id"} from the
// script, on HX Edit's main thread. An NSOpenPanel as a sheet on HX Edit's main window (the window a pane opens over);
// what was chosen goes back as {"kind", "id", "paths"}; Cancel sends nothing. The picture is made a PNG by the launcher.
static PaneMessage chooseMessage;
void hx_choose(const char *json, PaneMessage message) {
    @autoreleasepool {
        if (!json) return;
        NSData *data = [NSData dataWithBytes:json length:strlen(json)];
        NSDictionary *command = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![command isKindOfClass:NSDictionary.class]) return;
        NSString *kind = command[@"kind"];
        id identity = [command[@"id"] isKindOfClass:NSString.class] ? command[@"id"] : NSNull.null;
        // (settingsSave, settingsOpen: the Floor settings page's Back up and Restore, a .json file; slice 9-6)
        NSArray *kinds = @[@"nam", @"namFolder", @"picture", @"export", @"settingsSave", @"settingsOpen"];
        if (![kind isKindOfClass:NSString.class] || ![kinds containsObject:kind]) return;
        chooseMessage = message;
        BOOL saving = [kind isEqual:@"settingsSave"], settings = saving || [kind isEqual:@"settingsOpen"];
        NSOpenPanel *open = saving ? nil : [NSOpenPanel openPanel];
        NSSavePanel *panel = saving ? [NSSavePanel savePanel] : open;     // (an open panel is a save panel too)
        BOOL folder = [kind isEqual:@"namFolder"] || [kind isEqual:@"export"];
        open.canChooseFiles = !folder;
        open.canChooseDirectories = folder;
        open.allowsMultipleSelection = [kind isEqual:@"nam"];
        panel.canCreateDirectories = saving || [kind isEqual:@"export"];
        if (saving) panel.nameFieldStringValue = @"HX Unbound settings.json";
        panel.message = saving ? @"Back up the Unbound settings" : settings ? @"Restore Unbound settings from a file"
            : [kind isEqual:@"nam"] ? @"Import NAM files"
            : [kind isEqual:@"export"] ? @"Export the capture to this folder"
            : [kind isEqual:@"namFolder"] ? @"Import every .nam file in this folder and its subfolders" : @"Choose a picture";
        panel.prompt = saving ? @"Save" : settings ? @"Open" : [kind isEqual:@"export"] ? @"Export" : [kind isEqual:@"picture"] ? @"Choose" : @"Import";
        NSArray *extensions = settings ? @[@"json"] : [kind isEqual:@"nam"] ? @[@"nam"]
            : [kind isEqual:@"picture"] ? @[@"png", @"jpg", @"jpeg", @"webp", @"gif", @"bmp"] : nil;
        // (allowedFileTypes: the app's target is macOS 11, where allowedContentTypes would need UniformTypeIdentifiers)
        if (extensions) panel.allowedFileTypes = extensions;
        void (^done)(NSModalResponse) = ^(NSModalResponse result) {
            if (result != NSModalResponseOK || !chooseMessage) return;
            NSMutableArray *paths = [NSMutableArray array];
            for (NSURL *url in saving ? (panel.URL ? @[panel.URL] : @[]) : open.URLs) if (url.isFileURL && url.path) [paths addObject:url.path];
            if (!paths.count) return;
            NSString *answer = JSONText(@{@"kind": kind, @"id": identity, @"paths": paths});
            if (answer) chooseMessage(answer.UTF8String);
        };
        NSInteger shown = hx_pane_window();
        NSWindow *window = shown ? [NSApp windowWithWindowNumber:shown] : nil;
        if (window) [panel beginSheetModalForWindow:window completionHandler:done];
        else done([panel runModal]);
    }
}

// ---------------------------------------------------------------------------------------------------------------
// What every pane does: sit in HX Edit's content view at the bounds the hooks give (HX Edit's top-left coordinates),
// above HX Edit's own panels, and report to the hooks under its session.

// A pane's own view: no hit test finds it while the window host passes on a click it posted for HX Edit
// (window_host_macos.m hx_ui_through_panes); the user's own clicks reach the pane as before.
int hx_ui_through_panes(void);
@interface HXPaneView : NSView
@property BOOL passThrough;   // (the meter: every click goes to HX Edit)
@end
@implementation HXPaneView
- (NSView *)hitTest:(NSPoint)point { return self.passThrough || hx_ui_through_panes() ? nil : [super hitTest:point]; }
@end

@interface HXPane : NSObject
@property (weak) NSView *host;
@property NSView *view;
@property NSNumber *session;
@property NSString *kind;
@property NSDictionary *bounds;
@property (assign) PaneMessage message;
- (BOOL)build:(NSDictionary *)command;
- (void)arrange:(NSSize)size;
- (CGFloat)smallest;
- (void)receive:(NSDictionary *)command;
- (void)stop;
@end

@implementation HXPane

- (void)emitEvent:(NSDictionary *)event {
    NSMutableDictionary *full = event.mutableCopy;
    full[@"session"] = self.session;
    NSString *json = JSONText(full);
    if (json && self.message) self.message(json.UTF8String);
}

- (void)emit:(NSString *)kind value:(NSString *)value {
    [self emitEvent:@{@"type": kind, @"value": value ?: @""}];
}

- (BOOL)open:(NSWindow *)window command:(NSDictionary *)command {
    self.host = window.contentView;
    if (!self.host) return NO;
    self.view = [[HXPaneView alloc] initWithFrame:NSZeroRect];
    self.view.hidden = YES;
    [self.host addSubview:self.view positioned:NSWindowAbove relativeTo:nil];
    if (![self build:command]) { [self.view removeFromSuperview]; return NO; }
    self.bounds = command[@"bounds"];
    [self layout];
    return YES;
}

- (BOOL)build:(NSDictionary *)command { return YES; }
- (void)arrange:(NSSize)size {}
// A page pane under 60 points a side is hidden; the meter is a row ~29 points tall.
- (CGFloat)smallest { return 60; }
- (void)stop {}

- (void)close {
    [self stop];
    [self.view removeFromSuperview];
}

// HX Edit draws its panels as layers it adds straight to its content view's layer, after ours: a panel it builds
// later (the NAM block's, once Select Tone inserts the block) covered the TONE3000 pane, which went on running unseen
// with the audition on User IR 128 (Floor test 2026-12-06). Sibling layers stack by zPosition before their order.
// A pane placed over a layout pane ("over" in its bounds: TONE3000 over the Workbench's lower panel, slice 3-6) goes
// above them (Windows: the Workbench stops raising itself, set_raise(False)).
- (void)raise {
    self.view.wantsLayer = YES;
    self.view.layer.zPosition = [self.bounds[@"over"] boolValue] ? 1001 : 1000;
}

- (void)layout {
    [self raise];
    CGFloat x = [self.bounds[@"x"] doubleValue], y = [self.bounds[@"y"] doubleValue];
    CGFloat w = [self.bounds[@"w"] doubleValue], h = [self.bounds[@"h"] doubleValue];
    self.view.hidden = ![self.bounds[@"visible"] boolValue] || w < self.smallest || h < self.smallest;
    if (self.view.hidden) return;
    CGFloat bottom = self.host.isFlipped ? y : NSHeight(self.host.bounds) - y - h;
    self.view.frame = NSMakeRect(x, bottom, w, h);
    [self arrange:NSMakeSize(w, h)];
}

// Commands every kind takes; the rest are the kind's own.
- (void)command:(NSDictionary *)command {
    NSString *type = command[@"type"];
    if ([type isEqual:@"focus"]) {
        // The pane's button clicked while it is open: bring it back over HX Edit's panels.
        [self layout];
    } else if ([type isEqual:@"bounds"]) {
        self.bounds = command;
        [self layout];
    } else {
        [self receive:command];
    }
}

- (void)receive:(NSDictionary *)command {}

@end

// ---------------------------------------------------------------------------------------------------------------
// TONE3000: the catalog (tone3000.com only, and the sign-in callback on 127.0.0.1) above the import card.

static BOOL IsToneURL(NSURL *url) {
    return [url.scheme isEqual:@"https"] && !url.user && !url.password &&
        (!url.port || url.port.integerValue == 443) &&
        ([url.host isEqual:@"www.tone3000.com"] || [url.host isEqual:@"tone3000.com"]);
}

@interface HXTonePane : HXPane <WKNavigationDelegate, WKScriptMessageHandler, WKUIDelegate>
@property WKWebView *catalog;
@property WKWebView *card;
@property NSURL *callback;
@property NSURL *catalogPage;
@property NSMutableDictionary *status;
@property BOOL hasTone;
@property BOOL library;
@property BOOL retry;
@end

// The card's window.chrome.webview (slice 6-2): library_card.html talks only through it, as in tone_browser.cs's card
// view; tone_card.html takes it first too. Strings to hxToneCard, as the card's own postMessage sent them.
static NSString *const CardBridge =
    @"(() => {\n"
     "  const handler = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.hxToneCard;\n"
     "  if (!handler) return;\n"
     "  window.chrome = window.chrome || {};\n"
     "  window.chrome.webview = {\n"
     "    postMessage: message => handler.postMessage(String(message)),\n"
     "    addEventListener: () => {},\n"
     "    removeEventListener: () => {},\n"
     "  };\n"
     "})();\n";

@implementation HXTonePane

- (BOOL)build:(NSDictionary *)command {
    self.status = [NSMutableDictionary dictionary];
    WKWebViewConfiguration *catalog = [[WKWebViewConfiguration alloc] init];
    self.catalog = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:catalog];
    self.catalog.navigationDelegate = self;
    [self.view addSubview:self.catalog];

    WKWebViewConfiguration *card = [[WKWebViewConfiguration alloc] init];
    card.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    [card.userContentController addScriptMessageHandler:self name:@"hxToneCard"];
    [card.userContentController addUserScript:[[WKUserScript alloc] initWithSource:CardBridge
        injectionTime:WKUserScriptInjectionTimeAtDocumentStart forMainFrameOnly:YES]];
    self.card = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:card];
    self.card.navigationDelegate = self;
    self.card.UIDelegate = self;          // (the library page's Import: its file input's panel, below)
    [self.view addSubview:self.card];
    return YES;
}

// The library page's Import (slice 6-4's Floor check): an <input type=file> opens nothing in a WKWebView unless its UI
// delegate runs a panel. NSOpenPanel, as a sheet on HX Edit's window; files or a folder as the input asks.
- (void)webView:(WKWebView *)webView runOpenPanelWithParameters:(WKOpenPanelParameters *)parameters
    initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSArray<NSURL *> *))completionHandler {
    if (webView != self.card) { completionHandler(nil); return; }
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseFiles = !parameters.allowsDirectories;
    panel.canChooseDirectories = parameters.allowsDirectories;
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection;
    void (^done)(NSModalResponse) = ^(NSModalResponse result) {
        if (result == NSModalResponseOK) completionHandler(panel.URLs);
        else completionHandler(nil);
    };
    NSWindow *window = self.view.window;
    if (window) [panel beginSheetModalForWindow:window completionHandler:done];
    else done([panel runModal]);
}

- (void)stop {
    [self.card.configuration.userContentController removeScriptMessageHandlerForName:@"hxToneCard"];
    [self.catalog stopLoading];
    [self.card stopLoading];
}

- (void)arrange:(NSSize)size {
    // (the NAM library page covers the TONE3000 catalog while it is open: tone_browser.cs DetailHeight)
    CGFloat cardHeight = self.library ? size.height
        : MIN(size.height, self.hasTone ? MIN(150, MAX(130, size.height - 100)) : 48);
    self.card.frame = NSMakeRect(0, 0, size.width, cardHeight);
    self.catalog.frame = NSMakeRect(0, cardHeight, size.width, size.height - cardHeight);
}

- (void)updateCard {
    self.status[@"viewing_source"] = @(self.catalogPage != nil);
    self.status[@"can_retry"] = @(self.retry);
    NSString *json = JSONText(self.status);
    if (json) [self.card evaluateJavaScript:[NSString stringWithFormat:@"window.hxToneStatus?.(%@)", json] completionHandler:nil];
}

- (void)receive:(NSDictionary *)command {
    NSString *type = command[@"type"];
    if ([type isEqual:@"navigate"]) {
        NSURL *url = [NSURL URLWithString:command[@"url"]];
        if (!IsToneURL(url)) return;
        self.retry = NO;
        self.catalogPage = nil;
        self.callback = [NSURL URLWithString:command[@"callback"]];
        [self.catalog loadRequest:[NSURLRequest requestWithURL:url]];
        [self updateCard];
    } else if ([type isEqual:@"card"]) {
        self.hasTone = [command[@"has_tone"] boolValue];
        self.library = [command[@"library"] boolValue];
        [self layout];
        [self.card loadHTMLString:command[@"html"] baseURL:nil];
    } else if ([type isEqual:@"source"]) {
        NSURL *url = [NSURL URLWithString:command[@"url"]];
        if (self.catalogPage || !IsToneURL(url) || !IsToneURL(self.catalog.URL)) return;
        self.catalogPage = self.catalog.URL;
        [self.catalog loadRequest:[NSURLRequest requestWithURL:url]];
        [self updateCard];
    } else if ([type isEqual:@"status"]) {
        self.status = command.mutableCopy;
        [self updateCard];
    } else if ([type isEqual:@"browseError"]) {
        self.status[@"text"] = command[@"text"];
        self.retry = YES;
        [self updateCard];
    }
}

- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)event {
    if (event.webView != self.card || !event.frameInfo.mainFrame ||
        ![event.body isKindOfClass:NSString.class]) return;
    NSString *action = event.body;
    // The pane's own signals on Windows (tone_browser.cs HandleCardAction): a dialog open in the card, a capture
    // dragged onto the chain. Neither is the session's; the Mac pane has no drag onto the chain yet.
    if ([action hasPrefix:@"dialog:"] || [action hasPrefix:@"dragStart:"]) return;
    if ([action isEqual:@"back"] && self.catalogPage) {
        NSURL *page = self.catalogPage;
        self.catalogPage = nil;
        [self.catalog loadRequest:[NSURLRequest requestWithURL:page]];
        [self updateCard];
    } else if (![action isEqual:@"back"]) {
        [self emit:@"action" value:action];
    }
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action
    decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL *url = action.request.URL;
    if (webView == self.card) {
        decide([url.absoluteString isEqual:@"about:blank"] ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
        return;
    }
    BOOL callback = !self.catalogPage && [url.scheme isEqual:@"http"] && !url.user && !url.password &&
        [url.host isEqual:@"127.0.0.1"] && [url.port isEqual:self.callback.port] &&
        [url.path isEqual:self.callback.path];
    if (!IsToneURL(url) && !callback) {
        decide(WKNavigationActionPolicyCancel);
    } else if (!action.targetFrame) {
        decide(WKNavigationActionPolicyCancel);
        [webView loadRequest:action.request];
    } else {
        decide(WKNavigationActionPolicyAllow);
    }
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    if (webView == self.card) [self updateCard];
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView {
    [self emit:@"error" value:@"WebKit closed the TONE3000 panel. Reopen it to try again."];
}

@end

// ---------------------------------------------------------------------------------------------------------------
// A local page. "open" gives {page: "hxpane://<host>/<file>", hosts: {<host>: <folder>}}: each host name serves one
// folder (WebView2's virtual hosts on Windows), nothing outside it. The page talks to the hooks through
// window.chrome.webview as on Windows (postMessage, addEventListener('message')), so one page serves both.

static NSString *const PaneScheme = @"hxpane";
static const NSUInteger PageMessageLimit = 4096, PageWaitingLimit = 64;

static NSString *const PageBridge =
    @"(() => {\n"
     "  const handler = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.hxPane;\n"
     "  if (!handler) return;\n"
     "  const listeners = [];\n"
     "  window.chrome = window.chrome || {};\n"
     "  window.chrome.webview = {\n"
     "    postMessage: message => handler.postMessage(typeof message === 'string' ? message : JSON.stringify(message)),\n"
     "    addEventListener: (type, listener) => { if (type === 'message' && typeof listener === 'function') listeners.push(listener); },\n"
     "    removeEventListener: (type, listener) => { const at = listeners.indexOf(listener); if (at >= 0) listeners.splice(at, 1); },\n"
     "  };\n"
     "  Object.defineProperty(window, '__hxPaneDeliver', {value: data => {\n"
     "    for (const listener of listeners.slice()) { try { listener({data}); } catch (error) { console.error(error); } }\n"
     "  }});\n"
     "})();\n";

static NSString *ContentType(NSString *extension) {
    NSDictionary *types = @{@"html": @"text/html", @"htm": @"text/html", @"js": @"text/javascript",
        @"css": @"text/css", @"json": @"application/json", @"svg": @"image/svg+xml", @"png": @"image/png",
        @"jpg": @"image/jpeg", @"jpeg": @"image/jpeg", @"gif": @"image/gif", @"webp": @"image/webp",
        @"ico": @"image/x-icon", @"woff": @"font/woff", @"woff2": @"font/woff2", @"ttf": @"font/ttf",
        @"otf": @"font/otf", @"wav": @"audio/wav", @"mp3": @"audio/mpeg"};
    return types[extension.lowercaseString] ?: @"application/octet-stream";
}

@interface HXPagePane : HXPane <WKNavigationDelegate, WKScriptMessageHandler, WKURLSchemeHandler>
@property WKWebView *web;
@property NSURL *page;
@property NSDictionary<NSString *, NSString *> *folders;
@property NSMutableArray<NSString *> *waiting;
@property BOOL loaded;
@property BOOL layoutPane;       // (the Workbench, Focus Mode: told when shown, as focus_view.cs)
@property BOOL shown;
@property BOOL toldShown;
@end

@implementation HXPagePane

- (BOOL)build:(NSDictionary *)command {
    NSURL *page = [NSURL URLWithString:command[@"page"]];
    NSDictionary *hosts = command[@"hosts"];
    if (![page.scheme isEqual:PaneScheme] || ![hosts isKindOfClass:NSDictionary.class]) return NO;
    NSMutableDictionary *folders = [NSMutableDictionary dictionary];
    for (NSString *name in hosts) {
        NSString *folder = hosts[name];
        BOOL directory = NO;
        if (![name isKindOfClass:NSString.class] || ![folder isKindOfClass:NSString.class] ||
            ![NSFileManager.defaultManager fileExistsAtPath:folder isDirectory:&directory] || !directory) return NO;
        folders[name.lowercaseString] = folder.stringByResolvingSymlinksInPath.stringByStandardizingPath;
    }
    if (!folders[page.host.lowercaseString]) return NO;
    self.page = page;
    self.folders = folders;
    self.waiting = [NSMutableArray array];

    WKWebViewConfiguration *configuration = [[WKWebViewConfiguration alloc] init];
    [configuration setURLSchemeHandler:self forURLScheme:PaneScheme];
    WKUserScript *bridge = [[WKUserScript alloc] initWithSource:PageBridge
        injectionTime:WKUserScriptInjectionTimeAtDocumentStart forMainFrameOnly:YES];
    [configuration.userContentController addUserScript:bridge];
    [configuration.userContentController addScriptMessageHandler:self name:@"hxPane"];
    self.view.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    self.web = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:configuration];
    self.web.navigationDelegate = self;
    self.web.allowsMagnification = NO;
    self.layoutPane = [self.kind isEqual:@"workbench"] || [self.kind isEqual:@"focus"];
    if (self.layoutPane) {
        // (focus_view.cs: a black pane and page background, so nothing of HX Edit shows while the page draws)
        self.view.wantsLayer = YES;
        self.view.layer.backgroundColor = NSColor.blackColor.CGColor;
        [self.web setValue:@NO forKey:@"drawsBackground"];
    }
    [self.view addSubview:self.web];
    [self.web loadRequest:[NSURLRequest requestWithURL:page]];
    return YES;
}

- (void)stop {
    [self.web.configuration.userContentController removeScriptMessageHandlerForName:@"hxPane"];
    [self.web stopLoading];
}

- (void)arrange:(NSSize)size {
    self.web.frame = NSMakeRect(0, 0, size.width, size.height);
}

// A layout pane as focus_view.cs Arrange: each change of shown is posted to the page ({"type":"shown","shown":…}), the
// first showing is told to the hooks ({"type":"shown"}), and a pane that hides gives the keyboard back to HX Edit.
- (void)layout {
    [super layout];
    if (!self.layoutPane) return;
    BOOL shown = !self.view.hidden;
    if (shown == self.shown) return;
    self.shown = shown;
    // (slice 3-6: a layout pane that shows comes to the top of the panes at its level, as the Workbench raises itself
    // on Windows, set_raise(True): a TONE3000 pane docked over HX Edit's own panel goes under it)
    if (shown) [self.host addSubview:self.view positioned:NSWindowAbove relativeTo:nil];
    if (!shown) {
        NSWindow *window = self.view.window;
        NSResponder *responder = window.firstResponder;
        if ([responder isKindOfClass:NSView.class] && [(NSView *)responder isDescendantOf:self.view])
            [window makeFirstResponder:self.host];
    }
    [self receive:@{@"type": @"post", @"message": @{@"type": @"shown", @"shown": @(shown)}}];
    if (shown && !self.toldShown) {
        self.toldShown = YES;
        [self emitEvent:@{@"type": @"shown"}];
    }
}

- (void)deliver:(NSString *)json {
    [self.web evaluateJavaScript:[NSString stringWithFormat:@"window.__hxPaneDeliver?.(%@)", json] completionHandler:nil];
}

- (void)receive:(NSDictionary *)command {
    if (![command[@"type"] isEqual:@"post"]) return;
    NSString *json = JSONText(command[@"message"]);
    if (!json) return;
    if (!self.loaded) { if (self.waiting.count < PageWaitingLimit) [self.waiting addObject:json]; return; }
    [self deliver:json];
}

- (BOOL)isPage:(NSURL *)url {
    return [url.scheme isEqual:PaneScheme] && [url.host.lowercaseString isEqual:self.page.host.lowercaseString] &&
        [url.path isEqual:self.page.path] && !url.user && !url.password && !url.port;
}

// Only the page itself is ever a document here (its fragment may change); never a new window or a download.
- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action
    decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    BOOL page = action.targetFrame.isMainFrame && [self isPage:action.request.URL];
    decide(page ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationResponse:(WKNavigationResponse *)response
    decisionHandler:(void (^)(WKNavigationResponsePolicy))decide {
    decide(response.canShowMIMEType ? WKNavigationResponsePolicyAllow : WKNavigationResponsePolicyCancel);
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    self.loaded = YES;
    for (NSString *json in self.waiting) [self deliver:json];
    [self.waiting removeAllObjects];
    [self emitEvent:@{@"type": @"ready"}];
}

- (void)webView:(WKWebView *)webView didStartProvisionalNavigation:(WKNavigation *)navigation {
    self.loaded = NO;            // (a reload: messages wait for the page again)
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView {
    self.loaded = NO;
    [self emit:@"error" value:@"WebKit closed the page. Reopen it to try again."];
}

- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)event {
    WKSecurityOrigin *origin = event.frameInfo.securityOrigin;
    if (event.webView != self.web || !event.frameInfo.mainFrame || ![origin.protocol isEqual:PaneScheme] ||
        ![origin.host.lowercaseString isEqual:self.page.host.lowercaseString] ||
        ![event.body isKindOfClass:NSString.class]) return;
    NSString *text = event.body;
    NSData *data = [text dataUsingEncoding:NSUTF8StringEncoding];
    if (!data.length || data.length > PageMessageLimit) return;
    NSDictionary *message = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    if (![message isKindOfClass:NSDictionary.class] || ![message[@"name"] isKindOfClass:NSString.class]) return;
    // (scale: the window's backing scale, so the launcher can turn the page's device pixels into HX Edit's points:
    // workbench.html measures a tool's frame with devicePixelRatio. Slice 3-6)
    [self emitEvent:@{@"type": @"action", @"name": message[@"name"], @"value": message[@"value"] ?: NSNull.null,
                      @"scale": @(self.view.window.backingScaleFactor ?: 1)}];
}

// The page's files: hxpane://<host>/<path> -> <folder>/<path>, never outside the folder.
- (NSString *)fileFor:(NSURL *)url {
    NSString *folder = self.folders[url.host.lowercaseString];
    NSString *path = url.path.stringByRemovingPercentEncoding;
    if (!folder || !path.length || url.user || url.password || url.port) return nil;
    NSString *file = [folder stringByAppendingPathComponent:path].stringByResolvingSymlinksInPath.stringByStandardizingPath;
    return [file hasPrefix:[folder stringByAppendingString:@"/"]] ? file : nil;
}

- (void)webView:(WKWebView *)webView startURLSchemeTask:(id<WKURLSchemeTask>)task {
    NSURL *url = task.request.URL;
    NSString *file = [self fileFor:url];
    NSData *data = file ? [NSData dataWithContentsOfFile:file options:NSDataReadingMappedIfSafe error:nil] : nil;
    if (!data) {
        [task didFailWithError:[NSError errorWithDomain:NSURLErrorDomain code:NSURLErrorFileDoesNotExist userInfo:nil]];
        return;
    }
    NSHTTPURLResponse *response = [[NSHTTPURLResponse alloc] initWithURL:url statusCode:200 HTTPVersion:@"HTTP/1.1"
        headerFields:@{@"Content-Type": ContentType(file.pathExtension), @"Content-Length": @(data.length).stringValue,
                       @"Cache-Control": @"no-store"}];
    [task didReceiveResponse:response];
    [task didReceiveData:data];
    [task didFinish];
}

- (void)webView:(WKWebView *)webView stopURLSchemeTask:(id<WKURLSchemeTask>)task {}

@end

// ---------------------------------------------------------------------------------------------------------------

// ---------------------------------------------------------------------------------------------------------------
// The DSP meter (slice 4-17): NamLibrary.cs DspMeter's drawing. Two labelled bars, "DSP 1  27/75" (used of the 75 a
// DSP's blocks may use, as the Floor reports it), coloured by level; the compact form "DSP1 36%" in narrower rows
// ("compact" in its bounds); a notice in its place for 6 s. Commands: open {bounds, dsp}, bounds, dsp {dsp}, notice
// {text}, close. A view (dsp_meter.js dspMeterView) is {used, budget, level}; null: not reported.

static NSColor *MeterRGB(int r, int g, int b) { return [NSColor colorWithSRGBRed:r / 255.0 green:g / 255.0 blue:b / 255.0 alpha:1]; }

static NSString *MeterNumber(double value) {
    return fabs(value - round(value)) < 0.05 ? [NSString stringWithFormat:@"%.0f", round(value)]
                                             : [NSString stringWithFormat:@"%.1f", value];
}

static NSDictionary *MeterView(id item) {
    if (![item isKindOfClass:NSDictionary.class]) return nil;
    id used = item[@"used"], budget = item[@"budget"];
    if (![used isKindOfClass:NSNumber.class] || ![budget isKindOfClass:NSNumber.class] || [budget doubleValue] <= 0) return nil;
    return item;
}

NSString *hx_meter_label(id item, int index) {
    NSDictionary *view = MeterView(item);
    if (!view) return [NSString stringWithFormat:@"DSP %d  —", index + 1];
    return [NSString stringWithFormat:@"DSP %d  %@/%@", index + 1, MeterNumber([view[@"used"] doubleValue]),
            MeterNumber([view[@"budget"] doubleValue])];
}

NSString *hx_meter_compact_label(id item, int index) {
    NSDictionary *view = MeterView(item);
    if (!view) return [NSString stringWithFormat:@"DSP%d —", index + 1];
    return [NSString stringWithFormat:@"DSP%d %.0f%%", index + 1, round(100 * [view[@"used"] doubleValue] / [view[@"budget"] doubleValue])];
}

static NSColor *MeterLevel(id item) {
    NSDictionary *view = MeterView(item);
    NSString *level = view[@"level"];
    if (![level isKindOfClass:NSString.class]) return MeterRGB(130, 130, 130);
    return [level isEqual:@"red"] ? MeterRGB(214, 72, 72) : [level isEqual:@"yellow"] ? MeterRGB(222, 182, 64) : MeterRGB(92, 184, 92);
}

@interface HXMeterView : NSView
@property NSArray *dsp;
@property BOOL compact;
@property NSString *notice;
@property NSDate *noticeUntil;
@end

@implementation HXMeterView
- (BOOL)isFlipped { return YES; }
- (NSView *)hitTest:(NSPoint)point { return nil; }

- (void)text:(NSString *)text in:(NSRect)box colour:(NSColor *)colour right:(BOOL)right {
    NSMutableParagraphStyle *style = [[NSMutableParagraphStyle alloc] init];
    style.alignment = right ? NSTextAlignmentRight : NSTextAlignmentLeft;
    style.lineBreakMode = NSLineBreakByTruncatingTail;
    NSFont *font = [NSFont systemFontOfSize:11];
    NSDictionary *look = @{NSFontAttributeName: font, NSForegroundColorAttributeName: colour, NSParagraphStyleAttributeName: style};
    CGFloat height = ceil(font.ascender - font.descender);
    [text drawInRect:NSMakeRect(box.origin.x, box.origin.y + (box.size.height - height) / 2, box.size.width, height)
      withAttributes:look];
}

- (void)drawRect:(NSRect)dirty {
    NSRect all = self.bounds;
    [MeterRGB(29, 29, 29) setFill];
    NSRectFill(all);
    if (self.notice && self.noticeUntil.timeIntervalSinceNow > 0) {
        [MeterRGB(120, 52, 30) setFill];
        NSRectFill(all);
        [self text:self.notice in:NSInsetRect(all, 6, 0) colour:NSColor.whiteColor right:NO];
        return;
    }
    self.notice = nil;
    CGFloat half = floor(NSWidth(all) / 2), bar = MAX(40, half - 96), barHeight = 6;
    for (int index = 0; index < 2; index++) {
        id item = index < (int)self.dsp.count ? self.dsp[index] : nil;
        if (self.compact) {
            [self text:hx_meter_compact_label(item, index) in:NSMakeRect(index * half, 0, half, NSHeight(all))
                colour:MeterLevel(item) right:YES];
            continue;
        }
        CGFloat x = index * half + 2, middle = floor(NSHeight(all) / 2);
        NSDictionary *view = MeterView(item);
        [self text:hx_meter_label(item, index) in:NSMakeRect(x, 0, 90, NSHeight(all))
            colour:view ? MeterRGB(200, 200, 200) : MeterRGB(130, 130, 130) right:NO];
        NSRect track = NSMakeRect(x + 90, middle - barHeight / 2, bar, barHeight);
        [MeterRGB(58, 58, 58) setFill];
        NSRectFill(track);
        if (view) {
            double share = MAX(0, MIN(1, [view[@"used"] doubleValue] / [view[@"budget"] doubleValue]));
            [MeterLevel(view) setFill];
            NSRectFill(NSMakeRect(track.origin.x, track.origin.y, round(track.size.width * share), track.size.height));
        }
    }
}
@end

@interface HXMeterPane : HXPane
@property HXMeterView *meter;
@end

@implementation HXMeterPane
- (CGFloat)smallest { return 1; }

- (BOOL)build:(NSDictionary *)command {
    ((HXPaneView *)self.view).passThrough = YES;
    self.meter = [[HXMeterView alloc] initWithFrame:NSZeroRect];
    self.meter.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    self.meter.dsp = [command[@"dsp"] isKindOfClass:NSArray.class] ? command[@"dsp"] : @[];
    [self.view addSubview:self.meter];
    return YES;
}

- (void)arrange:(NSSize)size {
    self.meter.frame = NSMakeRect(0, 0, size.width, size.height);
    self.meter.compact = [self.bounds[@"compact"] boolValue];
    self.meter.needsDisplay = YES;
}

- (void)receive:(NSDictionary *)command {
    NSString *type = command[@"type"];
    if ([type isEqual:@"dsp"] && [command[@"dsp"] isKindOfClass:NSArray.class]) {
        self.meter.dsp = command[@"dsp"];
    } else if ([type isEqual:@"notice"] && [command[@"text"] isKindOfClass:NSString.class] && [command[@"text"] length]) {
        NSString *text = command[@"text"];
        self.meter.notice = text.length > 120 ? [text substringToIndex:120] : text;
        self.meter.noticeUntil = [NSDate dateWithTimeIntervalSinceNow:6];
        __weak HXMeterView *meter = self.meter;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(6.05 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            meter.needsDisplay = YES;
        });
    } else {
        return;
    }
    self.meter.needsDisplay = YES;
}
@end

static NSMutableDictionary<NSString *, HXPane *> *panes;

static HXPane *NewPane(NSString *kind) {
    if ([kind isEqual:@"tone"]) return [[HXTonePane alloc] init];
    if ([kind isEqual:@"page"] || [kind isEqual:@"workbench"] || [kind isEqual:@"focus"]) return [[HXPagePane alloc] init];
    if ([kind isEqual:@"meter"]) return [[HXMeterPane alloc] init];
    return nil;
}

static void PaneCommand(const char *json, PaneMessage message, NSString *defaultKind) {
    @autoreleasepool {
        if (!json) return;
        if (!panes) panes = [NSMutableDictionary dictionary];
        NSData *data = [NSData dataWithBytes:json length:strlen(json)];
        NSDictionary *command = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![command isKindOfClass:NSDictionary.class]) return;
        NSString *type = command[@"type"];
        NSNumber *session = command[@"session"];
        NSString *kind = [command[@"pane"] isKindOfClass:NSString.class] ? command[@"pane"] : defaultKind;
        if (!kind) return;
        HXPane *current = panes[kind];
        if ([type isEqual:@"open"]) {
            [current close];
            [panes removeObjectForKey:kind];
            HXPane *pane = NewPane(kind);
            if (!pane) return;
            pane.session = session;
            pane.kind = kind;
            pane.message = message;
            NSWindow *window = [NSApp windowWithWindowNumber:[command[@"window"] integerValue]];
            if ([pane open:window command:command]) {
                panes[kind] = pane;
                if ([kind isEqual:@"tone"]) [pane emit:@"ready" value:nil];   // (a page says so once it has loaded)
            } else {
                [pane emit:@"error" value:window ? @"The pane could not be set up." : @"The HX Edit window is unavailable."];
            }
        } else if ([current.session isEqual:session]) {
            if ([type isEqual:@"close"]) {
                [current close];
                [panes removeObjectForKey:kind];
            } else {
                [current command:command];
            }
        }
    }
}

// {"pane": "tone" | "page", "type": ..., "session": ...}
void hx_pane(const char *json, PaneMessage message) { PaneCommand(json, message, nil); }

// TONE3000's commands as tone_macos.js sends them (no "pane": a tone pane).
void hx_tone_browser(const char *json, PaneMessage message) { PaneCommand(json, message, @"tone"); }

// ---------------------------------------------------------------------------------------------------------------
// The start-up cover (slice 3-7c; Windows: window_keep.js's startCover, J4). When the Workbench is the layout kept for
// the launch, HX Edit's own screen is never seen: {"on": true} (the launcher, once the hooks are in) waits for HX
// Edit's main window, covers its content view with the panes' gray (#14161B, menu_dark's bar) as soon as the window is
// made, says "on", then "shown" {window} once it is visible (the launcher opens the Workbench then: a pane needs a
// visible window). The cover sits above HX Edit's own layers (zPosition 0, added to its content view's layer) and
// under every pane (1000, 1001), so the Workbench's page loads over it (Windows: the cover over WebView2 stopped its
// page loading, 2026-11-25). It follows a replaced content view and the window's size. {"on": false, "why"} takes it
// off (the page's ready), as does its own limit ("ms", 10 s, counted from when it covers) or, when no window comes,
// 30 s armed; "off" {why} says so. Clicks the window host sends through the panes pass it too. While shown and
// covered it wakes the hooks on HX Edit's window (hx_ui_wake) every 200 ms: the script learns the window from a UI
// event, which HX Edit gets none of while it is not the active app (Floor run s37c-4).

@interface HXStartCover : NSView
@end
@implementation HXStartCover
- (NSView *)hitTest:(NSPoint)point { return hx_ui_through_panes() ? nil : [super hitTest:point]; }
- (BOOL)acceptsFirstMouse:(NSEvent *)event { return YES; }
- (void)mouseDown:(NSEvent *)event {}                       // (HX Edit's screen under it is not there to click)
- (void)rightMouseDown:(NSEvent *)event {}
@end

static HXStartCover *startCover;
static NSTimer *coverTimer;
static __weak NSWindow *coverWindow;
static BOOL coverShown;
static PaneMessage coverMessage;
static NSTimeInterval coverLimit;                            // (seconds, once it covers)
static NSDate *coverDeadline;
static NSUInteger coverTicks;
int hx_ui_wake(void *pointer);                               // (window_host_macos.m)

static void CoverSay(NSDictionary *event) {
    NSString *json = JSONText(event);
    if (json && coverMessage) coverMessage(json.UTF8String);
}

// HX Edit's main window, made or shown: a titled window that is not a panel (canBecomeMainWindow needs it visible).
static NSWindow *CoverTarget(void) {
    NSInteger shown = hx_pane_window();
    if (shown) return [NSApp windowWithWindowNumber:shown];
    for (NSWindow *window in NSApp.windows) {
        if ([window isKindOfClass:NSPanel.class] || !(window.styleMask & NSWindowStyleMaskTitled)) continue;
        if (window.contentView) return window;
    }
    return nil;
}

static void CoverOff(NSString *why) {
    if (!coverTimer && !startCover) return;
    [coverTimer invalidate];
    coverTimer = nil;
    [startCover removeFromSuperview];
    startCover = nil;
    coverWindow = nil;
    CoverSay(@{@"event": @"off", @"why": why});
}

static void CoverTick(void) {
    if (coverDeadline.timeIntervalSinceNow <= 0) {
        CoverOff(startCover ? @"timeout" : @"no-window");
        return;
    }
    NSWindow *window = coverWindow ?: CoverTarget();
    NSView *content = window.contentView;
    if (!content) return;
    if (!startCover) {
        startCover = [[HXStartCover alloc] initWithFrame:content.bounds];
        startCover.wantsLayer = YES;
        startCover.layer.backgroundColor = [NSColor colorWithSRGBRed:0x14 / 255.0 green:0x16 / 255.0 blue:0x1b / 255.0
                                                               alpha:1].CGColor;
        startCover.layer.zPosition = 999;
        startCover.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    }
    if (startCover.superview != content) {
        [startCover removeFromSuperview];
        startCover.frame = content.bounds;
        content.wantsLayer = YES;
        [content addSubview:startCover positioned:NSWindowAbove relativeTo:nil];
        startCover.layer.zPosition = 999;
    }
    if (!coverWindow) {
        coverWindow = window;
        coverDeadline = [NSDate dateWithTimeIntervalSinceNow:coverLimit];
        CoverSay(@{@"event": @"on"});
    }
    if (!coverShown && window.isVisible) {
        coverShown = YES;
        CoverSay(@{@"event": @"shown", @"window": @(window.windowNumber)});
    }
    // (the hooks learn HX Edit's window from its UI events, and HX Edit not the active app may get none: the window
    // host's own wake, which HX Edit never sees, every 200 ms while shown and covered; Floor run s37c-4)
    if (coverShown && coverTicks++ % 10 == 0) hx_ui_wake((__bridge void *)window);
}

// {"on": true, "ms": 10000} | {"on": false, "why": "page-ready"}; on HX Edit's main thread.
void hx_start_cover(const char *json, PaneMessage message) {
    @autoreleasepool {
        if (!json) return;
        NSData *data = [NSData dataWithBytes:json length:strlen(json)];
        NSDictionary *command = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![command isKindOfClass:NSDictionary.class]) return;
        coverMessage = message;
        if (![command[@"on"] isEqual:@YES]) {
            CoverOff([command[@"why"] isKindOfClass:NSString.class] ? command[@"why"] : @"launcher");
            return;
        }
        if (coverTimer || startCover) return;                // (already on)
        double ms = [command[@"ms"] isKindOfClass:NSNumber.class] ? [command[@"ms"] doubleValue] : 10000;
        coverLimit = MIN(MAX(ms, 100), 30000) / 1000.0;
        coverDeadline = [NSDate dateWithTimeIntervalSinceNow:30];
        coverShown = NO;
        coverWindow = nil;
        coverTicks = 0;
        coverTimer = [NSTimer timerWithTimeInterval:0.02 repeats:YES block:^(NSTimer *timer) { CoverTick(); }];
        [NSRunLoop.mainRunLoop addTimer:coverTimer forMode:NSRunLoopCommonModes];
        CoverTick();
    }
}

// ---------------------------------------------------------------------------------------------------------------
// The Unbound menu (slice 3-5): the way to the layouts on the Mac, where Windows has its menu row and banner. A menu of
// its own in HX Edit's menu bar, before Help: {"items": [[name, title], ...]} makes it (once; again if HX Edit has
// rebuilt its menu bar), {"checked": name} puts the check on that one, {"hidden": [name, ...]} hides those and shows
// the rest (Level presets… while Level is off; without "hidden" they stay as they are). A choice is {"type": "menu",
// "name": name} to the hooks. HX Edit's own menus are never touched. Slice 4-13: ["-", ""] is a separator, and
// [name, title, "tick"] an item ticked on its own ({"ticked": {name: true | false}}), which "checked" leaves alone.
// The ticks are known by name, never by the item's tag: HX Edit 3.82 Mac answers a menu item by its tag (Floor run s75:
// an item tagged 1 opened HX Edit's About window and its own action never ran), so every item keeps tag 0.

@interface HXUnboundMenu : NSObject
@property (assign) PaneMessage message;
@property NSMenu *menu;
@property NSMenuItem *top;
@property NSTimer *keeper;
@property NSMutableSet *ticks;
@end

@implementation HXUnboundMenu

- (void)choose:(NSMenuItem *)item {
    NSString *json = JSONText(@{@"type": @"menu", @"name": item.representedObject ?: @""});
    if (json && self.message) self.message(json.UTF8String);
}

- (void)place {
    NSMenu *bar = NSApp.mainMenu;
    if (!bar || !self.top || [bar indexOfItem:self.top] >= 0) return;
    [self.top.menu removeItem:self.top];       // (still in a bar HX Edit has replaced: an item has one menu)
    NSInteger at = bar.numberOfItems;
    for (NSInteger index = 0; index < bar.numberOfItems; index++) {
        NSMenuItem *item = [bar itemAtIndex:index];
        if ((NSApp.helpMenu && item.submenu == NSApp.helpMenu) || [item.title isEqual:@"Help"]) { at = index; break; }
    }
    [bar insertItem:self.top atIndex:at];
}

- (void)make:(NSArray *)items {
    if (self.menu) return;
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@"Unbound"];
    self.ticks = [NSMutableSet set];
    for (NSArray *pair in items) {
        if (![pair isKindOfClass:NSArray.class] || pair.count < 2 || pair.count > 3 || ![pair[0] isKindOfClass:NSString.class] ||
            ![pair[1] isKindOfClass:NSString.class]) continue;
        if ([pair[0] isEqual:@"-"]) {
            [menu addItem:[NSMenuItem separatorItem]];
            continue;
        }
        NSMenuItem *item = [[NSMenuItem alloc] initWithTitle:pair[1] action:@selector(choose:) keyEquivalent:@""];
        item.target = self;
        item.representedObject = pair[0];
        if (pair.count == 3 && [pair[2] isEqual:@"tick"]) [self.ticks addObject:pair[0]];   // (a tick of its own)
        [menu addItem:item];
    }
    self.menu = menu;
    self.top = [[NSMenuItem alloc] initWithTitle:@"Unbound" action:nil keyEquivalent:@""];
    self.top.submenu = menu;
    // The hooks make it during the start-up hold, before HX Edit has a menu bar (Floor run 3-5, s35-1: no menu), and
    // HX Edit may build its bar again: looked at every second, and put back where it is missing.
    __weak HXUnboundMenu *weakSelf = self;
    self.keeper = [NSTimer scheduledTimerWithTimeInterval:1.0 repeats:YES block:^(NSTimer *timer) { [weakSelf place]; }];
}

@end

static HXUnboundMenu *unboundMenu;

void hx_unbound_menu(const char *json, PaneMessage message) {
    @autoreleasepool {
        if (!json) return;
        NSData *data = [NSData dataWithBytes:json length:strlen(json)];
        NSDictionary *command = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![command isKindOfClass:NSDictionary.class]) return;
        if (!unboundMenu) unboundMenu = [[HXUnboundMenu alloc] init];
        if (message) unboundMenu.message = message;
        if ([command[@"items"] isKindOfClass:NSArray.class]) [unboundMenu make:command[@"items"]];
        [unboundMenu place];
        NSArray *hidden = command[@"hidden"];
        if ([hidden isKindOfClass:NSArray.class])
            for (NSMenuItem *item in unboundMenu.menu.itemArray) item.hidden = [hidden containsObject:item.representedObject];
        NSDictionary *ticked = command[@"ticked"];
        if ([ticked isKindOfClass:NSDictionary.class])
            for (NSMenuItem *item in unboundMenu.menu.itemArray) {
                NSNumber *on = [unboundMenu.ticks containsObject:item.representedObject] ? ticked[item.representedObject] : nil;
                if ([on isKindOfClass:NSNumber.class]) item.state = on.boolValue ? NSControlStateValueOn : NSControlStateValueOff;
            }
        NSString *checked = command[@"checked"];
        if (![checked isKindOfClass:NSString.class]) return;
        for (NSMenuItem *item in unboundMenu.menu.itemArray)
            if (!item.isSeparatorItem && ![unboundMenu.ticks containsObject:item.representedObject])
                item.state = [item.representedObject isEqual:checked] ? NSControlStateValueOn : NSControlStateValueOff;
    }
}
