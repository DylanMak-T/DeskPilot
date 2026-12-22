// In-process dictionaries only. Replace every AX read, write and press at compile time.
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>
#import <Security/Security.h>
#include <unistd.h>
#include <sys/socket.h>

static NSString *scenario;
static NSMutableDictionary *fixture, *mic;
static int presses;
static AXError getFake(AXUIElementRef element, CFStringRef key, CFTypeRef *result) {
    NSDictionary *obj=(__bridge NSDictionary*)element;
    id value=obj[(__bridge NSString *)key];
    if(!value) return kAXErrorNoValue;
    *result=CFBridgingRetain(value);
    return kAXErrorSuccess;
}
static AXError setFake(AXUIElementRef element, CFStringRef key, CFTypeRef value) {
    NSMutableDictionary *obj=(__bridge NSMutableDictionary*)element;
    if([scenario isEqual:@"changed"]) mic[@"AXValue"]=@1;
    obj[(__bridge NSString*)key]=[scenario isEqual:@"readback"] ? @"111111111" : (__bridge id)value;
    return kAXErrorSuccess;
}
static NSDictionary *button(NSString *label) {
    return @{@"AXRole":@"AXButton",@"AXTitle":label,@"AXEnabled":@YES};
}
static AXError pressFake(AXUIElementRef element, CFStringRef action) {
    presses++;
    NSString *label=@"会议号：000 000 000";
    if([scenario isEqual:@"wrong-room"]) label=@"会议号：111 111 111";
    if([scenario isEqual:@"expired"]) label=@"会议已结束";
    if([scenario isEqual:@"waiting"]) label=@"正在等候室";
    if([scenario isEqual:@"password"]) label=@"请输入会议密码";
    NSArray *controls=@[button(@"离开会议"),button(@"解除静音"),
        button([scenario isEqual:@"video-on"]?@"关闭视频":@"开启视频"),
        @{@"AXRole":@"AXStaticText",@"AXValue":label}];
    fixture[@"AXWindows"]=@[@{@"AXRole":@"AXWindow",@"AXChildren":controls}];
    return kAXErrorSuccess;
}
#define main helper_main
#define AXUIElementCopyAttributeValue getFake
#define AXUIElementSetAttributeValue setFake
#define AXUIElementPerformAction pressFake
#define usleep(delay) ((void)0)
#include "join.m"
#undef main

static BOOL runCase(NSString *name,NSString *expected,int count) {
    scenario=name;
    presses=0;
    mic=[@{@"AXRole":@"AXCheckBox",@"AXTitle":@"入会开启麦克风",@"AXValue":@0} mutableCopy];
    NSMutableDictionary *camera=[@{@"AXRole":@"AXCheckBox",@"AXTitle":@"开启摄像头",@"AXValue":@0} mutableCopy];
    NSMutableDictionary *field=[@{@"AXRole":@"AXTextField",@"AXPlaceholderValue":@"请输入会议号",@"AXValue":@""} mutableCopy];
    NSMutableArray *children=[@[mic,camera,field,button(@"加入会议")] mutableCopy];
    if([name isEqual:@"mic-on"]) mic[@"AXValue"]=@1;
    if([name isEqual:@"camera-on"]) camera[@"AXValue"]=@1;
    if([name isEqual:@"unreadable"]) [mic removeObjectForKey:@"AXValue"];
    if([name isEqual:@"inverted"]) mic[@"AXTitle"]=@"关闭麦克风";
    if([name isEqual:@"duplicate"]) [children addObject:button(@"加入")];
    if([name isEqual:@"existing"]) field[@"AXValue"]=@"111111111";
    fixture=[@{@"AXWindows":@[@{@"AXRole":@"AXWindow",@"AXChildren":children}]} mutableCopy];
    int sockets[2];
    if(socketpair(AF_UNIX,SOCK_STREAM,0,sockets)) return NO;
    FILE *f=fdopen(sockets[0],"r+");
    setvbuf(f,NULL,_IONBF,0);
    const char *answer=[name isEqual:@"stop"]?"stop\n":"commit\n";
    write(sockets[1],answer,strlen(answer));
    NSString *code=prepare(fixture,@"000000000",f);
    fclose(f);
    char output[4096]={0};
    ssize_t n=read(sockets[1],output,sizeof output-1);
    close(sockets[1]);
    BOOL ok=[code isEqual:expected] && count==presses;
    if([name isEqual:@"waiting"] || [name isEqual:@"password"])
        ok=ok && n>0 && strstr(output,name.UTF8String)!=NULL;
    printf("%s %s\n",name.UTF8String,ok?"PASS":"FAIL");
    return ok;
}
int main(void) {
    @autoreleasepool {
        BOOL ok=YES;
        for(NSString *s in @[@"mic-on",@"camera-on",@"unreadable",@"inverted",@"changed"])
            ok &= runCase(s,@"media",0);
        ok &= runCase(@"existing",@"field",0);
        ok &= runCase(@"readback",@"field",0);
        ok &= runCase(@"duplicate",@"form",0);
        ok &= runCase(@"stop",@"stop",0);
        ok &= runCase(@"expired",@"invalid",1);
        for(NSString *s in @[@"wrong-room",@"waiting",@"password",@"video-on"])
            ok &= runCase(s,@"unknown",1);
        ok &= runCase(@"matched",@"joined",1);
        return ok?0:1;
    }
}
