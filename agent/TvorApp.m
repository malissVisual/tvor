// 🕷️ Tvor.app – malý nativní spouštěč (tvor_app.sh ho přeloží přes clang).
//
//  * spuštění (dvojklik, Dock, Launchpad, po přihlášení) → start.sh ve složce agenta
//  * znovu dvojklik / klik v Docku, když Tvor běží → start.sh znovu; druhá kopie agenta jen řekne
//    běžícímu Tvorovi „otevři Doupě“ (~/.tvor-ukaz-doupe) a skončí
//  * Tvor skončí → spouštěč se do ~10 s ukončí taky
//
// Agent běží jako dítě TÉTO aplikace, takže macOS přičítá Zpřístupnění a Záznam obrazovky „Tvorovi“
// (cz.tvor.agent, stálý podpis „Tvor (mistni)“), ne Terminálu ani Pythonu.
#import <Cocoa/Cocoa.h>
#include <signal.h>

#ifndef TVOR_DIR
#error "TVOR_DIR musí být nastavená (-DTVOR_DIR=\"...\")"
#endif

@interface TvorDelegate : NSObject <NSApplicationDelegate>
@property (strong) NSMutableArray<NSTask *> *ulohy;
@property (strong) NSDate *spusteno;
@end

@implementation TvorDelegate

- (void)spust {
    NSTask *t = [NSTask new];
    t.executableURL = [NSURL fileURLWithPath:@"/bin/bash"];
    t.arguments = @[@"-c", @"exec /bin/bash start.sh </dev/null >> spider-app.log 2>&1"];
    t.currentDirectoryURL = [NSURL fileURLWithPath:@TVOR_DIR];
    NSMutableDictionary *env = [[[NSProcessInfo processInfo] environment] mutableCopy];
    env[@"TVOR_APP"] = @"1";
    env[@"TVOR_BUNDLE"] = [[NSBundle mainBundle] bundlePath];
    t.environment = env;
    NSError *err = nil;
    if ([t launchAndReturnError:&err]) {
        [self.ulohy addObject:t];
        self.spusteno = [NSDate date];
    } else {
        NSLog(@"Tvor: start.sh nejde spustit: %@", err);
    }
}

// běží agent?  naše dítě (start.sh → exec python agent.py), nebo pid ze zámku agenta
- (BOOL)bezi {
    for (NSTask *t in [self.ulohy copy]) {
        if (t.isRunning) return YES;
        [self.ulohy removeObject:t];
    }
    NSString *zamek = [NSHomeDirectory() stringByAppendingPathComponent:@".tvor-agent.lock"];
    NSString *s = [NSString stringWithContentsOfFile:zamek encoding:NSUTF8StringEncoding error:nil];
    int pid = [[s stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]] intValue];
    return pid > 1 && kill(pid, 0) == 0;
}

- (void)kontrola:(NSTimer *)timer {
    if ([[NSDate date] timeIntervalSinceDate:self.spusteno] > 20 && ![self bezi]) {
        [NSApp terminate:nil];
    }
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
    self.ulohy = [NSMutableArray new];
    [self spust];
    [NSTimer scheduledTimerWithTimeInterval:5.0 target:self selector:@selector(kontrola:) userInfo:nil repeats:YES];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)app hasVisibleWindows:(BOOL)flag {
    [self spust];
    return NO;
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        TvorDelegate *d = [TvorDelegate new];
        app.delegate = d;
        [app run];
    }
    return 0;
}
