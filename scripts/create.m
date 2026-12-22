// Share the existing signed-client lookup and AX primitives. No Join entry point.
#define main unused_join_entry
#include "join.m"
#undef main

static void probe(id node, NSMutableDictionary *row,int depth) {
    if(depth>28 || [row[@"count"] intValue]>=1600) {row[@"ambiguous"]=@YES;return;}
    row[@"count"]=@([row[@"count"] intValue]+1);
    NSString *role=attr(node,@"AXRole");
    if(!role || [@[@"AXWebArea",@"AXTextField",@"AXComboBox",@"AXTextArea"] containsObject:role]) return;
    BOOL button=[role isEqual:@"AXButton"];
    BOOL toggle=[role isEqual:@"AXCheckBox"] || [role isEqual:@"AXSwitch"];
    BOOL menu=[role isEqual:@"AXMenuItem"];
    BOOL text=[role isEqual:@"AXStaticText"] || [role isEqual:@"AXWindow"];
    if(button || toggle || menu || text) {
        NSArray *keys=text ? @[@"AXTitle",@"AXDescription",@"AXValue"] : @[@"AXTitle",@"AXDescription",@"AXHelp"];
        for(NSString *key in keys) {
            NSString *s=attr(node,key);
            if(![s isKindOfClass:NSString.class] || s.length>70) continue;
            if([@[@"快速会议",@"立即开会",@"发起快速会议",@"开始快速会议",@"立即会议"] containsObject:s]){
                row[@"label"]=@YES;
                if(button || menu) add(row,@"quick",node);
            }
            if([@[@"登录",@"请先登录",@"登录/注册"] containsObject:s]) row[@"login"]=@YES;
            if([@[@"离开会议",@"结束会议",@"离开",@"结束"] containsObject:s] && button) row[@"live"]=@YES;
            if([@[@"我是主持人",@"您是主持人",@"主持人（我）",@"主持人(我)",@"我（主持人）",@"我(主持人)"] containsObject:s])
                row[@"host"]=@YES;
            if(button && [@[@"解除静音",@"取消静音"] containsObject:s]) row[@"muted"]=@YES;
            if(button && [@[@"开启视频",@"打开视频",@"开启摄像头"] containsObject:s]) row[@"videoOff"]=@YES;
            if(text && matches(s,@"^会议号[：: ]+[0-9 -]+$")) {
                NSString *number=digits([s stringByReplacingOccurrencesOfString:@"^会议号[：: ]+" withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0,s.length)]);
                if(matches(number,@"^[0-9]{9,10}$")) add(row,@"number",number);
            }
            if((toggle || menu) && matches(s,@"麦克风|摄像头|开启视频|打开视频")) {
                row[@"option"]=@YES;
                if(!toggle || !matches(s,@"^(入会时?|开会时?|加入会议时?)?(自动)?(开启|打开|启用)(我的)?(麦克风|摄像头|视频)$")) continue;
                NSString *k=[s containsString:@"麦克风"] ? @"mic":@"camera";
                add(row,k,node);
                row[[k stringByAppendingString:@"Positive"]]=@YES;
            }
            if(menu && [s isEqual:@"开启视频"]) {
                id mark=attr(node,@"AXMenuItemMarkChar");
                if([mark isKindOfClass:NSString.class] && [mark length]==0) row[@"menuVideoOff"]=@YES;
                else row[@"unsafeVideo"]=@YES;
            }
            if([s containsString:@"个人会议号"]) row[@"personal"]=@YES;
        }
    }
    for(id child in attr(node,@"AXChildren")) probe(child,row,depth+1);
}
static NSArray *snapshot(id app) {
    NSMutableArray *rows=[NSMutableArray array];
    for(id win in attr(app,@"AXWindows")) {
        NSMutableDictionary *r=[@{@"win":win} mutableCopy];
        probe(win,r,0);
        [rows addObject:r];
    }
    for(NSString *key in @[@"AXMenuBar",@"AXExtrasMenuBar",@"AXFocusedUIElement"]) {
        id el=attr(app,key);
        if(!el) continue;
        NSMutableDictionary *r=[@{@"source":key} mutableCopy];
        probe(el,r,0);
        if(r[@"label"] || r[@"personal"] || r[@"option"]) [rows addObject:r];
    }
    // Only ask Tencent's own accessibility provider for the named control
    // under the pointer. No coordinate click or cursor movement is permitted.
    CGEventRef event=CGEventCreate(NULL);
    if(event) {
        CGPoint location=CGEventGetLocation(event);
        CFRelease(event);
        AXUIElementRef hit=NULL;
        if(AXUIElementCopyElementAtPosition((__bridge AXUIElementRef)app,location.x,location.y,&hit)==kAXErrorSuccess && hit) {
            id node=CFBridgingRelease(hit);
            pid_t expected=0,actual=0;
            AXUIElementGetPid((__bridge AXUIElementRef)app,&expected);
            for(int n=0;n<4 && node;n++,node=attr(node,@"AXParent")) {
                if(!expected || AXUIElementGetPid((__bridge AXUIElementRef)node,&actual)!=kAXErrorSuccess || expected!=actual) break;
                NSString *role=attr(node,@"AXRole");
                if(![@[@"AXButton",@"AXMenuItem"] containsObject:role ?: @""]) continue;
                NSMutableDictionary *r=[@{@"source":@"hover"} mutableCopy];
                probe(node,r,0);
                [rows addObject:r];
                break;
            }
        }
    }
    return rows;
}
static NSString *preflight(NSArray *rows, id *button) {
    NSDictionary *found=nil,*settings=nil;
    BOOL menuVideoOff=NO;
    for(NSDictionary *row in rows) {
        if(row[@"login"]) return @"login";
        if(row[@"live"] || row[@"host"]) return @"active";
        if(row[@"ambiguous"]) return @"ambiguous";
        if(row[@"unsafeVideo"]) return @"media";
        if(row[@"menuVideoOff"]) menuVideoOff=YES;
        if(row[@"win"] && row[@"mic"] && row[@"camera"]) {
            if(settings || !off(row,@"mic") || !off(row,@"camera") ||
               [row[@"mic"] isEqual:row[@"camera"]]) return @"media";
            settings=row;
        }
        if(!row[@"quick"]) continue;
        if(found && ![found[@"quick"] isEqual:row[@"quick"]]) return @"ambiguous";
        if(!found || row[@"win"]) found=row;
    }
    if(!found || ![attr(found[@"quick"],@"AXEnabled") boolValue] ||
        [attr(found[@"win"],@"AXMinimized") boolValue]) return @"entry";
    if(!settings || (settings!=found && !menuVideoOff)) return @"media";
    *button=found[@"quick"];
    return @"ready";
}
static NSString *bindingFor(id win) {
    pid_t pid=0;
    id index=attr(win,@"AXWindowNumber");
    if(![index isKindOfClass:NSNumber.class] || [index intValue]<=0 ||
       AXUIElementGetPid((__bridge AXUIElementRef)win,&pid)!=kAXErrorSuccess) return nil;
    return [NSString stringWithFormat:@"%d.%d",pid,[index intValue]];
}
static NSString *receipt(NSArray *rows, NSArray *before, NSString *binding) {
    NSDictionary *found=nil;
    for(NSDictionary *row in rows) {
        if(!row[@"live"]) continue;
        if(found || row[@"ambiguous"]) return @"unknown";
        found=row;
    }
    if(!found) return @"unknown";
    NSString *key=bindingFor(found[@"win"]);
    if(binding && ![key isEqual:binding]) return @"unknown";
    for(NSDictionary *old in before)
        if(old[@"win"] && [old[@"win"] isEqual:found[@"win"]]) return @"unknown";
    if(found[@"host"] && found[@"number"] && found[@"muted"] && found[@"videoOff"])
        return [@"created " stringByAppendingString:found[@"number"]];
    return key ? [@"observe " stringByAppendingString:key] : @"unknown";
}
static NSString *runCreate(id app, FILE *f,NSString *command) {
    if(matches(command,@"^read [0-9]+[.][0-9]+$"))
        return receipt(snapshot(app),nil,[command substringFromIndex:5]);
    if(![command isEqual:@"start"]) return @"unknown";
    id first=nil,second=nil;
    NSString *check=preflight(snapshot(app),&first);
    if(![check isEqual:@"ready"]) return check;
    fputs("ready\n",f);
    char reply[16];
    if(!fgets(reply,sizeof reply,f) || strcmp(reply,"commit\n")) return @"unknown";
    NSArray *before=snapshot(app);
    check=preflight(before,&second);
    if(![check isEqual:@"ready"]) return check;
    if(![first isEqual:second]) return @"ambiguous";
    if(!press(second)) return @"unknown";
    fputs("sent\n",f);
    NSString *binding=nil;
    for(int i=0;i<32;i++) {
        @autoreleasepool {
            usleep(750000);
            NSString *out=receipt(snapshot(app),before,binding);
            if([out hasPrefix:@"created "]) return out;
            if(!binding && [out hasPrefix:@"observe "]) {
                binding=[out substringFromIndex:8];
                fprintf(f,"%s\n",out.UTF8String);
            }
        }
    }
    return @"unknown";
}
int main(int argc,char **argv) {
    @autoreleasepool {
        if(argc!=2) return 1;
        alarm(65);
        NSString *arg=@(argv[1]);
        BOOL prompt=[arg isEqual:@"--request"];
        BOOL trusted=AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)@{(__bridge NSString*)kAXTrustedCheckOptionPrompt:@(prompt)});
        if(prompt) return 0;
        id app=trusted?target():nil;
        if([arg isEqual:@"--inspect"]) {
            printf("trusted=%d client=%d\n",trusted,app!=nil);
            NSArray *rows=app?snapshot(app):@[];
            id quick=nil;
            if(app) printf("check=%s\n",preflight(rows,&quick).UTF8String);
            for(NSDictionary *r in rows) {
                printf("area=%s menuVideoOff=%d ",[r[@"source"] ?: @"window" UTF8String],!!r[@"menuVideoOff"]);
                printf("nodes=%d quickLabel=%d quickButton=%d mediaOption=%d micOff=%d cameraOff=%d personalOption=%d ambiguous=%d live=%d host=%d codeReadable=%d\n",
                [r[@"count"] intValue],!!r[@"label"],!!r[@"quick"],!!r[@"option"],off(r,@"mic"),off(r,@"camera"),!!r[@"personal"],!!r[@"ambiguous"],!!r[@"live"],!!r[@"host"],!!r[@"number"]);
            }
            return 0;
        }
        if(![arg hasPrefix:@"/tmp/lxcreate-"] || ![arg hasSuffix:@"/ipc"]) return 1;
        struct sockaddr_un addr={.sun_family=AF_UNIX};
        if(strlcpy(addr.sun_path,argv[1],sizeof addr.sun_path)>=sizeof addr.sun_path) return 1;
        int fd=socket(AF_UNIX,SOCK_STREAM,0);
        if(connect(fd,(struct sockaddr*)&addr,sizeof addr)!=0) return 1;
        FILE *f=fdopen(fd,"r+");
        if(!f) return 1;
        setvbuf(f,NULL,_IONBF,0);
        char buf[64];
        if(!fgets(buf,sizeof buf,f)) return 1;
        NSString *cmd=[@(buf) stringByTrimmingCharactersInSet:NSCharacterSet.newlineCharacterSet];
        NSString *out=!trusted?@"permission":!app?@"client":runCreate(app,f,cmd);
        fprintf(f,"%s\n",out.UTF8String);
        fclose(f);
        return 0;
    }
}
