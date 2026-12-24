// Drives window_host_macos.m as native_mac.js does, in a throwaway app with an offscreen window that is never shown.
// NSApp is a subclass that defines sendEvent: (the host must take its method, not NSApplication's) and records the
// mouse events that reach it past the host. Usage: window_host_probe <pane-host-macos.dylib>
// [<font file>]. Prints one JSON line. With HX_PROBE_EARLY=1 the handler is set as HX Edit's hooks set it under the
// start-up hold: from another thread, before NSApp exists; the app then finishes launching as NSApplicationMain does.
#import <Cocoa/Cocoa.h>
#import <CoreText/CoreText.h>
#import <QuartzCore/QuartzCore.h>
#include <dlfcn.h>
#include <objc/runtime.h>

typedef struct { int32_t type, clickCount, keyCode, buttons, x, y; void *window;
                 int32_t character, keyFlags; double time; } HXUIEvent;
typedef int (*Handler)(int, const HXUIEvent *);

static NSMutableArray *seen, *reached, *hits;   // hits: which view a press or release reached (XGView or a pane)
//   // what the handler saw; what HX Edit's side (the app's own sendEvent:) got
static int keysReached;
static int swallowType = -1;
static void *ourWindow;

@interface XGView : NSView
@end
@implementation XGView
@end

// A pane over HX Edit's view: the library's own pane view class (HXPaneView).
static NSView *Cover(NSRect frame) {
    Class pane = NSClassFromString(@"HXPaneView");
    return pane ? [[pane alloc] initWithFrame:frame] : nil;
}

// A click of the user's own (not posted by the host): a press and a release at an XG point of the window.
static void UserClick(NSWindow *window, int32_t x, int32_t y) {
    NSView *view = window.contentView;
    NSPoint at = [view convertPoint:NSMakePoint(x + 1.5, view.frame.size.height - y - 2.5) toView:nil];
    NSTimeInterval now = NSProcessInfo.processInfo.systemUptime;
    for (int k = 0; k < 2; k++)
        [NSApp postEvent:[NSEvent mouseEventWithType:k ? NSEventTypeLeftMouseUp : NSEventTypeLeftMouseDown location:at
                                       modifierFlags:0 timestamp:now windowNumber:window.windowNumber context:nil
                                         eventNumber:0 clickCount:1 pressure:k ? 0.0 : 1.0] atStart:NO];
}

@interface ProbeApp : NSApplication
@end
@implementation ProbeApp
- (void)sendEvent:(NSEvent *)event {
    if (event.type == NSEventTypeLeftMouseDown || event.type == NSEventTypeLeftMouseUp ||
        event.type == NSEventTypeApplicationDefined)
        [reached addObject:@(event.type)];
    if (event.type == NSEventTypeKeyDown) { keysReached++; return; }     // (counted, never acted on: no beep, no menu)
    // what the window's hit test finds at the press or release, as the window is about to deliver it (the probe's
    // window is never shown, so AppKit delivers no press into it: the hit test is what decides who would get it)
    if ((event.type == NSEventTypeLeftMouseDown || event.type == NSEventTypeLeftMouseUp) && event.window.contentView) {
        NSView *content = event.window.contentView;
        NSView *hit = [content hitTest:[content.superview convertPoint:event.locationInWindow fromView:nil]];
        [hits addObject:hit ? NSStringFromClass(hit.class) : @"none"];
    }
    [super sendEvent:event];
}
@end

static int Observe(int phase, const HXUIEvent *event) {
    [seen addObject:@{@"phase": @(phase), @"type": @(event->type), @"clicks": @(event->clickCount), @"x": @(event->x),
                      @"y": @(event->y), @"buttons": @(event->buttons), @"keyCode": @(event->keyCode),
                      @"character": @(event->character), @"keyFlags": @(event->keyFlags), @"time": @(event->time), @"ours": @(event->window == ourWindow)}];
    return phase == 0 && event->type == swallowType;
}

static void Pump(double seconds) {
    NSDate *until = [NSDate dateWithTimeIntervalSinceNow:seconds];
    while (until.timeIntervalSinceNow > 0) {
        NSEvent *event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:[NSDate dateWithTimeIntervalSinceNow:0.02]
                                               inMode:NSDefaultRunLoopMode dequeue:YES];
        if (event) [NSApp sendEvent:event];
    }
}

// A key press of the user's own.
static void UserKey(NSWindow *window, unsigned short code, NSString *character, NSEventModifierFlags flags, BOOL repeat) {
    [NSApp postEvent:[NSEvent keyEventWithType:NSEventTypeKeyDown location:NSZeroPoint modifierFlags:flags
                                     timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber
                                       context:nil characters:character charactersIgnoringModifiers:character
                                     isARepeat:repeat keyCode:code] atStart:NO];
}

// A mouse move of the user's own to an XG point of the window.
static void UserMove(NSWindow *window, int32_t x, int32_t y) {
    NSView *view = window.contentView;
    NSPoint at = [view convertPoint:NSMakePoint(x + 1.5, view.frame.size.height - y - 2.5) toView:nil];
    [NSApp postEvent:[NSEvent mouseEventWithType:NSEventTypeMouseMoved location:at modifierFlags:0
                                       timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:window.windowNumber
                                         context:nil eventNumber:0 clickCount:0 pressure:0.0] atStart:NO];
}

// Whether the resize cursor is set after the user's move to (x, y) and the hooks' call for it (nam_view.js's sidebar edge).
static BOOL ResizeAfterMove(NSWindow *window, int32_t x, int32_t y, void (*resizeCursor)(void)) {
    [NSCursor.arrowCursor set];
    UserMove(window, x, y);
    Pump(0.2);
    resizeCursor();
    return NSCursor.currentCursor == NSCursor.resizeLeftRightCursor;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc < 2) return 1;
        void *library = dlopen(argv[1], RTLD_NOW);
        if (!library) { fprintf(stderr, "%s\n", dlerror()); return 1; }
        int (*setHandler)(Handler) = dlsym(library, "hx_ui_set_handler");
        int32_t (*windowInfo)(void *, double *) = dlsym(library, "hx_ui_window_info");
        int (*postClick)(void *, int32_t, int32_t) = dlsym(library, "hx_ui_post_click");
        int (*wake)(void *) = dlsym(library, "hx_ui_wake");
        int (*pixel)(void *, int32_t, int32_t, uint8_t *) = dlsym(library, "hx_ui_pixel");
        int (*cursor)(void *, int32_t *) = dlsym(library, "hx_ui_cursor");
        double (*textWidth)(const char *, const char *, double) = dlsym(library, "hx_ui_text_width");
        int (*alert)(const char *, const char *, int) = dlsym(library, "hx_ui_alert");
        int (*repaint)(void *) = dlsym(library, "hx_ui_repaint");
        void *(*active)(void) = dlsym(library, "hx_ui_active_window");
        void (*resizeCursor)(void) = dlsym(library, "hx_ui_resize_cursor");
        if (!setHandler || !windowInfo || !postClick || !wake || !pixel || !cursor || !textWidth || !alert || !repaint || !active ||
            !resizeCursor)
            return 1;
        seen = [NSMutableArray array]; reached = [NSMutableArray array]; hits = [NSMutableArray array];
        NSMutableDictionary *result = [NSMutableDictionary dictionary];
        BOOL early = getenv("HX_PROBE_EARLY") && !strcmp(getenv("HX_PROBE_EARLY"), "1");
        __block int installedEarly = -1;
        if (early) {
            dispatch_semaphore_t set = dispatch_semaphore_create(0);
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT, 0), ^{
                installedEarly = setHandler(Observe);
                dispatch_semaphore_signal(set);
            });
            dispatch_semaphore_wait(set, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC));
            result[@"appBeforeHandler"] = @(NSApp != nil);
        }
        [ProbeApp sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        if (early) [NSApp finishLaunching];

        NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-4000, -4000, 300, 200)
                                                       styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        window.releasedWhenClosed = NO;
        XGView *view = [[XGView alloc] initWithFrame:NSMakeRect(0, 0, 300, 200)];
        view.wantsLayer = YES;
        window.contentView = view;
        view.layer.backgroundColor = NSColor.redColor.CGColor;
        CALayer *corner = [CALayer layer];                       // top-left 10 x 10 of the view, green
        corner.frame = view.layer.geometryFlipped ? CGRectMake(0, 0, 10, 10) : CGRectMake(0, 190, 10, 10);
        corner.backgroundColor = NSColor.greenColor.CGColor;
        [view.layer addSublayer:corner];
        ourWindow = (__bridge void *)window;

        double size[2] = {0, 0};
        result[@"info"] = @(windowInfo(ourWindow, size));
        result[@"size"] = @[@(size[0]), @(size[1])];
        result[@"stranger"] = @(windowInfo((void *)0x1234, size));    // never messaged: not one of the app's windows
        result[@"installed"] = @(early ? installedEarly : setHandler(Observe));

        result[@"posted"] = @(postClick(ourWindow, 40, 30));
        Pump(0.3);
        result[@"click"] = [seen copy]; result[@"clickReached"] = [reached copy]; result[@"clickHits"] = [hits copy];
        [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects];

        // A pane of ours over the point (slice 3-6): a posted click still reaches HX Edit's view under it; the user's
        // own click at the same point reaches the pane.
        NSView *cover = Cover(view.bounds);
        result[@"paneClass"] = @(cover != nil);
        if (cover) {
            [view addSubview:cover];
            postClick(ourWindow, 40, 30);
            Pump(0.3);
            result[@"underPane"] = [hits copy]; result[@"underPaneSeen"] = [seen copy];
            result[@"underPaneReached"] = [reached copy];
            [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects];
            UserClick(window, 40, 30);
            Pump(0.3);
            result[@"userOverPane"] = [hits copy];
            [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects];
            // (Floor run s49: a hook that takes a press, nam_view.js's sidebar edge under the Workbench, never gets the
            // user's own press over a pane: the hooks see no press or release there, and the pane gets both)
            swallowType = 1;
            UserClick(window, 40, 30);
            Pump(0.3);
            result[@"userOverPaneSwallowing"] = [hits copy]; result[@"userOverPaneSeen"] = [seen copy];
            [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects]; swallowType = -1;
            // (the known gap after d9831a1: a move of the user's over a pane on HX Edit's sidebar edge still reaches the
            // hooks, but the resize cursor they ask for is not set while the pointer is on the pane)
            result[@"resizeOverPane"] = @(ResizeAfterMove(window, 40, 30, resizeCursor));
            result[@"moveOverPaneSeen"] = [seen copy];
            [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects];
            [cover removeFromSuperview];
            result[@"resizeOffPane"] = @(ResizeAfterMove(window, 40, 30, resizeCursor));
            [seen removeAllObjects]; [reached removeAllObjects]; [hits removeAllObjects];
        }

        swallowType = 1;                                           // the press swallowed: the view never sees it
        postClick(ourWindow, 7, 150);
        Pump(0.3);
        result[@"swallowed"] = [seen copy]; result[@"swallowedReached"] = [reached copy];
        [seen removeAllObjects]; [reached removeAllObjects]; swallowType = -1;

        // key presses: the hooks learn the character, the modifiers and whether the keyboard is in a pane of ours
        NSEventModifierFlags command = NSEventModifierFlagCommand, shift = NSEventModifierFlagShift;
        UserKey(window, 6, @"Z", command | shift, NO);
        UserKey(window, 16, @"y", command, NO);
        UserKey(window, 16, @"y", command, YES);
        UserKey(window, 6, @"z", NSEventModifierFlagOption | NSEventModifierFlagControl, NO);
        UserKey(window, 53, @"\x1b", 0, NO);
        Pump(0.3);
        result[@"keys"] = [seen copy]; result[@"keysReached"] = @(keysReached);
        [seen removeAllObjects]; keysReached = 0;
        swallowType = NSEventTypeKeyDown;
        UserKey(window, 6, @"z", command | shift, NO);
        Pump(0.2);
        result[@"swallowedKey"] = [seen copy]; result[@"swallowedKeyReached"] = @(keysReached);
        [seen removeAllObjects]; keysReached = 0; swallowType = -1;
        NSView *typed = Cover(view.bounds);
        NSTextView *box = [[NSTextView alloc] initWithFrame:view.bounds];
        if (typed) {
            [typed addSubview:box];
            [view addSubview:typed];
            result[@"paneFocused"] = @([window makeFirstResponder:box]);
            UserKey(window, 6, @"z", command | shift, NO);
            Pump(0.2);
            result[@"paneKeys"] = [seen copy];
            [window makeFirstResponder:nil];
            [typed removeFromSuperview];
        }
        [seen removeAllObjects]; [reached removeAllObjects]; keysReached = 0;

        result[@"woke"] = @(wake(ourWindow));
        Pump(0.2);
        result[@"wake"] = [seen copy]; result[@"wakeReached"] = [reached copy];
        [seen removeAllObjects];

        [window setContentSize:NSMakeSize(320, 220)];
        Pump(0.1);
        result[@"resize"] = [seen copy];
        [seen removeAllObjects];

        [view.layer setNeedsDisplay];
        [CATransaction flush];
        corner.frame = view.layer.geometryFlipped ? CGRectMake(0, 0, 10, 10) : CGRectMake(0, 210, 10, 10);
        [CATransaction flush];
        uint8_t rgb[3] = {0};
        NSMutableArray *pixels = [NSMutableArray array];
        for (NSArray *at in @[@[@2, @2], @[@100, @100], @[@400, @5]]) {
            int ok = pixel(ourWindow, [at[0] intValue], [at[1] intValue], rgb);
            [pixels addObject:ok ? @[@(rgb[0]), @(rgb[1]), @(rgb[2])] : [NSNull null]];
        }
        result[@"pixels"] = pixels;
        result[@"repaint"] = @(repaint(ourWindow));
        int32_t point[2] = {0, 0};
        result[@"cursor"] = @(cursor(ourWindow, point));

        if (argc > 2) {
            CFURLRef url = (__bridge CFURLRef)[NSURL fileURLWithPath:@(argv[2])];
            result[@"registered"] = @(CTFontManagerRegisterFontsForURL(url, kCTFontManagerScopeProcess, NULL));
            result[@"roboto"] = @(textWidth("Roboto", "Clean Amp", 12));
            result[@"robotoLonger"] = @(textWidth("Roboto", "Clean Amp Clean Amp", 12));
        }
        result[@"missing"] = @(textWidth("No Such Family Here", "Clean Amp", 12));
        __block int answer = -1;
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT, 0), ^{
            answer = alert("Question", "Off the main thread", 1);      // never shown: answers No at once
            dispatch_semaphore_signal(done);
        });
        dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC));
        result[@"offMainQuestion"] = @(answer);
        result[@"active"] = @(active() == ourWindow);

        [window close];
        Pump(0.1);
        result[@"close"] = [seen copy];
        result[@"afterClose"] = @(windowInfo(ourWindow, size));

        NSData *json = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        printf("%s\n", [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding].UTF8String);
    }
    return 0;
}
