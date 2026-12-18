// 🕷️ Tvor.app – malý nativní spouštěč (tvor_app.sh ho přeloží přes clang).
//
//  * spuštění (dvojklik, Dock, Launchpad, po přihlášení) → start.sh ve složce agenta
//  * Tvor v Docku s tečkou „běží“; klik v Docku / dvojklik, když Tvor běží → velké okno Tvora
//    (značka ~/.tvor-ukaz-doupe, kterou si overlay hned přečte)
//  * Ukončit (Dock, ⌘Q) → ukončí i Tvora;  Tvor skončí sám → spouštěč se do ~10 s ukončí taky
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
@property BOOL konciSam;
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
    int pid = [self pidAgenta];
    return pid > 1 && kill(pid, 0) == 0;
}

- (int)pidAgenta {
    NSString *zamek = [NSHomeDirectory() stringByAppendingPathComponent:@".tvor-agent.lock"];
    NSString *s = [NSString stringWithContentsOfFile:zamek encoding:NSUTF8StringEncoding error:nil];
    return [[s stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]] intValue];
}

- (void)ukazOkno {
    NSString *z = [NSHomeDirectory() stringByAppendingPathComponent:@".tvor-ukaz-doupe"];
    [@"okno" writeToFile:z atomically:YES encoding:NSUTF8StringEncoding error:nil];
}

- (void)otevri {
    if ([self bezi]) [self ukazOkno]; else [self spust];
}

- (void)ukoncit:(id)sender {
    [NSApp terminate:nil];
}

- (void)applicationWillTerminate:(NSNotification *)n {
    if (self.konciSam) return;
    int pid = [self pidAgenta];
    if (pid > 1 && kill(pid, 0) == 0) kill(pid, SIGTERM);     // ⌘Q / Ukončit v Docku = konec Tvora
}

- (void)kontrola:(NSTimer *)timer {
    if ([[NSDate date] timeIntervalSinceDate:self.spusteno] > 20 && ![self bezi]) {
        self.konciSam = YES;
        [NSApp terminate:nil];
    }
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
    self.ulohy = [NSMutableArray new];
    self.spusteno = [NSDate date];
    // minimální menu aplikace (Tvor → Ukončit Tvora ⌘Q)
    NSMenu *hlavni = [NSMenu new];
    NSMenuItem *polozka = [NSMenuItem new];
    [hlavni addItem:polozka];
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@"Tvor"];
    [menu addItemWithTitle:@"Otevřít Tvora" action:@selector(otevriMenu:) keyEquivalent:@"o"];
    [menu addItem:[NSMenuItem separatorItem]];
    [menu addItemWithTitle:@"Ukončit Tvora" action:@selector(ukoncit:) keyEquivalent:@"q"];
    for (NSMenuItem *i in menu.itemArray) i.target = self;
    polozka.submenu = menu;
    NSApp.mainMenu = hlavni;
    BOOL pozadi = [[[NSProcessInfo processInfo] environment][@"TVOR_POZADI"] length] > 0;
    if ([self bezi]) { if (!pozadi) [self ukazOkno]; } else [self spust];
    [NSTimer scheduledTimerWithTimeInterval:5.0 target:self selector:@selector(kontrola:) userInfo:nil repeats:YES];
}

- (void)otevriMenu:(id)sender {
    [self otevri];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)app hasVisibleWindows:(BOOL)flag {
    [self otevri];
    return NO;
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];   // ikona v Docku s tečkou „běží“
        TvorDelegate *d = [TvorDelegate new];
        app.delegate = d;
        [app run];
    }
    return 0;
}
