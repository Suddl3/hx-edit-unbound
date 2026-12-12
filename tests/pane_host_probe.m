// Drives pane_host_macos.m as the hooks do, in a throwaway app with an offscreen window (never shown): a TONE3000 pane
// and a page pane open together, the page is served from a folder and talks through window.chrome.webview.
// Usage: pane_host_probe <pane-host-macos.dylib> <page folder>. Prints one JSON line; exits 2 on a timeout.
#import <Cocoa/Cocoa.h>
#include <dlfcn.h>

typedef void (*PaneMessage)(const char *);
typedef void (*PaneCall)(const char *, PaneMessage);
static NSMutableArray *events;

static void Received(const char *json) {
    NSData *data = [NSData dataWithBytes:json length:strlen(json)];
    id event = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    [events addObject:event ?: @{@"unreadable": @(json)}];
}

static void Send(PaneCall call, NSDictionary *command) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:command options:0 error:nil];
    NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    call(text.UTF8String, Received);
}

static NSArray *Actions(NSString *name) {
    return [events filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"type == 'action' AND name == %@", name]];
}

static BOOL Wait(BOOL (^done)(void), double seconds) {
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:seconds];
    while (!done() && deadline.timeIntervalSinceNow > 0)
        [NSRunLoop.mainRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    return done();
}

static NSArray *Layers(NSView *content) {
    NSMutableArray *z = [NSMutableArray array];
    for (NSView *view in content.subviews) [z addObject:@(view.layer.zPosition)];
    return z;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 3) return 64;
        events = [NSMutableArray array];
        void *library = dlopen(argv[1], RTLD_NOW);
        PaneCall pane = library ? (PaneCall)dlsym(library, "hx_pane") : NULL;
        PaneCall tone = library ? (PaneCall)dlsym(library, "hx_tone_browser") : NULL;
        if (!pane || !tone) { printf("{\"error\": \"dlopen\"}\n"); return 1; }
        [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-20000, -20000, 900, 700)
            styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        NSDictionary *bounds = @{@"visible": @YES, @"x": @10, @"y": @20, @"w": @400, @"h": @300};
        NSString *folder = @(argv[2]);

        Send(tone, @{@"type": @"open", @"session": @1, @"window": @(window.windowNumber), @"bounds": bounds});
        // The library page in the TONE3000 pane's card (slice 6-2): window.chrome.webview, as on Windows; the whole pane.
        Send(tone, @{@"type": @"card", @"session": @1, @"has_tone": @NO, @"library": @YES,
                     @"html": @"<!doctype html><script>window.chrome.webview.postMessage('dialog:open');"
                               "window.chrome.webview.postMessage('dragStart:{}');"
                               "window.chrome.webview.postMessage('libraryView:{}');</script>"});
        BOOL card = Wait(^{ return (BOOL)([events filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:
            @"session == 1 AND type == 'action'"]].count > 0); }, 20);
        NSView *toneView = window.contentView.subviews.firstObject;
        NSView *cardView = toneView.subviews.lastObject;
        CGFloat libraryHeight = cardView.frame.size.height, paneHeight = toneView.frame.size.height;
        Send(tone, @{@"type": @"card", @"session": @1, @"has_tone": @NO, @"html": @"<!doctype html>"});
        CGFloat plainHeight = cardView.frame.size.height;
        Send(pane, @{@"pane": @"page", @"type": @"open", @"session": @7, @"window": @(window.windowNumber),
                     @"bounds": bounds, @"page": @"hxpane://app.test/page.html", @"hosts": @{@"app.test": folder}});
        Send(pane, @{@"pane": @"page", @"type": @"post", @"session": @7, @"message": @{@"hello": @"before load"}});
        Send(pane, @{@"pane": @"page", @"type": @"post", @"session": @8, @"message": @{@"hello": @"another session"}});
        BOOL loaded = Wait(^{ return (BOOL)(Actions(@"still").count && Actions(@"traversal").count &&
                                             Actions(@"symlink").count && Actions(@"file").count && Actions(@"got").count); }, 20);
        Send(pane, @{@"pane": @"page", @"type": @"post", @"session": @7, @"message": @[@1, @"after load"]});
        BOOL after = Wait(^{ return (BOOL)(Actions(@"got").count >= 2); }, 5);
        Send(pane, @{@"pane": @"page", @"type": @"bounds", @"session": @7, @"visible": @YES,
                     @"x": @0, @"y": @0, @"w": @500, @"h": @400});
        NSView *content = window.contentView;
        NSView *pageView = content.subviews.lastObject;
        NSDictionary *frame = @{@"x": @(pageView.frame.origin.x), @"y": @(pageView.frame.origin.y),
                                @"w": @(pageView.frame.size.width), @"h": @(pageView.frame.size.height)};
        NSArray *both = Layers(content);
        Send(tone, @{@"type": @"close", @"session": @1});
        NSArray *afterToneClosed = Layers(content);
        Send(pane, @{@"pane": @"page", @"type": @"close", @"session": @7});
        NSDictionary *result = @{@"loaded": @(loaded), @"after": @(after), @"events": events, @"layers": both,
                                 @"afterToneClosed": afterToneClosed, @"afterAllClosed": Layers(content),
                                 @"pageFrame": frame, @"flipped": @(content.isFlipped), @"card": @(card),
                                 @"libraryHeight": @(libraryHeight), @"paneHeight": @(paneHeight),
                                 @"plainHeight": @(plainHeight)};
        NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        printf("%s\n", [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding].UTF8String);
        return loaded && after && card ? 0 : 2;
    }
}
