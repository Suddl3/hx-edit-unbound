// The library view's window system on macOS (native.ui, native_mac.js createNamViewMacUi): what user32 and gdi32 are
// to native_win.js. Built into pane-host-macos.dylib beside pane_host_macos.m, so the one library loaded with the hooks
// (DYLD_INSERT_LIBRARIES) carries both the panes and the window layer.
//
// What it rests on, from HX Edit 3.82's own Mac code (otool; native_mac.js MAC_VIEW_UI_EVIDENCE has each instruction):
//   - XGInitPlatformWindow makes an XGView the window's content view, at the window's content rect; its root widget is
//     the window's. So a window's XG coordinates are its content view's.
//   - -[XGView XGPointFromEvent:]: x = (int)(local.x - 1), y = (int)(frame.height - local.y - 2), local the event's
//     point in the view, no backing scale. UIEventPoint below is that rule; PostClick inverts it.
//   - -[XGView mouseDown:] hands the event's clickCount to XGWindowPortXGView::HandleMouseDown: a double click is the
//     second press with clickCount 2 (Windows: WM_LBUTTONDBLCLK).
//   - XGWindowPortXGView::NSFontFromXGFont asks NSFontManager for the family at weight 5 and the XG size in points.
// Every event of HX Edit passes -[NSApplication sendEvent:] (as every Windows message passes DispatchMessageW), so that
// is where the handler sits: before HX Edit sees an event (enter, may swallow it) and after (leave).
// Every call is meant for the main thread; the few that may come from elsewhere say what they do there.
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include <objc/runtime.h>
#include <stdint.h>
#include <math.h>

// One event as the hooks read it (native_mac.js reads these offsets).
typedef struct {
    int32_t type;         // +0x00 NSEventType, or one of the HXUI_* kinds below
    int32_t clickCount;   // +0x04 mouse presses
    int32_t keyCode;      // +0x08 key events (kVK_*)
    int32_t buttons;      // +0x0c mouse moves: 1 left held, 2 right held
    int32_t x, y;         // +0x10 / +0x14 XG coordinates in the window (as -[XGView XGPointFromEvent:] gives them)
    void *window;         // +0x18 the NSWindow, or NULL
    int32_t character;    // +0x20 key events: the key's character, lower case (with Cmd held, the one the menus match)
    int32_t keyFlags;     // +0x24 key events: HXUI_KEY_* below
    double time;          // +0x28 key events: the event's own timestamp, seconds
} HXUIEvent;

enum {
    HXUI_KEY_COMMAND = 1, HXUI_KEY_SHIFT = 2, HXUI_KEY_OPTION = 4, HXUI_KEY_CONTROL = 8,
    HXUI_KEY_REPEAT = 16,     // a held key's repeat
    HXUI_KEY_PANE = 32,       // the keyboard is in one of our panes (on Windows a window of its own)
};

enum {
    HXUI_WAKE = 0x100,        // wake(): an application-defined event of ours, never passed on
    HXUI_SIZE = 0x101,        // NSWindowDidResizeNotification
    HXUI_RESIGN_KEY = 0x102,  // NSWindowDidResignKeyNotification (Windows: WM_ACTIVATE, inactive)
    HXUI_RESIGN_APP = 0x103,  // NSApplicationDidResignActiveNotification, once per window (WM_ACTIVATEAPP, 0)
    HXUI_CLOSE = 0x104,       // NSWindowWillCloseNotification (WM_DESTROY)
};
static const short WAKE_SUBTYPE = 0x4858;   // 'HX': HX Edit posts no application-defined events of its own
// The clicks hx_ui_post_click posts, known by their window and timestamp (both come back, the timestamp to within
// nanoseconds; AppKit keeps only the low 16 bits of an eventNumber, so that cannot mark them). The last few, until their release has passed.
static NSMutableArray<NSArray *> *postedClicks;
static void NotePosted(NSInteger window, NSTimeInterval at) {
    @synchronized ([NSEvent class]) {
        if (!postedClicks) postedClicks = [NSMutableArray array];
        [postedClicks addObject:@[@(window), @(at)]];
        while (postedClicks.count > 16) [postedClicks removeObjectAtIndex:0];
    }
}
// While a click we posted is passed on to HX Edit, our panes answer no hit test (pane_host_macos.m HXPaneView), so
// AppKit gives it to HX Edit's view under them (slice 3-6: the Workbench's chain clicks and TONE3000's steering, posted
// over the chain while the Workbench pane covers it; Windows posts to HX Edit's own window, which no pane is part of).
static int throughPanes;
int hx_ui_through_panes(void) { return throughPanes > 0; }
static BOOL Posted(NSEvent *source) {
    NSEventType type = source.type;
    if (type != NSEventTypeMouseMoved && type != NSEventTypeLeftMouseDown && type != NSEventTypeLeftMouseUp) return NO;
    @synchronized ([NSEvent class]) {
        for (NSUInteger i = 0; i < postedClicks.count; i++) {
            NSArray *entry = postedClicks[i];
            // (the timestamp comes back within a few nanoseconds, not always bit for bit: AppKit converts it)
            if ([entry[0] integerValue] != source.windowNumber || fabs([entry[1] doubleValue] - source.timestamp) > 1e-6) continue;
            if (type == NSEventTypeLeftMouseUp) [postedClicks removeObjectAtIndex:i];   // (the click is over)
            return YES;
        }
    }
    return NO;
}

// phase 0: before HX Edit sees the event; return 1 to swallow it. phase 1: after (always, swallowed or not).
typedef int (*HXUIHandler)(int phase, const HXUIEvent *event);
static HXUIHandler handler;
static IMP originalSendEvent;

static NSView *Content(NSWindow *window) { return window.contentView; }

// The window behind a pointer the hooks hold, only while it is one of this app's windows (never a stale one).
static NSWindow *Window(void *pointer) {
    if (!pointer) return nil;
    for (NSWindow *window in NSApp.windows) if ((__bridge void *)window == pointer) return window;
    return nil;
}

static void UIEventPoint(NSWindow *window, NSPoint inWindow, int32_t *x, int32_t *y) {
    NSView *view = Content(window);
    if (!view) { *x = *y = 0; return; }
    NSPoint local = [view convertPoint:inWindow fromView:nil];
    *x = (int32_t)(local.x - 1);
    *y = (int32_t)(view.frame.size.height - local.y - 2);
}

static int Deliver(int phase, HXUIEvent *event) {
    HXUIHandler current = handler;
    return current ? current(phase, event) : 0;
}

// Whether a view is, or is inside, one of our panes (pane_host_macos.m: HXPaneView, HXStartCover).
static BOOL InPane(NSView *view) {
    static Class paneView, startCover;
    if (!paneView) { paneView = NSClassFromString(@"HXPaneView"); startCover = NSClassFromString(@"HXStartCover"); }
    for (; view; view = view.superview)
        if ((paneView && [view isKindOfClass:paneView]) || (startCover && [view isKindOfClass:startCover])) return YES;
    return NO;
}

static void DescribeKey(NSEvent *source, HXUIEvent *event) {
    event->keyCode = source.keyCode;
    NSString *characters = source.characters.lowercaseString;
    event->character = characters.length ? [characters characterAtIndex:0] : 0;
    NSEventModifierFlags flags = source.modifierFlags;
    NSResponder *focus = source.window.firstResponder;
    event->keyFlags = (flags & NSEventModifierFlagCommand ? HXUI_KEY_COMMAND : 0) |
        (flags & NSEventModifierFlagShift ? HXUI_KEY_SHIFT : 0) | (flags & NSEventModifierFlagOption ? HXUI_KEY_OPTION : 0) |
        (flags & NSEventModifierFlagControl ? HXUI_KEY_CONTROL : 0) | (source.isARepeat ? HXUI_KEY_REPEAT : 0) |
        ([focus isKindOfClass:NSView.class] && InPane((NSView *)focus) ? HXUI_KEY_PANE : 0);
    event->time = source.timestamp;
}

static BOOL Describe(NSEvent *source, HXUIEvent *event) {
    memset(event, 0, sizeof *event);
    NSEventType type = source.type;
    switch (type) {
        case NSEventTypeLeftMouseDown: case NSEventTypeLeftMouseUp:
        case NSEventTypeRightMouseDown: case NSEventTypeRightMouseUp:
            event->clickCount = (int32_t)source.clickCount;
            break;
        case NSEventTypeMouseMoved: break;
        case NSEventTypeLeftMouseDragged: event->buttons = 1; break;
        case NSEventTypeRightMouseDragged: event->buttons = 2; break;
        case NSEventTypeKeyDown: DescribeKey(source, event); break;
        case NSEventTypeApplicationDefined:
            if (source.subtype != WAKE_SUBTYPE) return NO;
            event->type = HXUI_WAKE;
            event->window = (__bridge void *)[NSApp windowWithWindowNumber:source.windowNumber];
            return YES;
        default: return NO;
    }
    event->type = (int32_t)type;
    NSWindow *window = source.window;
    event->window = (__bridge void *)window;
    if (window && type != NSEventTypeKeyDown) UIEventPoint(window, source.locationInWindow, &event->x, &event->y);
    return YES;
}

static void PassOn(id app, SEL selector, NSEvent *source, BOOL posted) {
    if (posted) throughPanes++;
    ((void (*)(id, SEL, NSEvent *))originalSendEvent)(app, selector, source);
    if (posted) throughPanes--;
}

// The user's own press, release or drag on one of our panes (pane_host_macos.m: HXPaneView, HXStartCover) is the
// pane's, not HX Edit's: the hooks never see it, as on Windows, where a pane is a window of its own (Floor run s49:
// nam_view.js took a press on the Workbench's Close buttons, over HX Edit's sidebar edge, for a sidebar resize). The
// clicks we post for HX Edit pass the panes and are seen as before; mouse moves are seen as before.
static BOOL OverPane(NSEvent *source) {
    NSView *frame = source.window.contentView.superview;
    if (!frame) return NO;
    return InPane([frame hitTest:source.locationInWindow]);
}
// Whether the user's latest pointer event (never one we posted) was over one of our panes. nam_view.js asks for the
// resize cursor on a move along HX Edit's sidebar edge, which the Workbench covers; on Windows those moves never reach
// HX Edit's hooks. The moves still reach them here (the hooks learn the window from them); the cursor is not set.
static BOOL pointerOnPane;
static BOOL OnPane(NSEvent *source) {
    switch (source.type) {
        case NSEventTypeMouseMoved: pointerOnPane = OverPane(source); return NO;
        case NSEventTypeLeftMouseDown: case NSEventTypeLeftMouseUp: case NSEventTypeLeftMouseDragged:
        case NSEventTypeRightMouseDown: case NSEventTypeRightMouseUp: case NSEventTypeRightMouseDragged: break;
        default: return NO;
    }
    pointerOnPane = OverPane(source);
    return pointerOnPane;
}

static void SendEvent(id app, SEL selector, NSEvent *source) {
    HXUIEvent event;
    BOOL posted = Posted(source);
    if (!handler || (!posted && OnPane(source)) || !Describe(source, &event)) {
        PassOn(app, selector, source, posted);
        return;
    }
    int swallow = Deliver(0, &event);
    if (!swallow && event.type != HXUI_WAKE) PassOn(app, selector, source, posted);
    Deliver(1, &event);
}

static void Notify(int32_t type, NSWindow *window) {
    if (!handler) return;
    HXUIEvent event = {.type = type, .window = (__bridge void *)window};
    Deliver(0, &event);
    Deliver(1, &event);
}

// Takes -[NSApplication sendEvent:] (once) and observes the window notifications. Needs NSApp.
static BOOL installed;
static BOOL Install(void) {
    if (installed) return YES;
    if (!NSApp) return NO;
    Class class = object_getClass(NSApp);
    SEL selector = @selector(sendEvent:);
    Method method = class_getInstanceMethod(class, selector);
    if (!method) return NO;
    originalSendEvent = method_getImplementation(method);
    // (a method NSApp's class only inherits is added to it, so NSApplication itself is never changed)
    if (!class_addMethod(class, selector, (IMP)SendEvent, method_getTypeEncoding(method)))
        method_setImplementation(method, (IMP)SendEvent);
    NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
    [center addObserverForName:NSWindowDidResizeNotification object:nil queue:nil
                    usingBlock:^(NSNotification *note) { Notify(HXUI_SIZE, note.object); }];
    [center addObserverForName:NSWindowDidResignKeyNotification object:nil queue:nil
                    usingBlock:^(NSNotification *note) { Notify(HXUI_RESIGN_KEY, note.object); }];
    [center addObserverForName:NSWindowWillCloseNotification object:nil queue:nil
                    usingBlock:^(NSNotification *note) { Notify(HXUI_CLOSE, note.object); }];
    [center addObserverForName:NSApplicationDidResignActiveNotification object:nil queue:nil
                    usingBlock:^(NSNotification *note) {
        for (NSWindow *window in NSApp.windows) Notify(HXUI_RESIGN_APP, window);
    }];
    installed = YES;
    return YES;
}

// Install (once) or change the handler; NULL stops delivery. Any thread. HX Edit's hooks call it under the start-up
// hold (slice 5f-3), before NSApplicationMain has made NSApp: then sendEvent: is taken as the app finishes launching
// (NSApplicationWillFinishLaunchingNotification, posted on the main thread before the first event is sent). Slice 6b,
// Floor 2026-12-07: without this the host gave up and no event ever reached the view. 1: delivered now or once the
// app launches; 0: never (NSApp's class has no sendEvent:).
int hx_ui_set_handler(HXUIHandler next) {
    static dispatch_once_t once;
    static BOOL waiting;
    handler = next;
    dispatch_once(&once, ^{
        if (NSApp) { Install(); return; }
        waiting = YES;
        __block id observer = [NSNotificationCenter.defaultCenter
            addObserverForName:NSApplicationWillFinishLaunchingNotification object:nil queue:nil
                    usingBlock:^(NSNotification *note) {
            Install();
            [NSNotificationCenter.defaultCenter removeObserver:observer];
            observer = nil;
        }];
    });
    if (installed || waiting) return 1;
    return Install() ? 1 : 0;
}

// What the hooks ask of a window: bit 0 a window of this app, bit 1 it has a parent window, bit 2 it can become the
// main window, bit 3 visible, bit 4 its content view is an XGView. size: the content view's, in points (XG units).
int32_t hx_ui_window_info(void *pointer, double *size) {
    NSWindow *window = Window(pointer);
    if (!window) return 0;
    NSView *view = Content(window);
    size[0] = view.frame.size.width; size[1] = view.frame.size.height;
    Class xgView = NSClassFromString(@"XGView");
    return 1 | (window.parentWindow ? 2 : 0) | (window.canBecomeMainWindow ? 4 : 0) | (window.isVisible ? 8 : 0) |
           (xgView && [view isKindOfClass:xgView] ? 16 : 0);
}

// The key window, else the main window (GetActiveWindow); NULL when neither.
void *hx_ui_active_window(void) {
    return (__bridge void *)(NSApp.keyWindow ?: NSApp.mainWindow);
}

// A plain left click at an XG point of the window, posted to the queue as the user's own would arrive (a move, a press
// and a release), noted as ours (NotePosted): it reaches HX Edit's view even under a pane of ours. The point is where -[XGView XGPointFromEvent:] gives back exactly x, y. Any thread (postEvent is
// documented for subthreads).
int hx_ui_post_click(void *pointer, int32_t x, int32_t y) {
    NSWindow *window = Window(pointer);
    NSView *view = Content(window);
    if (!view) return 0;
    NSPoint local = NSMakePoint(x + 1.5, view.frame.size.height - y - 2.5);
    NSPoint at = [view convertPoint:local toView:nil];
    NSInteger number = window.windowNumber;
    NSTimeInterval now = NSProcessInfo.processInfo.systemUptime;
    NotePosted(number, now);
    NSEventType types[] = {NSEventTypeMouseMoved, NSEventTypeLeftMouseDown, NSEventTypeLeftMouseUp};
    for (int k = 0; k < 3; k++) {
        NSEvent *event = [NSEvent mouseEventWithType:types[k] location:at modifierFlags:0 timestamp:now
                                        windowNumber:number context:nil eventNumber:0 clickCount:k ? 1 : 0
                                            pressure:k == 1 ? 1.0 : 0.0];
        if (!event) return 0;
        [NSApp postEvent:event atStart:NO];
    }
    return 1;
}

// An event of ours to the window: the handler sees it (HXUI_WAKE), HX Edit never does. Any thread.
int hx_ui_wake(void *pointer) {
    NSWindow *window = Window(pointer);
    if (!window) return 0;
    NSEvent *event = [NSEvent otherEventWithType:NSEventTypeApplicationDefined location:NSZeroPoint modifierFlags:0
                                       timestamp:0 windowNumber:window.windowNumber context:nil
                                         subtype:WAKE_SUBTYPE data1:0 data2:0];
    if (!event) return 0;
    [NSApp postEvent:event atStart:NO];
    return 1;
}

// The window drawn now. Main thread only (0 elsewhere).
int hx_ui_repaint(void *pointer) {
    NSWindow *window = Window(pointer);
    if (!window || !NSThread.isMainThread) return 0;
    [Content(window) setNeedsDisplay:YES];
    [window displayIfNeeded];
    return 1;
}

// One pixel of the content view's layer tree as drawn (rendered into one pixel), [r, g, b]; 0 when it cannot be read
// (no layer, off the main thread, outside the view). XG point x, y is the view's top-left pixel x, y.
int hx_ui_pixel(void *pointer, int32_t x, int32_t y, uint8_t *rgb) {
    NSWindow *window = Window(pointer);
    NSView *view = Content(window);
    CALayer *layer = view.layer;
    if (!layer || !NSThread.isMainThread) return 0;
    CGFloat height = view.bounds.size.height;
    if (x < 0 || y < 0 || x >= view.bounds.size.width || y >= height) return 0;
    uint8_t pixel[4] = {0};
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(pixel, 1, 1, 8, 4, space,
                                                 kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
    CGColorSpaceRelease(space);
    if (!context) return 0;
    if (layer.geometryFlipped || view.isFlipped) {
        CGContextTranslateCTM(context, -x, height - y - 1);
        CGContextScaleCTM(context, 1, -1);
    } else {
        CGContextTranslateCTM(context, -x, -(height - y - 1));
    }
    [layer renderInContext:context];
    CGContextRelease(context);
    if (!pixel[3]) return 0;
    for (int k = 0; k < 3; k++) rgb[k] = pixel[k];
    return 1;
}

// The pointer in the window's XG coordinates (as an event there would carry it).
int hx_ui_cursor(void *pointer, int32_t *point) {
    NSWindow *window = Window(pointer);
    if (!window) return 0;
    NSPoint screen = NSEvent.mouseLocation;
    NSPoint inWindow = [window convertPointFromScreen:screen];
    UIEventPoint(window, inWindow, &point[0], &point[1]);
    return 1;
}

static NSCursor *resizeCursor;
void hx_ui_resize_cursor(void) {
    if (!NSThread.isMainThread || pointerOnPane) return;
    if (!resizeCursor) resizeCursor = NSCursor.resizeLeftRightCursor;
    [resizeCursor set];
}

// A caption's width in the family at the size HX Edit draws it (NSFontFromXGFont: weight 5, points); -1 when the
// family is not there (never another font's width).
double hx_ui_text_width(const char *family, const char *text, double size) {
    NSFont *font = [NSFontManager.sharedFontManager fontWithFamily:@(family) traits:0 weight:5 size:size];
    if (!font || ![font.familyName isEqualToString:@(family)]) return -1;
    NSString *string = @(text);
    if (!string) return -1;
    return [string sizeWithAttributes:@{NSFontAttributeName: font}].width;
}

// A warning (question 0: OK) or a Yes/No question whose default is No (question 1: 1 for Yes). Main thread: the
// alert runs modally there. Elsewhere a warning is shown on the main thread later and a question answers No.
int hx_ui_alert(const char *title, const char *text, int question) {
    NSString *heading = @(title) ?: @"", *body = @(text) ?: @"";
    NSAlert * (^make)(void) = ^{
        NSAlert *alert = [NSAlert new];
        alert.alertStyle = NSAlertStyleWarning;
        alert.messageText = heading;
        alert.informativeText = body;
        if (question) {
            [alert addButtonWithTitle:@"No"];          // first button: the default (Return)
            [alert addButtonWithTitle:@"Yes"];
        } else {
            [alert addButtonWithTitle:@"OK"];
        }
        return alert;
    };
    if (!NSThread.isMainThread) {
        if (!question) dispatch_async(dispatch_get_main_queue(), ^{ [make() runModal]; });
        return 0;
    }
    NSModalResponse answer = [make() runModal];
    return question && answer == NSAlertSecondButtonReturn ? 1 : 0;
}
