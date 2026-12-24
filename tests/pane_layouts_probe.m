// Slice 3-5: the layout panes (the Workbench and Focus Mode) and the Unbound menu of pane_host_macos.m, in a throwaway
// app with an offscreen window (never shown). The Workbench, Focus Mode and a plain page open together; the page is
// told when it is shown, the hooks the first time; a hidden pane gives the keyboard back; the menu's choice is an event.
// Usage: pane_layouts_probe <pane-host-macos.dylib> <page folder>. Prints one JSON line; exits 2 on a timeout.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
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

static NSArray *Matching(NSString *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    NSPredicate *predicate = [NSPredicate predicateWithFormat:format arguments:arguments];
    va_end(arguments);
    return [events filteredArrayUsingPredicate:predicate];
}

static BOOL Wait(BOOL (^done)(void), double seconds) {
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:seconds];
    while (!done() && deadline.timeIntervalSinceNow > 0)
        [NSRunLoop.mainRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    return done();
}

static NSArray *Got(NSNumber *session) {
    NSMutableArray *got = [NSMutableArray array];
    for (NSDictionary *event in Matching(@"session == %@ AND type == 'action' AND name == 'got'", session))
        [got addObject:event[@"value"]];
    return got;
}

static NSDictionary *MenuState(void) {
    NSMenuItem *top = [NSApp.mainMenu itemWithTitle:@"Unbound"];
    NSMutableArray *items = [NSMutableArray array];
    for (NSMenuItem *item in top.submenu.itemArray)
        [items addObject:@{@"title": item.title, @"on": @(item.state == NSControlStateValueOn), @"hidden": @(item.hidden)}];
    return @{@"tops": @([NSApp.mainMenu.itemArray filteredArrayUsingPredicate:
                            [NSPredicate predicateWithFormat:@"title == 'Unbound'"]].count), @"items": items};
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 3) return 64;
        events = [NSMutableArray array];
        void *library = dlopen(argv[1], RTLD_NOW);
        PaneCall pane = library ? (PaneCall)dlsym(library, "hx_pane") : NULL;
        PaneCall menu = library ? (PaneCall)dlsym(library, "hx_unbound_menu") : NULL;
        PaneCall tone = library ? (PaneCall)dlsym(library, "hx_tone_browser") : NULL;
        if (!pane || !menu || !tone) { printf("{\"error\": \"dlopen\"}\n"); return 1; }
        [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        NSApp.mainMenu = [[NSMenu alloc] initWithTitle:@"Main"];
        [NSApp.mainMenu addItemWithTitle:@"HX Edit" action:nil keyEquivalent:@""];
        [NSApp.mainMenu addItemWithTitle:@"Help" action:nil keyEquivalent:@""];
        NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-20000, -20000, 900, 700)
            styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        NSView *content = window.contentView;
        NSString *folder = @(argv[2]);
        NSDictionary *hidden = @{@"visible": @NO};
        NSDictionary *hosts = @{@"app.focus.example": folder};

        for (NSArray *pair in @[@[@"workbench", @11], @[@"focus", @12], @[@"page", @13]]) {
            Send(pane, @{@"pane": pair[0], @"type": @"open", @"session": pair[1], @"window": @(window.windowNumber),
                         @"bounds": hidden, @"page": @"hxpane://app.focus.example/page.html", @"hosts": hosts});
        }
        BOOL loaded = Wait(^{ return (BOOL)(Matching(@"type == 'ready'").count == 3); }, 20);
        NSArray *layers = [content.subviews valueForKeyPath:@"layer.zPosition"];
        NSView *workbench = content.subviews.firstObject;
        CGColorRef background = workbench.layer.backgroundColor;
        NSColor *rgb = background ? [[NSColor colorWithCGColor:background] colorUsingColorSpace:NSColorSpace.sRGBColorSpace] : nil;
        NSArray *colour = rgb ? @[@(rgb.redComponent), @(rgb.greenComponent), @(rgb.blueComponent)] : @[];

        // Shown, hidden and shown again: the page hears each change, the hooks the first showing only.
        NSDictionary *place = @{@"pane": @"workbench", @"type": @"bounds", @"session": @11, @"visible": @YES,
                                @"x": @0, @"y": @24, @"w": @880, @"h": @600};
        Send(pane, place);
        BOOL told = Wait(^{ return (BOOL)(Got(@11).count >= 1); }, 5);
        WKWebView *web = (WKWebView *)workbench.subviews.firstObject;
        [window makeFirstResponder:web];
        BOOL focused = window.firstResponder == web;
        Send(pane, @{@"pane": @"workbench", @"type": @"bounds", @"session": @11, @"visible": @NO});
        NSResponder *afterHide = window.firstResponder;
        BOOL keyboardBack = afterHide != web && ![afterHide isKindOfClass:NSView.class] ? YES :
            ![(NSView *)afterHide isDescendantOf:workbench];
        Send(pane, @{@"pane": @"workbench", @"type": @"bounds", @"session": @11, @"visible": @NO});   // (no change)
        Send(pane, place);
        Wait(^{ return (BOOL)(Got(@11).count >= 3); }, 5);
        NSDictionary *frame = @{@"x": @(workbench.frame.origin.x), @"y": @(workbench.frame.origin.y),
                                @"w": @(workbench.frame.size.width), @"h": @(workbench.frame.size.height)};

        // The Unbound menu: made once, its check follows, a choice comes back as an event.
        NSDictionary *items = @{@"items": @[@[@"workbench", @"Workbench"], @[@"focus", @"Focus Mode"], @[@"classic", @"Classic"]],
                                @"checked": @"classic"};
        Send(menu, items);
        NSDictionary *first = MenuState();
        Send(menu, items);
        Send(menu, @{@"checked": @"workbench"});
        NSDictionary *second = MenuState();
        // (the known gap after slice 4-5b: an item hidden by name, shown again; a message without hidden keeps them)
        Send(menu, @{@"hidden": @[@"focus"]});
        NSDictionary *hiddenOne = MenuState();
        Send(menu, @{@"checked": @"workbench"});
        NSDictionary *hiddenKept = MenuState();
        Send(menu, @{@"hidden": @[]});
        NSDictionary *hiddenNone = MenuState();
        NSMenuItem *top = [NSApp.mainMenu itemWithTitle:@"Unbound"];
        NSInteger topAt = [NSApp.mainMenu indexOfItem:top];
        [top.submenu performActionForItemAtIndex:1];
        BOOL chosen = Wait(^{ return (BOOL)(Matching(@"type == 'menu'").count >= 1); }, 5);
        // HX Edit builds its menu bar after the hooks made the menu (or again later): it comes back by itself.
        NSApp.mainMenu = [[NSMenu alloc] initWithTitle:@"Main"];
        [NSApp.mainMenu addItemWithTitle:@"HX Edit" action:nil keyEquivalent:@""];
        [NSApp.mainMenu addItemWithTitle:@"Help" action:nil keyEquivalent:@""];
        BOOL rebuilt = Wait(^{ return (BOOL)([NSApp.mainMenu itemWithTitle:@"Unbound"] != nil); }, 5);

        // Slice 3-6: TONE3000 over the Workbench's lower panel ("over": above the layout panes), back over HX Edit's own
        // panel (as the layout panes); a layout pane shown again comes to the top (Windows' set_raise(True)).
        Send(tone, @{@"type": @"open", @"session": @21, @"window": @(window.windowNumber),
                     @"bounds": @{@"visible": @YES, @"x": @10, @"y": @300, @"w": @500, @"h": @300, @"over": @YES}});
        NSView *tonePane = content.subviews.lastObject;
        NSNumber *toneOver = @(tonePane.layer.zPosition);
        Send(tone, @{@"type": @"bounds", @"session": @21, @"visible": @YES, @"x": @10, @"y": @300, @"w": @500, @"h": @300});
        NSNumber *toneDocked = @(tonePane.layer.zPosition);
        BOOL toneAboveBefore = [content.subviews indexOfObject:tonePane] > [content.subviews indexOfObject:workbench];
        Send(pane, @{@"pane": @"workbench", @"type": @"bounds", @"session": @11, @"visible": @NO});
        Send(pane, place);
        BOOL workbenchOnTop = content.subviews.lastObject == workbench;
        Send(tone, @{@"type": @"close", @"session": @21});
        NSArray *scales = [Matching(@"session == 11 AND type == 'action'") valueForKey:@"scale"];

        Send(pane, @{@"pane": @"focus", @"type": @"close", @"session": @12});
        NSArray *afterFocusClosed = [content.subviews valueForKeyPath:@"layer.zPosition"];
        Send(pane, @{@"pane": @"workbench", @"type": @"close", @"session": @11});
        Send(pane, @{@"pane": @"page", @"type": @"close", @"session": @13});

        NSDictionary *result = @{@"loaded": @(loaded), @"told": @(told), @"layers": layers, @"colour": colour,
                                 @"got": Got(@11), @"shownEvents": Matching(@"session == 11 AND type == 'shown'"),
                                 @"focusShown": Matching(@"session == 12 AND type == 'shown'"),
                                 @"focused": @(focused), @"keyboardBack": @(keyboardBack), @"frame": frame,
                                 @"flipped": @(content.isFlipped), @"menuFirst": first, @"menuSecond": second, @"menuHiddenOne": hiddenOne,
                                 @"menuHiddenKept": hiddenKept, @"menuHiddenNone": hiddenNone,
                                 @"menuAt": @(topAt), @"chosen": Matching(@"type == 'menu'"), @"rebuilt": @(rebuilt),
                                 @"afterFocusClosed": afterFocusClosed,
                                 @"toneOver": toneOver, @"toneDocked": toneDocked, @"toneAboveBefore": @(toneAboveBefore),
                                 @"workbenchOnTop": @(workbenchOnTop), @"scales": scales,
                                 @"backing": @(window.backingScaleFactor),
                                 @"afterAllClosed": [content.subviews valueForKeyPath:@"layer.zPosition"]};
        NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        printf("%s\n", [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding].UTF8String);
        return loaded && told && chosen ? 0 : 2;
    }
}
