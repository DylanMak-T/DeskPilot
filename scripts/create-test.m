// Run the native checks on dictionaries. No real input, screen, app or event.
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>
#import <Security/Security.h>
static AXError fakeValue(AXUIElementRef element,CFStringRef key,CFTypeRef *out) {
    NSDictionary *node=(__bridge NSDictionary*)element;
    id value=node[(__bridge NSString*)key];
    if(!value) return kAXErrorNoValue;
    *out=CFBridgingRetain(value);
    return kAXErrorSuccess;
}
static AXError fakePid(AXUIElementRef el,pid_t *pid) { *pid=23; return kAXErrorSuccess; }
#define AXUIElementCopyAttributeValue fakeValue
#define AXUIElementGetPid fakePid
#define AXUIElementPerformAction(a,b) kAXErrorFailure
#define AXUIElementSetAttributeValue(a,b,c) kAXErrorFailure
#include "create.m"
#undef main
static int failed=0;
static void check(NSString *name,NSString *code,NSString *expected) {
    BOOL ok=[code isEqual:expected];
    printf("%s %s\n",name.UTF8String,ok?"PASS":"FAIL");
    if(!ok) failed++;
}
int main(void) {
    @autoreleasepool {
        NSMutableDictionary *mic=[@{@"AXRole":@"AXCheckBox",@"AXTitle":@"开启麦克风",@"AXValue":@0} mutableCopy];
        NSMutableDictionary *cam=[@{@"AXRole":@"AXCheckBox",@"AXTitle":@"开启视频",@"AXValue":@0} mutableCopy];
        NSMutableDictionary *quick=[@{@"AXRole":@"AXButton",@"AXTitle":@"快速会议",@"AXEnabled":@YES} mutableCopy];
        NSDictionary *win=@{@"AXRole":@"AXWindow",@"AXChildren":@[mic,cam,quick]};
        NSMutableDictionary *row=[@{@"win":win} mutableCopy];
        probe(win,row,0);
        id chosen=nil;
        check(@"safe",preflight(@[row],&chosen),@"ready");
        mic[@"AXValue"]=@1;
        check(@"mic",preflight(@[row],&chosen),@"media");
        mic[@"AXValue"]=@0;
        [cam removeObjectForKey:@"AXValue"];
        check(@"camera",preflight(@[row],&chosen),@"media");
        cam[@"AXValue"]=@0;
        quick[@"AXEnabled"]=@NO;
        check(@"disabled",preflight(@[row],&chosen),@"entry");
        quick[@"AXEnabled"]=@YES;
        check(@"no-target",preflight(@[],&chosen),@"entry");
        check(@"existing",preflight(@[row,@{@"live":@YES}],&chosen),@"active");
        check(@"multiple",preflight(@[row,@{@"quick":@{@"AXTitle":@"立即开会"}}],&chosen),@"ambiguous");
        check(@"override",preflight(@[row,@{@"unsafeVideo":@YES}],&chosen),@"media");
        NSDictionary *room=@{@"AXWindowNumber":@51};
        NSMutableDictionary *live=[@{@"win":room,@"live":@YES,@"host":@YES,@"muted":@YES,@"videoOff":@YES,@"number":@"000000000"} mutableCopy];
        check(@"new",receipt(@[live],@[row],nil),@"created 000000000");
        check(@"unrelated",receipt(@[live],nil,@"23.50"),@"unknown");
        check(@"old",receipt(@[live],@[live],nil),@"unknown");
        check(@"two",receipt(@[live,live],nil,nil),@"unknown");
        for(NSString *key in @[@"host",@"muted",@"videoOff",@"number"]) {
            NSMutableDictionary *partial=[live mutableCopy];
            [partial removeObjectForKey:key];
            check(key,receipt(@[partial],nil,nil),@"observe 23.51");
        }
        return failed?1:0;
    }
}
