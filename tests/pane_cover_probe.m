// Slice 3-7c: the start-up cover of pane_host_macos.m (hx_start_cover), in a throwaway app with an offscreen window.
// Asked for before any window exists, it covers HX Edit's first main window as soon as it is made (not yet shown),
// follows a replaced content view, says when the window is shown, and comes off when told or at its own limit.
// Usage: pane_cover_probe <pane-host-macos.dylib>. Prints one JSON line.
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include <dlfcn.h>

typedef void (*PaneMessage)(const char *);
typedef void (*PaneCall)(const char *, PaneMessage);
static NSMutableArray *events;

// The window host's event as the hooks read it (window_host_macos.m HXUIEvent).
typedef struct { int32_t type, clickCount, keyCode, buttons, x, y; void *window; } HXUIEvent;
typedef int (*HXUIHandler)(int phase, const HXUIEvent *event);
static int wakes;
static void *wakeWindow;
static int Seen(int phase, const HXUIEvent *event) {
    if (phase == 0 && event->type == 0x100 && event->window == wakeWindow) wakes++;   // (HXUI_WAKE)
    return 0;
}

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

static BOOL Wait(BOOL (^done)(void), double seconds) {
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:seconds];
    while (!done() && deadline.timeIntervalSinceNow > 0) {
        // (events dispatched as an app's own loop does, so a posted wake reaches -[NSApplication sendEvent:])
        NSEvent *event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:[NSDate dateWithTimeIntervalSinceNow:0.02]
                                               inMode:NSDefaultRunLoopMode dequeue:YES];
        if (event) [NSApp sendEvent:event];
    }
    return done();
}

static NSView *Cover(NSView *content) {
    for (NSView *view in content.subviews)
        if ([NSStringFromClass(view.class) isEqual:@"HXStartCover"]) return view;
    return nil;
}

static NSDictionary *Describe(NSView *content) {
    NSView *cover = Cover(content);
    if (!cover) return @{@"present": @NO};
    CGFloat r = 0, g = 0, b = 0, a = 0;
    [[[NSColor colorWithCGColor:cover.layer.backgroundColor] colorUsingColorSpace:NSColorSpace.sRGBColorSpace]
        getRed:&r green:&g blue:&b alpha:&a];
    return @{@"present": @YES, @"z": @(cover.layer.zPosition),
             @"rgb": [NSString stringWithFormat:@"%02x%02x%02x", (int)lround(r * 255), (int)lround(g * 255), (int)lround(b * 255)],
             @"fills": @(NSEqualRects(cover.frame, content.bounds))};
}

static NSArray *Named(NSString *name) {
    return [events filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"event == %@", name]];
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) return 64;
        events = [NSMutableArray array];
        void *library = dlopen(argv[1], RTLD_NOW);
        PaneCall cover = library ? (PaneCall)dlsym(library, "hx_start_cover") : NULL;
        int (*setHandler)(HXUIHandler) = library ? (int (*)(HXUIHandler))dlsym(library, "hx_ui_set_handler") : NULL;
        if (!cover || !setHandler) { printf("{\"error\": \"dlopen\"}\n"); return 1; }
        [NSApplication sharedApplication];
        setHandler(Seen);
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        NSMutableDictionary *result = [NSMutableDictionary dictionary];

        Send(cover, @{@"on": @YES, @"ms": @4000});
        Wait(^{ return NO; }, 0.2);
        result[@"beforeWindow"] = [events copy];                           // (no window yet: nothing to cover)

        NSPanel *panel = [[NSPanel alloc] initWithContentRect:NSMakeRect(-20000, -20000, 200, 100)
            styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-20000, -20000, 900, 700)
            styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskResizable backing:NSBackingStoreBuffered defer:NO];
        window.releasedWhenClosed = NO;
        wakeWindow = (__bridge void *)window;
        Wait(^{ return (BOOL)(Named(@"on").count > 0); }, 2);
        result[@"panelCovered"] = @(Cover(panel.contentView) != nil);
        result[@"made"] = Describe(window.contentView);
        result[@"visibleWhenCovered"] = @(window.isVisible);
        result[@"shownBeforeShow"] = @(Named(@"shown").count);
        result[@"wakesBeforeShow"] = @(wakes);

        NSView *replaced = [[NSView alloc] initWithFrame:window.contentView.frame];
        window.contentView = replaced;                                        // (HX Edit may replace its content view)
        Wait(^{ return (BOOL)(Cover(replaced) != nil); }, 2);
        result[@"replaced"] = Describe(replaced);

        [window orderFrontRegardless];
        Wait(^{ return (BOOL)(Named(@"shown").count > 0); }, 2);
        NSDictionary *shown = Named(@"shown").firstObject;
        result[@"shownWindow"] = @([shown[@"window"] integerValue] == window.windowNumber);
        Wait(^{ return NO; }, 0.7);                                           // (events to the window drain here)
        result[@"wakesWhileShown"] = @(wakes);

        [window setContentSize:NSMakeSize(1200, 800)];
        Wait(^{ return NO; }, 0.1);
        result[@"resized"] = Describe(window.contentView);

        Send(cover, @{@"on": @NO, @"why": @"page-ready"});
        Wait(^{ return (BOOL)(Named(@"off").count > 0); }, 2);
        result[@"afterOff"] = Describe(window.contentView);
        result[@"off"] = Named(@"off");
        int wakesAtOff = wakes;
        Wait(^{ return NO; }, 0.5);
        result[@"wakesAfterOff"] = @(wakes - wakesAtOff);

        [events removeAllObjects];                                            // (again, the window already there)
        Send(cover, @{@"on": @YES, @"ms": @300});
        Wait(^{ return (BOOL)(Named(@"off").count > 0); }, 3);
        result[@"again"] = [events copy];
        result[@"afterLimit"] = Describe(window.contentView);

        [events removeAllObjects];
        Send(cover, @{@"on": @NO, @"why": @"page-ready"});                    // (nothing on: nothing said)
        Wait(^{ return NO; }, 0.1);
        result[@"offWhenNone"] = [events copy];

        NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        printf("%s\n", [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding].UTF8String);
        [window close];
        [panel close];
        return 0;
    }
}
