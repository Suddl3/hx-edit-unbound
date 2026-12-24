#import <Cocoa/Cocoa.h>

static NSFileHandle *OpenLauncherLog(void) {
    NSFileManager *files = NSFileManager.defaultManager;
    NSURL *folder = [[files URLsForDirectory:NSLibraryDirectory inDomains:NSUserDomainMask].firstObject
        URLByAppendingPathComponent:@"Logs/HX Edit Unbound" isDirectory:YES];
    if (![files createDirectoryAtURL:folder withIntermediateDirectories:YES attributes:nil error:nil]) return nil;
    NSURL *file = [folder URLByAppendingPathComponent:@"launcher.log"];
    NSURL *previous = [folder URLByAppendingPathComponent:@"launcher.previous.log"];
    [files removeItemAtURL:previous error:nil];
    [files moveItemAtURL:file toURL:previous error:nil];
    if (![files createFileAtPath:file.path contents:nil attributes:nil]) return nil;
    NSFileHandle *log = [NSFileHandle fileHandleForWritingAtPath:file.path];
    NSString *header = [NSString stringWithFormat:@"HX Edit Unbound launcher started %@\n", NSDate.date];
    [log writeData:[header dataUsingEncoding:NSUTF8StringEncoding]];
    return log;
}

@interface NAMLauncher : NSObject <NSApplicationDelegate>
@property (strong) NSTask *task;
@end

@implementation NAMLauncher
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSURL *resources = NSBundle.mainBundle.resourceURL;
    NSTask *task = [[NSTask alloc] init];
    task.executableURL = [resources URLByAppendingPathComponent:@"runtime/bin/python3.13"];
    task.currentDirectoryURL = resources;
    NSMutableArray<NSString *> *arguments = [NSMutableArray arrayWithArray:@[
        @"-E", @"-s", @"-B", [resources URLByAppendingPathComponent:@"start-hx-edit-nam-macos.py"].path
    ]];
    for (NSString *argument in [NSProcessInfo.processInfo.arguments subarrayWithRange:
             NSMakeRange(1, NSProcessInfo.processInfo.arguments.count - 1)]) {
        if (![argument hasPrefix:@"-psn_"]) [arguments addObject:argument];
    }
    task.arguments = arguments;
    // Started with `open` or from Finder, the launcher's stdout and stderr went nowhere and a failure was silent.
    // They go to ~/Library/Logs/HX Edit Unbound/launcher.log (user_data.logs names the same folder); the last run's
    // log is kept as launcher.previous.log.
    NSFileHandle *log = OpenLauncherLog();
    if (log) {
        task.standardOutput = log;
        task.standardError = log;
    }
    task.terminationHandler = ^(NSTask *finished) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [NSApp terminate:nil];
        });
    };
    NSError *error;
    if (![task launchAndReturnError:&error]) {
        NSAlert *alert = [NSAlert alertWithError:error];
        [alert runModal];
        [NSApp terminate:nil];
        return;
    }
    self.task = task;
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!self.task.running) return NSTerminateNow;
    [self.task interrupt];
    return NSTerminateCancel;
}
@end

int main(void) {
    @autoreleasepool {
        NSApplication *application = NSApplication.sharedApplication;
        [application setActivationPolicy:NSApplicationActivationPolicyAccessory];
        NAMLauncher *delegate = [[NAMLauncher alloc] init];
        application.delegate = delegate;
        [application run];
    }
    return 0;
}
