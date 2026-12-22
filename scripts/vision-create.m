// Mac only. No display capture, clipboard, microphone or file-backed frames.
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <Vision/Vision.h>
#import <CoreImage/CoreImage.h>
#import <libproc.h>
#define main unused_join_main
#include "join.m"
#undef main

static pid_t pid;
static BOOL diagnostic;
static BOOL identity(void) {
    id app=target();
    pid_t p=0;
    if(!app || AXUIElementGetPid((__bridge AXUIElementRef)app,&p)!=kAXErrorSuccess || p<1) return NO;
    if(pid==0) pid=p;
    return p==pid;
}
static NSArray *visible(void) {
    if(!identity()) return nil;
    dispatch_semaphore_t sem=dispatch_semaphore_create(0);
    __block NSArray *list=nil;
    [SCShareableContent getShareableContentExcludingDesktopWindows:YES onScreenWindowsOnly:YES
        completionHandler:^(SCShareableContent *content,NSError *err){
            if(content && !err) {
                NSMutableArray *found=[NSMutableArray array];
                for(SCWindow *w in content.windows) {
                    if(w.owningApplication.processID!=pid ||
                        ![w.owningApplication.bundleIdentifier isEqual:@"com.tencent.meeting"]) continue;
                    if(w.isOnScreen && w.frame.size.width>166 && w.frame.size.height>64 &&
                       w.frame.size.width<5500 && w.frame.size.height<3400)
                        [found addObject:w];
                }
                list=found;
            }
            dispatch_semaphore_signal(sem);
        }];
    if(dispatch_semaphore_wait(sem,dispatch_time(DISPATCH_TIME_NOW,4*NSEC_PER_SEC))) return nil;
    return list;
}
static CIImage *frame(SCWindow *w) {
    if(!identity() || w.owningApplication.processID!=pid || !w.isOnScreen) return nil;
    __block SCContentFilter *filter=nil;
    dispatch_sync(dispatch_get_main_queue(), ^{
        filter=[[SCContentFilter alloc] initWithDesktopIndependentWindow:w];
    });
    if(!filter) return nil;
    SCStreamConfiguration *c=[SCStreamConfiguration new];
    c.capturesAudio=c.captureMicrophone=c.showsCursor=c.includeChildWindows=NO;
    c.ignoreShadowsSingleWindow=YES;
    c.width=round(filter.contentRect.size.width*filter.pointPixelScale);
    c.height=round(filter.contentRect.size.height*filter.pointPixelScale);
    if(!c.width || !c.height || c.width>8192 || c.height>5200) return nil;
    __block CIImage *image=nil;
    dispatch_semaphore_t sem=dispatch_semaphore_create(0);
    [SCScreenshotManager captureImageWithFilter:filter configuration:c completionHandler:^(CGImageRef ref,NSError *error){
        if(ref && !error) image=[CIImage imageWithCGImage:ref];
        dispatch_semaphore_signal(sem);
    }];
    if(dispatch_semaphore_wait(sem,dispatch_time(DISPATCH_TIME_NOW,4*NSEC_PER_SEC))) return nil;
    return image;
}
static NSArray *lines(CIImage *im) {
    if(!im) return nil;
    VNRecognizeTextRequest *req=[VNRecognizeTextRequest new];
    req.recognitionLanguages=@[@"zh-Hans",@"en-US"];
    req.usesLanguageCorrection=NO;
    req.recognitionLevel=VNRequestTextRecognitionLevelAccurate;
    VNImageRequestHandler *handler=[[VNImageRequestHandler alloc]initWithCIImage:im options:@{}];
    if(![handler performRequests:@[req] error:nil]) return nil;
    return req.results;
}
static NSString *compact(NSString *text) {
    return [[text componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] componentsJoinedByString:@""];
}
static BOOL quickText(CIImage *im,VNRecognizedText *t,CGRect *rect) {
    NSString *s=compact(t.string);
    if([s isEqual:@"快速会议"] && t.confidence>=0.5) return YES;
    if(![s hasPrefix:@"快速会议"] || s.length>5) return NO;
    if(s.length==5 && [t.string hasPrefix:@"快速会议"] && [@"⌄﹀▼▽∨▾～~" containsString:[s substringFromIndex:4]]) {
        VNRectangleObservation *box=[t boundingBoxForRange:NSMakeRange(0,4) error:nil];
        if(box) *rect=box.boundingBox;
    }
    CGRect bounds=im.extent;
    CGRect area=VNImageRectForNormalizedRect(*rect,bounds.size.width,bounds.size.height);
    area=CGRectIntersection(CGRectInset(area,-3,-10),bounds);
    if(CGRectIsEmpty(area) || area.size.width>512 || area.size.height>190) return NO;
    CIImage *crop=[[im imageByCroppingToRect:area] imageByApplyingTransform:CGAffineTransformMakeTranslation(-area.origin.x,-area.origin.y)];
    for(int scale=1;scale<=4;scale*=2)
        for(VNRecognizedTextObservation *obs in lines([crop imageByApplyingTransform:CGAffineTransformMakeScale(scale,scale)])) {
            VNRecognizedText *word=[obs topCandidates:1].firstObject;
            if(word.confidence>=0.5 && [compact(word.string) isEqual:@"快速会议"]) return YES;
        }
    return NO;
}
// Identify the colored button above the text rather than assuming a fixed offset.
static CGPoint icon(CIImage *im, CGRect label,CGRect win) {
    CGRect b=im.extent;
    CGFloat ratio=b.size.width/win.size.width;
    CGRect t=VNImageRectForNormalizedRect(label,b.size.width,b.size.height);
    CGFloat width=t.size.width;
    CGRect area=CGRectIntegral(CGRectIntersection(b,CGRectMake(CGRectGetMidX(t)-0.58*width,
        CGRectGetMaxY(t)+2*ratio,width*1.16,width*1.42)));
    int w=area.size.width,h=area.size.height;
    if(w<12 || h<10 || w>620 || h>800) return CGPointZero;
    unsigned char *data=calloc(w*h,4);
    if(!data) return CGPointZero;
    CGColorSpaceRef rgb=CGColorSpaceCreateDeviceRGB();
    CIContext *ctx=[CIContext contextWithOptions:@{kCIContextCacheIntermediates:@NO}];
    [ctx render:im toBitmap:data rowBytes:w*4 bounds:area format:kCIFormatRGBA8 colorSpace:rgb];
    CGColorSpaceRelease(rgb);
    int left=w,right=0,low=h,high=0,total=0;
    for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
        unsigned char *p=data+4*(y*w+x);
        if((p[2]>168 && p[2]>p[0]+53 && p[2]>p[1]+15) ||
           (p[0]>190 && p[0]>p[2]+90 && p[1]>64 && p[1]<208)) {
            left=MIN(left,x);right=MAX(right,x);low=MIN(low,y);high=MAX(high,y);total++;
        }
    }
    free(data);
    double dx=right-left+1,dy=high-low+1;
    if(dx<width*.36 || dx>width*1.14 || dy<width*.36 || dy>width*1.18 ||
       dx/dy<.75 || dx/dy>1.35 || total<dx*dy*.27 || fabs((left+right)*.5-w*.5)>width*.22) return CGPointZero;
    return CGPointMake(win.origin.x+(area.origin.x+(left+right)*.5)/ratio,
        win.origin.y+win.size.height-(area.origin.y+(low+high)*.5)*win.size.height/b.size.height);
}
static BOOL clearPoint(SCWindow *w,CGPoint p) {
    if(!CGRectContainsPoint(w.frame,p)) return NO;
    // WindowServer also lists non-interactive full-screen Dock layers.
    // Ask AppKit which window would actually receive the event at this point.
    __block NSInteger recipient=0;
    dispatch_sync(dispatch_get_main_queue(), ^{
        NSScreen *primary=NSScreen.screens.firstObject;
        if(primary) {
            NSPoint cocoa=NSMakePoint(p.x,NSMaxY(primary.frame)-p.y);
            recipient=[NSWindow windowNumberAtPoint:cocoa belowWindowWithWindowNumber:0];
        }
    });
    if(recipient!=w.windowID) return NO;
    NSArray *info=CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionIncludingWindow,w.windowID));
    for(NSDictionary *row in info) {
        CGRect bounds;
        if(!CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)row[(id)kCGWindowBounds],&bounds)) continue;
        return [row[(id)kCGWindowNumber] unsignedIntValue]==w.windowID &&
            [row[(id)kCGWindowOwnerPID] intValue]==pid &&
            [row[(id)kCGWindowIsOnscreen] boolValue] &&
            [row[(id)kCGWindowAlpha] doubleValue]>.95 && CGRectEqualToRect(bounds,w.frame);
    }
    return NO;
}
static NSString *home(NSArray *list,SCWindow **chosen,CGPoint *point) {
    if(!list || !list.count || list.count>6) return @"entry";
    SCWindow *found=nil;
    for(SCWindow *w in list) {
        if(w.windowLayer!=0 || w.frame.size.height<190) continue;
        CIImage *im=frame(w);
        NSArray *obs=lines(im);
        if(!obs) return @"capture";
        for(int pass=0;pass<3;pass++) {
            if(pass) {
                if(im.extent.size.width>4000 || im.extent.size.height>3000) break;
                CGFloat factor=pass==1?1.5:4.0/3.0;
                im=[im imageByApplyingTransform:CGAffineTransformMakeScale(factor,factor)];
                obs=lines(im);
                if(!obs) return @"capture";
            }
            CGRect j=CGRectZero,q=CGRectZero;
            int nj=0,nq=0,prefix=0;
            BOOL sharingEntry=NO;
            for(VNRecognizedTextObservation *o in obs) {
                VNRecognizedText *v=[o topCandidates:1].firstObject;
                if(!v) continue;
                NSString *s=compact(v.string);
                if([@[@"结束会议",@"离开会议",@"解除静音",@"停止共享",@"管理成员",@"离开",@"结束",@"返回会议",@"回到会议",@"正在开会"] containsObject:s]) return @"active";
                if([s isEqual:@"共享屏幕"]) sharingEntry=YES;
                if([s isEqual:@"加入会议"] && v.confidence>=.5) {nj++;j=o.boundingBox;}
                if([s hasPrefix:@"快速会议"]) {
                    prefix++;
                    CGRect rect=o.boundingBox;
                    if(quickText(im,v,&rect)) {nq++;q=rect;}
                }
            }
            if(diagnostic) printf("join=%d quick=%d candidate=%d\n",nj,nq,prefix);
            // The home screen also includes a sharing shortcut.
            if(sharingEntry && !nj && !prefix) return @"active";
            if(nj>1 || prefix>1) return @"ambiguous";
            if(nj!=1 || nq!=1 || prefix!=1 || CGRectGetMinX(q)<=CGRectGetMaxX(j) ||
               fabs(CGRectGetMidY(q)-CGRectGetMidY(j))>j.size.height*.65 ||
               q.size.width<j.size.width*.72 || q.size.width>j.size.width*1.45 ||
               q.origin.y<.35 || q.size.width*w.frame.size.width<28) continue;
            if(found) return @"ambiguous";
            *point=icon(im,q,w.frame);
            if(diagnostic) printf("icon=%d\n",!CGPointEqualToPoint(*point,CGPointZero));
            if(CGPointEqualToPoint(*point,CGPointZero)) {
                if(pass==2) return @"icon";
                continue;
            }
            found=w;
            break;
        }
    }
    if(!found) return @"entry";
    *chosen=found;
    if(!clearPoint(found,*point)) return @"covered";
    return @"ready";
}
static NSString *keyFor(SCWindow *w) {
    return [NSString stringWithFormat:@"%d.%u",pid,w.windowID];
}
static NSString *readRoom(NSArray *before,NSString **binding,FILE *f,BOOL inspectOnly) {
    NSArray *now=visible();
    if(!now || now.count>10) return @"unknown";
    NSMutableSet *numbers=[NSMutableSet set];
    BOOL host=NO,live=NO,muted=NO,videoOff=NO,bound=NO,unsafe=NO;
    BOOL hostLabel=NO,codeLabel=NO,codeShape=NO,mediaLabel=NO;
    SCWindow *room=nil;
    for(SCWindow *w in now) {
        if([before containsObject:@(w.windowID)]) continue;
        if(*binding && [keyFor(w) isEqual:*binding]) bound=YES;
        CIImage *picture=frame(w);
        if(!picture) continue;
        NSArray *obs=lines(picture);
        if(picture.extent.size.width<2300 && picture.extent.size.height<1800) {
            NSArray *extra=lines([picture imageByApplyingTransform:CGAffineTransformMakeScale(1.5,1.5)]);
            if(extra) obs=[obs arrayByAddingObjectsFromArray:extra];
        }
        BOOL inRoom=NO,localHost=NO,localMute=NO,localOff=NO;
        NSMutableSet *localCodes=[NSMutableSet set];
        for(VNRecognizedTextObservation *o in obs) {
            VNRecognizedText *v=[o topCandidates:1].firstObject;
            if(!v || v.confidence<.5) continue;
            NSString *s=compact(v.string);
            hostLabel|=[s containsString:@"主持人"];
            codeLabel|=[s containsString:@"会议号"];
            codeShape|=matches(digits(s),@"^[0-9]{9,10}$");
            mediaLabel|=matches(s,@"静音|音频|麦克风|视频|摄像头");
            if([@[@"结束会议",@"离开会议",@"离开",@"结束",@"管理成员",@"停止共享"] containsObject:s]) inRoom=YES;
            if(matches(s,@"^管理成员[（(]?[0-9]+[）)]?$")) inRoom=YES;
            if(matches(s,@"^(.*[（(]我[）)][、,，/|·-]?主持人|.*[（(]主持人[）)][、,，/|·-]?我|主持人[：:]我)$")) localHost=YES;
            if(matches(s,@"^(我是主持人|您是主持人|主持人[（(]我[）)]|我[（(]主持人[）)]|.*[（(]我[、,，/|]?主持人[）)]|.*[（(]主持人[、,，/|]?我[）)])$")) localHost=YES;
            if([@[@"解除静音",@"取消静音",@"开启麦克风",@"打开麦克风",@"加入音频",@"连接音频",@"选择音频"] containsObject:s]) localMute=YES;
            if(matches(s,@"^(开启视频|开启摄像头|打开视频)[⌄﹀▼▽∨▾～~]?$")) localOff=YES;
            if(matches(s,@"^(解除静音|取消静音|开启麦克风|打开麦克风)[⌄﹀▼▽∨▾～~]?$")) localMute=YES;
            if([@[@"关闭视频",@"关闭摄像头",@"关闭麦克风"] containsObject:s]) unsafe=YES;
            if(matches(s,@"^(腾讯会议)?会议号[：:]?[0-9-]+$")) {
                NSString *value=[s stringByReplacingOccurrencesOfString:@"^(腾讯会议)?会议号[：:]?" withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0,s.length)];
                if(matches(digits(value),@"^[0-9]{9,10}$")) [localCodes addObject:digits(value)];
            }
            if(matches(s,@"^会议号[：:]?$")) {
                for(VNRecognizedTextObservation *near in obs) {
                    VNRecognizedText *t=[near topCandidates:1].firstObject;
                    NSString *value=digits(compact(t.string));
                    if(t.confidence>=.65 && matches(value,@"^[0-9]{9,10}$") &&
                       near.boundingBox.origin.x>=CGRectGetMaxX(o.boundingBox)-.01 &&
                       fabs(CGRectGetMidY(near.boundingBox)-CGRectGetMidY(o.boundingBox))<o.boundingBox.size.height*.6)
                        [localCodes addObject:value];
                }
            }
        }
        if((inRoom || (localMute && localOff)) && w.windowLayer==0 && w.frame.size.width>310) {
            if(room && room.windowID!=w.windowID) return @"unknown";
            room=w;live=YES;muted=localMute;videoOff=localOff;
        }
        if(inRoom || (localHost && localMute && localOff) || (w.frame.size.width<620 && w.frame.size.height<800)) {
            host|=localHost;
            [numbers unionSet:localCodes];
        }
    }
    if(diagnostic) printf("hostLabel=%d codeLabel=%d numberShape=%d mediaLabel=%d unsafe=%d\n",hostLabel,codeLabel,codeShape,mediaLabel,unsafe);
    if(diagnostic) printf("live=%d host=%d mic=%d camera=%d codeCount=%lu\n",live,host,muted,videoOff,(unsigned long)numbers.count);
    if(!room || unsafe) return @"unknown";
    if(*binding && (!bound || ![*binding isEqual:keyFor(room)])) return @"unknown";
    if(!*binding && !inspectOnly) {
        *binding=keyFor(room);
        fprintf(f,"observe %s\n",(*binding).UTF8String);
    }
    if(!inspectOnly && live && host && muted && videoOff && numbers.count==1)
        return [@"created " stringByAppendingString:numbers.anyObject];
    return @"unknown";
}
static BOOL noMouseInput(void) {
    CGEventSourceStateID state=kCGEventSourceStateCombinedSessionState;
    CGEventFlags flags=CGEventSourceFlagsState(state);
    return !(flags & (kCGEventFlagMaskCommand|kCGEventFlagMaskShift|kCGEventFlagMaskControl|kCGEventFlagMaskAlternate)) &&
        !CGEventSourceButtonState(state,kCGMouseButtonLeft) &&
        !CGEventSourceButtonState(state,kCGMouseButtonRight) &&
        !CGEventSourceButtonState(state,kCGMouseButtonCenter);
}
static BOOL stillOnTarget(SCWindow *w,CGPoint q) {
    if(!noMouseInput() || NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier!=pid ||
        !clearPoint(w,q)) return NO;
    CGEventRef event=CGEventCreate(NULL);
    if(!event) return NO;
    CGPoint cursor=CGEventGetLocation(event);
    CFRelease(event);
    return hypot(cursor.x-q.x,cursor.y-q.y)<=1.5;
}
static BOOL singleClick(SCWindow *w,CGPoint q) {
    if(!noMouseInput() || !identity() || !clearPoint(w,q) ||
        NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier!=pid) return NO;
    CGEventRef move=CGEventCreateMouseEvent(NULL,kCGEventMouseMoved,q,kCGMouseButtonLeft);
    if(!move) return NO;
    CGEventPost(kCGHIDEventTap,move);
    CFRelease(move);
    usleep(120000);
    if(!stillOnTarget(w,q)) return NO;
    CGEventRef down=CGEventCreateMouseEvent(NULL,kCGEventLeftMouseDown,q,kCGMouseButtonLeft);
    CGEventRef up=CGEventCreateMouseEvent(NULL,kCGEventLeftMouseUp,q,kCGMouseButtonLeft);
    if(!down || !up) { if(down) CFRelease(down); if(up) CFRelease(up); return NO; }
    CGEventSetIntegerValueField(down,kCGMouseEventClickState,1);
    CGEventSetIntegerValueField(up,kCGMouseEventClickState,1);
    BOOL valid=identity() && stillOnTarget(w,q);
    if(valid) {
        CGEventPost(kCGHIDEventTap,down);
        usleep(45000);
        CGEventSetTimestamp(up,CGEventGetTimestamp(down)+45000000);
        CGEventPost(kCGHIDEventTap,up);
    }
    CFRelease(down);CFRelease(up);
    return valid;
}
static NSString *perform(FILE *f,NSString *cmd) {
    if(!identity()) return @"client";
    if(!AXIsProcessTrusted()) return @"permission";
    if(!CGPreflightScreenCaptureAccess()) return @"capture";
    if([cmd isEqual:@"room"]) {
        NSString *none=nil;
        return readRoom(@[],&none,NULL,YES);
    }
    if(matches(cmd,@"^read [0-9]+[.][0-9]+$")) {
        NSString *key=[cmd substringFromIndex:5];
        NSString *result=readRoom(@[],&key,f,NO);
        if(![result hasPrefix:@"created "]) return @"unknown";
        usleep(350000);
        return [result isEqual:readRoom(@[],&key,f,NO)] ? result : @"unknown";
    }
    BOOL execute=[cmd isEqual:@"start"];
    if(!execute && ![cmd isEqual:@"inspect"]) return @"unknown";
    NSArray *before=visible();
    SCWindow *first=nil,*second=nil;
    CGPoint p=CGPointZero,q=CGPointZero;
    NSString *check=home(before,&first,&p);
    if(![check isEqual:@"ready"]) return check;
    if(execute) {
        fputs("ready\n",f);
        char answer[16];
        if(!fgets(answer,sizeof answer,f) || strcmp(answer,"commit\n")) return @"unknown";
    }
    NSArray *latest=visible();
    check=home(latest,&second,&q);
    if(![check isEqual:@"ready"]) return check;
    if(second.windowID!=first.windowID || !CGRectEqualToRect(first.frame,second.frame) ||
       hypot(p.x-q.x,p.y-q.y)>3 || !identity() || !clearPoint(second,q)) return @"covered";
    if(!execute) return NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier==pid ? @"ready" : @"background";
    if(NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier!=pid) return @"covered";
    NSMutableArray *old=[NSMutableArray array];
    for(SCWindow *w in latest) [old addObject:@(w.windowID)];
    if(!singleClick(second,q)) return @"covered";
    fputs("sent\n",f);
    NSString *key=nil;
    NSString *previous=nil;
    NSDate *limit=[NSDate dateWithTimeIntervalSinceNow:41];
    while(limit.timeIntervalSinceNow>0) {
        usleep(1300000);
        @autoreleasepool {
            NSString *out=readRoom(old,&key,f,NO);
            if([out hasPrefix:@"created "] && [out isEqual:previous]) return out;
            previous=out;
        }
    }
    return @"unknown";
}
int main(int argc,char **argv) {
    @autoreleasepool {
        if(argc!=2) return 1;
        alarm(64);
        NSApplication *app=NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyProhibited];
        NSString *arg=@(argv[1]);
        if([arg isEqual:@"--request"]) {
            AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)@{(__bridge NSString*)kAXTrustedCheckOptionPrompt:@YES});
            CGRequestScreenCaptureAccess();
            return 0;
        }
        diagnostic=[arg isEqual:@"--inspect"] || [arg isEqual:@"--room"] || [arg isEqual:@"--status"];
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
            @autoreleasepool {
                if(diagnostic) {
                    printf("ax=%d screen=%d client=%d\n",AXIsProcessTrusted(),CGPreflightScreenCaptureAccess(),identity());
                    if(![arg isEqual:@"--status"]) {
                        NSString *result=perform(NULL,[arg substringFromIndex:2]);
                        printf("result=%s\n",result.UTF8String);
                    }
                    fflush(stdout);
                    exit(0);
                }
                if(!matches(arg,@"^/tmp/lxvision-[a-z0-9_]{8}/ipc$")) exit(1);
                struct sockaddr_un addr={.sun_family=AF_UNIX};
                if(strlcpy(addr.sun_path,arg.UTF8String,sizeof addr.sun_path)>=sizeof addr.sun_path) exit(1);
                int fd=socket(AF_UNIX,SOCK_STREAM,0);
                if(connect(fd,(struct sockaddr*)&addr,sizeof addr)!=0) exit(1);
                pid_t server=0;
                socklen_t len=sizeof(server);
                char exe[PROC_PIDPATHINFO_MAXSIZE]={0};
                NSString *root=NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent;
                NSString *python=[root stringByAppendingPathComponent:@"backend/.venv/bin/python"];
                if(getsockopt(fd,SOL_LOCAL,LOCAL_PEERPID,&server,&len) || server<1 ||
                   proc_pidpath(server,exe,sizeof exe)<=0 ||
                   ![[@(exe) stringByResolvingSymlinksInPath] isEqual:python.stringByResolvingSymlinksInPath]) exit(1);
                FILE *f=fdopen(fd,"r+");
                if(!f) exit(1);
                setvbuf(f,NULL,_IONBF,0);
                char buf[64];
                if(!fgets(buf,sizeof buf,f)) exit(1);
                NSString *cmd=[@(buf) stringByTrimmingCharactersInSet:NSCharacterSet.newlineCharacterSet];
                if(![cmd isEqual:@"start"] && ![cmd hasPrefix:@"read "]) exit(1);
                fprintf(f,"%s\n",perform(f,cmd).UTF8String);
                fclose(f);
                exit(0);
            }
        });
        [app run];
        return 0;
    }
}
