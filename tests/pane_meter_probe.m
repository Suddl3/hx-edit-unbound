// Slice 4-17: pane_host_macos.m's meter pane (the Classic DSP meter) in a throwaway app with an offscreen window (never
// shown). It opens where it is told (a row ~29 points tall is not too small), takes no click, follows its bounds, draws
// its bars, the compact form and a notice, and closes.
// Usage: pane_meter_probe <pane-host-macos.dylib>. Prints one JSON line.
#import <Cocoa/Cocoa.h>
#include <dlfcn.h>

typedef void (*PaneMessage)(const char *);
typedef void (*PaneCall)(const char *, PaneMessage);
typedef NSString *(*LabelCall)(id, int);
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

static void Spin(double seconds) {
    [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:seconds]];
}

static NSDictionary *Frame(NSView *view) {
    return @{@"x": @(view.frame.origin.x), @"y": @(view.frame.origin.y), @"w": @(view.frame.size.width),
             @"h": @(view.frame.size.height), @"hidden": @(view.hidden)};
}

// The pixel at (x, y) from the meter's top-left, as 0..255 sRGB.
static NSArray *Pixel(NSView *view, CGFloat x, CGFloat y) {
    NSView *meter = view.subviews.firstObject;
    NSBitmapImageRep *rep = [meter bitmapImageRepForCachingDisplayInRect:meter.bounds];
    [meter cacheDisplayInRect:meter.bounds toBitmapImageRep:rep];
    CGFloat scale = rep.pixelsWide / NSWidth(meter.bounds);
    NSColor *colour = [[rep colorAtX:(NSInteger)(x * scale) y:(NSInteger)(y * scale)] colorUsingColorSpace:NSColorSpace.sRGBColorSpace];
    return @[@((int)round(colour.redComponent * 255)), @((int)round(colour.greenComponent * 255)),
             @((int)round(colour.blueComponent * 255))];
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) return 64;
        events = [NSMutableArray array];
        void *library = dlopen(argv[1], RTLD_NOW);
        PaneCall pane = library ? (PaneCall)dlsym(library, "hx_pane") : NULL;
        LabelCall label = library ? (LabelCall)dlsym(library, "hx_meter_label") : NULL;
        LabelCall compactLabel = library ? (LabelCall)dlsym(library, "hx_meter_compact_label") : NULL;
        if (!pane || !label || !compactLabel) { printf("{\"error\": \"dlopen\"}\n"); return 1; }
        [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-20000, -20000, 900, 700)
            styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        NSView *content = window.contentView;
        NSDictionary *green = @{@"load": @42, @"used": @27, @"budget": @75, @"level": @"green"};
        NSDictionary *yellow = @{@"load": @57.5, @"used": @42.5, @"budget": @75, @"level": @"yellow"};
        NSDictionary *place = @{@"visible": @YES, @"x": @560, @"y": @8, @"w": @300, @"h": @29, @"compact": @NO};

        Send(pane, @{@"pane": @"meter", @"type": @"open", @"session": @0, @"window": @(window.windowNumber),
                     @"bounds": place, @"dsp": @[green, [NSNull null]]});
        Spin(0.1);
        NSView *view = content.subviews.lastObject;
        NSDictionary *opened = Frame(view);
        NSNumber *layer = @(view.layer.zPosition);
        CGFloat flippedY = content.isFlipped ? 8 + 10 : 700 - 8 - 10;
        NSView *hit = [content hitTest:[content convertPoint:NSMakePoint(600, flippedY) toView:content.superview]];
        BOOL passes = hit == nil || !([hit isDescendantOf:view]);
        // (DSP 1: 27 of 75, a green bar from x 92; DSP 2 not reported: the empty track)
        NSArray *bar = Pixel(view, 92 + 2, 14), *empty = Pixel(view, 150 + 92 + 2, 14), *back = Pixel(view, 1, 1);

        Send(pane, @{@"pane": @"meter", @"type": @"dsp", @"session": @0, @"dsp": @[yellow, green]});
        Spin(0.05);
        NSArray *yellowBar = Pixel(view, 92 + 2, 14), *secondBar = Pixel(view, 150 + 92 + 2, 14);

        Send(pane, @{@"pane": @"meter", @"type": @"bounds", @"session": @0, @"visible": @YES, @"x": @400, @"y": @8,
                     @"w": @140, @"h": @29, @"compact": @YES});
        Spin(0.05);
        NSDictionary *compact = Frame(view);
        NSArray *compactBack = Pixel(view, 1, 14);

        Send(pane, @{@"pane": @"meter", @"type": @"notice", @"session": @0, @"text": @"DSP 1 has no room for a NAM block"});
        Spin(0.05);
        NSArray *notice = Pixel(view, 1, 1);

        Send(pane, @{@"pane": @"meter", @"type": @"bounds", @"session": @7, @"visible": @NO});   // (another session)
        Spin(0.05);
        BOOL othersIgnored = !view.hidden;
        Send(pane, @{@"pane": @"meter", @"type": @"bounds", @"session": @0, @"visible": @NO});
        Spin(0.05);
        BOOL hidden = view.hidden;
        Send(pane, @{@"pane": @"meter", @"type": @"close", @"session": @0});
        Spin(0.05);
        BOOL closed = view.superview == nil;

        NSDictionary *result = @{
            @"flipped": @(content.isFlipped), @"opened": opened, @"layer": layer, @"passes": @(passes),
            @"bar": bar, @"empty": empty, @"back": back, @"yellowBar": yellowBar, @"secondBar": secondBar,
            @"compact": compact, @"compactBack": compactBack, @"notice": notice, @"othersIgnored": @(othersIgnored),
            @"hidden": @(hidden), @"closed": @(closed), @"events": events,
            @"labels": @[label(green, 0), label(yellow, 1), label(nil, 1), compactLabel(green, 0), compactLabel(nil, 1)],
        };
        NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        printf("%s\n", [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding].UTF8String);
        return 0;
    }
}
