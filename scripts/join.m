// All inputs and final permission to press arrive over a short-lived local socket.
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>
#import <Security/Security.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static id attr(id node, NSString *key) {
    if (!node) return nil;
    CFTypeRef v = NULL;
    AXError e = AXUIElementCopyAttributeValue((__bridge AXUIElementRef)node,
                                             (__bridge CFStringRef)key, &v);
    return e == kAXErrorSuccess ? CFBridgingRelease(v) : nil;
}
static BOOL press(id node) {
    return [attr(node,@"AXEnabled") boolValue] &&
        AXUIElementPerformAction((__bridge AXUIElementRef)node,kAXPressAction)==kAXErrorSuccess;
}
static id target(void) {
    NSArray *apps=[NSRunningApplication runningApplicationsWithBundleIdentifier:@"com.tencent.meeting"];
    NSRunningApplication *t=apps.firstObject;
    if (apps.count!=1 || ![t.bundleURL.path isEqual:@"/Applications/TencentMeeting.app"]) return nil;
    SecCodeRef code=NULL;
    SecRequirementRef req=NULL;
    NSDictionary *spec=@{(__bridge id)kSecGuestAttributePid:@(t.processIdentifier)};
    BOOL ok=SecCodeCopyGuestWithAttributes(NULL,(__bridge CFDictionaryRef)spec,0,&code)==0 &&
        SecRequirementCreateWithString(CFSTR("anchor apple generic and identifier \"com.tencent.meeting\" and certificate leaf[subject.OU] = \"88L2Q4487U\""),0,&req)==0 &&
        SecCodeCheckValidity(code,0,req)==0;
    if(code) CFRelease(code);
    if(req) CFRelease(req);
    if(!ok) return nil;
    AXUIElementRef app=AXUIElementCreateApplication(t.processIdentifier);
    AXUIElementSetMessagingTimeout(app,0.6);
    return CFBridgingRelease(app);
}
static NSString *digits(NSString *s) {
    if (![s isKindOfClass:NSString.class]) return @"";
    return [[s stringByReplacingOccurrencesOfString:@" " withString:@""]
            stringByReplacingOccurrencesOfString:@"-" withString:@""];
}
static BOOL matches(NSString *s, NSString *pattern) {
    return s && [s rangeOfString:pattern options:NSRegularExpressionSearch].location!=NSNotFound;
}
static void add(NSMutableDictionary *w, NSString *key, id node) {
    if(w[key] && ![w[key] isEqual:node]) w[@"ambiguous"]=@YES;
    w[key]=node;
}
static void scan(id el,NSMutableDictionary *w,int depth,NSString *number) {
    if(depth>32 || [w[@"count"] intValue]>1800) {w[@"ambiguous"]=@YES;return;}
    w[@"count"]=@([w[@"count"] intValue]+1);
    NSString *role=attr(el,@"AXRole");
    if(!role || [role isEqual:@"AXWebArea"] || [role isEqual:@"AXTextArea"]) return;
    BOOL field=[role isEqual:@"AXTextField"] || [role isEqual:@"AXComboBox"];
    BOOL button=[role isEqual:@"AXButton"];
    BOOL toggle=[role isEqual:@"AXCheckBox"] || [role isEqual:@"AXSwitch"];
    BOOL text=[role isEqual:@"AXStaticText"] || [role isEqual:@"AXWindow"];
    if(field) w[@"fields"]=@([w[@"fields"] intValue]+1);
    if(field || button || toggle || text) {
        NSArray *keys=field ? @[@"AXPlaceholderValue",@"AXDescription",@"AXHelp",@"AXIdentifier"] :
          (text ? @[@"AXTitle",@"AXValue",@"AXDescription"] : @[@"AXTitle",@"AXDescription",@"AXHelp",@"AXIdentifier"]);
        for(NSString *key in keys) {
            NSString *s=attr(el,key);
            if(![s isKindOfClass:NSString.class] || s.length>100) continue;
            if(field && matches(s,@"会议号|会议 ID|Meeting ID")) add(w,@"field",el);
            if(button && ([@[@"加入会议",@"加入",@"Join Meeting",@"Join"] containsObject:s])) add(w,@"join",el);
            if(toggle) {
                for(NSString *device in @[@"麦克风",@"摄像头"]) {
                    if(![s containsString:device]) continue;
                    NSString *k=[device isEqual:@"麦克风"] ? @"mic" : @"camera";
                    add(w,k,el);
                    if(matches(s,@"^(入会时?|加入会议时?)?(自动)?(打开|开启|启用)(我的)?(麦克风|摄像头)$"))
                        w[[k stringByAppendingString:@"Positive"]]=@YES;
                }
            }
            if(field) continue;
            if([@[@"登录",@"登录/注册",@"请先登录"] containsObject:s]) w[@"login"]=@YES;
            if(matches(s,@"输入会议密码|输入入会密码|请输入密码|会议密码错误")) w[@"password"]=@YES;
            if(matches(s,@"会议不存在|会议已结束|会议号不存在|会议号有误|会议已过期")) w[@"invalid"]=@YES;
            if(matches(s,@"等候主持人|等待主持人|您正在等候室|正在等候室")) w[@"waiting"]=@YES;
            if(button && [@[@"离开会议",@"结束会议",@"离开",@"结束"] containsObject:s]) w[@"leave"]=@YES;
            if(button && [@[@"解除静音",@"取消静音"] containsObject:s]) w[@"muted"]=@YES;
            if(button && [@[@"开启视频",@"打开视频",@"开启摄像头"] containsObject:s]) w[@"videoOff"]=@YES;
            if(number && text && matches(s,@"^会议号[：: ]+[0-9 -]+$")) {
                NSString *value=[s stringByReplacingOccurrencesOfString:@"^会议号[：: ]+" withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0,s.length)];
                if([digits(value) isEqual:number]) w[@"matched"]=@YES;
                else w[@"mismatch"]=@YES;
            }
        }
    }
    if(!field) for(id child in attr(el,@"AXChildren")) scan(child,w,depth+1,number);
}
static BOOL off(NSDictionary *w,NSString *k) {
    id v=attr(w[k],@"AXValue");
    return w[[k stringByAppendingString:@"Positive"]] && [v isKindOfClass:NSNumber.class] && [v isEqual:@0];
}
static NSArray *windows(id app,NSString *number) {
    NSMutableArray *rows=[NSMutableArray array];
    for(id win in attr(app,@"AXWindows")) {
        if([attr(win,@"AXMinimized") boolValue]) continue;
        NSMutableDictionary *w=[NSMutableDictionary dictionary];
        scan(win,w,0,number);
        [rows addObject:w];
    }
    return rows;
}
static NSDictionary *form(id app) {
    NSDictionary *found=nil;
    for(NSDictionary *w in windows(app,nil)) {
        if(w[@"leave"] || w[@"password"] || w[@"waiting"] || w[@"login"]) return nil;
        if(!w[@"join"] || !w[@"field"] || !w[@"mic"] || !w[@"camera"]) continue;
        if(found || w[@"ambiguous"]) return nil;
        found=w;
    }
    return found;
}
static NSString *prepare(id app,NSString *number,FILE *f) {
    NSDictionary *w=form(app);
    if(!w) {
        for(NSDictionary *row in windows(app,nil))
            if(row[@"login"]) return @"login";
        return @"form";
    }
    if(!off(w,@"mic") || !off(w,@"camera")) return @"media";
    id field=w[@"field"];
    NSString *before=attr(field,@"AXValue");
    if(![before isKindOfClass:NSString.class] || (before.length && ![digits(before) isEqual:number])) return @"field";
    if(!before.length && AXUIElementSetAttributeValue((__bridge AXUIElementRef)field,kAXValueAttribute,(__bridge CFStringRef)number)!=kAXErrorSuccess) return @"field";
    usleep(400000);
    fputs("ready\n",f); fflush(f);
    char line[16];
    if(!fgets(line,sizeof line,f) || strcmp(line,"commit\n")) return @"stop";
    NSDictionary *last=form(app);
    if(!last || ![last[@"join"] isEqual:w[@"join"]] || ![last[@"field"] isEqual:field] ||
        ![digits(attr(field,@"AXValue")) isEqual:number]) return @"field";
    if(!off(last,@"mic") || !off(last,@"camera")) return @"media";
    if(!press(last[@"join"])) return @"unknown";
    fputs("sent\n",f); fflush(f);
    for(int n=0;n<90;n++) {
        @autoreleasepool {
            usleep(650000);
            BOOL joined=NO,waiting=NO,password=NO;
            for(NSDictionary *row in windows(app,number)) {
                if(row[@"invalid"]) return @"invalid";
                if(row[@"mismatch"] && row[@"leave"]) return @"unknown";
                if(row[@"waiting"]) waiting=YES;
                if(row[@"password"]) password=YES;
                if(row[@"leave"] && row[@"matched"] && row[@"muted"] && row[@"videoOff"] && !row[@"ambiguous"]) joined=YES;
            }
            if(password || waiting) {
                fputs(password?"password\n":"waiting\n",f); fflush(f);
            } else if(joined) return @"joined";
        }
    }
    return @"unknown";
}
int main(int argc,char **argv) {
    @autoreleasepool {
        if(argc!=2) return 1;
        alarm(100);
        NSString *arg=@(argv[1]);
        BOOL prompt=[arg isEqual:@"--request"];
        BOOL trusted=AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)@{(__bridge NSString*)kAXTrustedCheckOptionPrompt:@(prompt)});
        if(prompt) return 0;
        id app=trusted ? target() : nil;
        if([arg isEqual:@"--inspect"]) {
            printf("trusted=%d client=%d\n",trusted,app!=nil);
            if(app) for(NSDictionary *w in windows(app,nil)) {
                printf("fields=%d numberField=%d join=%d mic=%d camera=%d micLabel=%d cameraLabel=%d micOff=%d cameraOff=%d ambiguous=%d\n",
                    [w[@"fields"] intValue],!!w[@"field"],!!w[@"join"],!!w[@"mic"],!!w[@"camera"],!!w[@"micPositive"],!!w[@"cameraPositive"],off(w,@"mic"),off(w,@"camera"),!!w[@"ambiguous"]);
            }
            return 0;
        }
        if(![arg hasPrefix:@"/tmp/lxjoin-"] || ![arg hasSuffix:@"/ipc"]) return 1;
        struct sockaddr_un addr={.sun_family=AF_UNIX};
        if(strlcpy(addr.sun_path,argv[1],sizeof addr.sun_path)>=sizeof addr.sun_path) return 1;
        int fd=socket(AF_UNIX,SOCK_STREAM,0);
        if(connect(fd,(struct sockaddr*)&addr,sizeof addr)!=0) return 1;
        FILE *f=fdopen(fd,"r+");
        if(!f) return 1;
        setvbuf(f,NULL,_IONBF,0);
        char buf[16];
        if(!fgets(buf,sizeof buf,f)) return 1;
        NSString *number=[@(buf) stringByTrimmingCharactersInSet:NSCharacterSet.newlineCharacterSet];
        if(!matches(number,@"^[0-9]{9,10}$")) return 1;
        NSString *status=!trusted?@"permission":!app?@"client":prepare(app,number,f);
        fprintf(f,"%s\n",status.UTF8String);
        fclose(f);
        return 0;
    }
}
