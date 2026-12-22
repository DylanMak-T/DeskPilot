// End-to-end fixture for real ScreenCaptureKit timing. Only our own synthetic window.
// The bundle and results live in an isolated test directory, not the actual probe's.
#define main picker_main
#include "meeting-labels.m"
#undef main

@interface Fixture : NSObject <NSApplicationDelegate>
@end
@implementation Fixture {
    NSWindow *window;
    Probe *probe;
}
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    window = [[NSWindow alloc] initWithContentRect:NSMakeRect(40,60,600,150)
        styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
    window.title = @"DeskPilot · 模拟文字测试（自动关闭）";
    window.backgroundColor = NSColor.whiteColor;
    int x = 48;
    for (NSString *label in @[@"加入会议", @"快速会议"]) {
        NSTextField *text = [NSTextField labelWithString:label];
        text.font = [NSFont systemFontOfSize:32];
        text.textColor = NSColor.blackColor;
        text.frame = NSMakeRect(x,48,210,52);
        [window.contentView addSubview:text];
        x += 290;
    }
    [window orderFront:nil];
    [window display];
    CGWindowID wid = (CGWindowID)window.windowNumber;
    probe = [Probe new];
    [SCShareableContent getCurrentProcessShareableContentWithCompletionHandler:
     ^(SCShareableContent *content, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            for (SCWindow *candidate in content.windows) {
                if (wid != candidate.windowID || wid != self->window.windowNumber ||
                    candidate.owningApplication.processID != getpid()) continue;
                SCContentFilter *filter = [[SCContentFilter alloc]
                    initWithDesktopIndependentWindow:candidate];
                [self->probe startFilter:filter size:self->window.frame.size];
                return;
            }
            finish(@"fixture_unavailable",NO,NO);
        });
    }];
}
@end

int main(void) {
    @autoreleasepool {
        if (![NSBundle.mainBundle.bundleIdentifier isEqual:@"local.longxianao.fixture"] ||
            ![file(@"").path.lastPathComponent isEqual:@"local-window-test"]) return 2;
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Fixture *fixture = [Fixture new];
        app.delegate = fixture;
        [app run];
        return 0;
    }
}
