// Single-purpose read-only diagnostics. No AX action, event, screenshot or network.
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>

static NSMutableDictionary *report;
static NSUInteger remaining = 1600;
static NSDate *deadline;

static id readAttr(AXUIElementRef element, CFStringRef name) {
    CFTypeRef value = NULL;
    if (AXUIElementCopyAttributeValue(element, name, &value) != kAXErrorSuccess)
        return nil;
    return CFBridgingRelease(value);
}

static void inspect(AXUIElementRef element, NSUInteger depth) {
    if (remaining == 0 || depth > 30 || deadline.timeIntervalSinceNow < 0) return;
    remaining--;
    NSString *role = readAttr(element, kAXRoleAttribute);
    if ([role isEqual:@"AXTextField"] || [role isEqual:@"AXTextArea"] ||
        [role isEqual:@"AXComboBox"] || [role isEqual:@"AXWebArea"]) return;
    BOOL action = [@[@"AXButton",@"AXCheckBox",@"AXRadioButton",@"AXMenuButton",
                      @"AXSwitch",@"AXPopUpButton"] containsObject:role ?: @""];
    if (action) report[@"buttons"] = @([report[@"buttons"] intValue] + 1);
    for (NSString *key in @[@"AXTitle",@"AXDescription",@"AXHelp",@"AXIdentifier"]) {
        id label = readAttr(element, (__bridge CFStringRef)key);
        if (![label isKindOfClass:NSString.class]) continue;
        if ([label isEqual:@"会议号"] || [label isEqual:@"会议号："] ||
            [label isEqual:@"Meeting ID"]) report[@"numberLabel"] = @YES;
        if (!action) continue;
        if ([@[@"加入会议",@"加入",@"Join Meeting",@"Join"] containsObject:label])
            report[@"join"] = @YES;
        if ([@[@"快速会议",@"立即开会",@"Quick Meeting",@"Meet Now"] containsObject:label])
            report[@"quick"] = @YES;
        if ([@[@"登录",@"登录/注册",@"Log In",@"Sign In"] containsObject:label])
            report[@"login"] = @YES;
        for (NSString *device in @[@"麦克风",@"摄像头"]) {
            if (![label containsString:device]) continue;
            NSString *prefix = [device isEqual:@"麦克风"] ? @"mic" : @"camera";
            report[prefix] = @YES;
            if ([@[@"AXSwitch",@"AXCheckBox"] containsObject:role] &&
                [readAttr(element,kAXValueAttribute) isKindOfClass:NSNumber.class])
                report[[prefix stringByAppendingString:@"ValueReadable"]] = @YES;
        }
    }
    for (id child in readAttr(element,kAXChildrenAttribute)) {
        if (remaining == 0 || deadline.timeIntervalSinceNow < 0) break;
        inspect((__bridge AXUIElementRef)child,depth+1);
    }
}

int main(void) {
    @autoreleasepool {
        NSURL *folder = NSBundle.mainBundle.bundleURL.URLByDeletingLastPathComponent;
        NSURL *output = [folder URLByAppendingPathComponent:@"meeting-capabilities.json"];
        BOOL prompt = [NSFileManager.defaultManager fileExistsAtPath:
            [folder URLByAppendingPathComponent:@"request-ax"].path];
        BOOL trusted = AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)
            @{(__bridge NSString *)kAXTrustedCheckOptionPrompt:@(prompt)});
        NSRunningApplication *target =
            [NSRunningApplication runningApplicationsWithBundleIdentifier:@"com.tencent.meeting"].firstObject;
        BOOL exact = [target.bundleURL.path isEqualToString:@"/Applications/TencentMeeting.app"];
        report = [@{@"trusted":@(trusted),@"running":@(exact),@"buttons":@0} mutableCopy];
        if (trusted && exact) {
            AXUIElementRef app = AXUIElementCreateApplication(target.processIdentifier);
            AXUIElementSetMessagingTimeout(app, 1.0);
            deadline = [NSDate dateWithTimeIntervalSinceNow:10];
            NSArray *windows = readAttr(app,kAXWindowsAttribute);
            report[@"windows"] = @(windows.count);
            for (id window in windows) inspect((__bridge AXUIElementRef)window,0);
            report[@"inspected"] = @(1600-remaining);
            report[@"limited"] = @(!remaining || deadline.timeIntervalSinceNow < 0);
            CFRelease(app);
        }
        NSData *json = [NSJSONSerialization dataWithJSONObject:report options:0 error:nil];
        return [json writeToURL:output atomically:YES] ? 0 : 1;
    }
}
