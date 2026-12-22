// macOS 15.2+. Single window selected by its owner. No audio, events or raw output.
#import <Cocoa/Cocoa.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <Vision/Vision.h>
#import <CoreImage/CoreImage.h>
#import <unistd.h>

static NSURL *file(NSString *name) {
    return [NSBundle.mainBundle.bundleURL.URLByDeletingLastPathComponent
            URLByAppendingPathComponent:name];
}

static void finish(NSString *status, BOOL join, BOOL quick) {
    dispatch_async(dispatch_get_main_queue(), ^{
        SCContentSharingPicker.sharedPicker.active = NO;
        NSDictionary *result = @{@"status":status, @"join":@(join), @"quick":@(quick)};
        NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:nil];
        exit([data writeToURL:file(@"meeting-labels.json") atomically:YES] ? 0 : 1);
    });
}

// Only the diagnostic can use a second pass. A prefix is never a positive result.
static BOOL dropdownSuffix(NSString *value) {
    return value.length == 5 && [value hasPrefix:@"快速会议"] &&
        [@"⌄﹀▼▽∨▾～~" containsString:[value substringFromIndex:4]];
}

static NSSet *labels(VNImageRequestHandler *handler, CIImage *source) {
    VNRecognizeTextRequest *request = [VNRecognizeTextRequest new];
    request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    request.recognitionLanguages = @[@"zh-Hans", @"en-US"];
    request.usesLanguageCorrection = NO;
    if (![handler performRequests:@[request] error:nil]) return nil;
    NSMutableSet *matches = [NSMutableSet set];
    CGRect join = CGRectZero, candidate = CGRectZero;
    int candidates = 0;
    for (VNRecognizedTextObservation *line in request.results) {
        VNRecognizedText *text = [line topCandidates:1].firstObject;
        if (!text) continue;
        NSString *label = [text.string stringByReplacingOccurrencesOfString:@" " withString:@""];
        if (text.confidence >= 0.5 && ([label isEqual:@"加入会议"] || [label isEqual:@"快速会议"])) {
            [matches addObject:label];
            if ([label isEqual:@"加入会议"]) join = line.boundingBox;
        } else if (source && [label hasPrefix:@"快速会议"] && label.length <= 5) {
            candidates++;
            candidate = line.boundingBox;
            // Exclude a dropdown glyph only. Preserve any extra word or Han character.
            if (dropdownSuffix(text.string)) {
                VNRectangleObservation *box = [text boundingBoxForRange:NSMakeRange(0,4) error:nil];
                if (box) candidate = box.boundingBox;
            }
        }
    }
    if (!source || candidates != 1 || CGRectIsEmpty(join) || [matches containsObject:@"快速会议"] ||
        CGRectGetMinX(candidate) <= CGRectGetMaxX(join) ||
        fabs(CGRectGetMidY(candidate)-CGRectGetMidY(join)) > join.size.height * 0.6 ||
        candidate.size.width < join.size.width * 0.8 || candidate.size.width > join.size.width * 1.4)
        return matches;

    // Require a separate, exact recognition at the original confidence threshold.
    CGRect bounds = source.extent;
    CGRect box = VNImageRectForNormalizedRect(candidate, bounds.size.width, bounds.size.height);
    box = CGRectIntersection(CGRectInset(box,-3,-10),bounds);
    if (CGRectIsEmpty(box) || box.size.width > 512 || box.size.height > 192) return matches;
    CIImage *crop = [[source imageByCroppingToRect:box]
                     imageByApplyingTransform:CGAffineTransformMakeTranslation(-box.origin.x,-box.origin.y)];
    for (int factor = 1; factor <= 4; factor *= 2) {
        CIImage *detail = [crop imageByApplyingTransform:CGAffineTransformMakeScale(factor,factor)];
        VNImageRequestHandler *check = [[VNImageRequestHandler alloc] initWithCIImage:detail options:@{}];
        if ([labels(check,nil) containsObject:@"快速会议"]) {
            [matches addObject:@"快速会议"];
            break;
        }
    }
    return matches;
}

// Serialize start completion and frame delivery on the main queue.
static BOOL claimFirst(BOOL *claimed) {
    if (*claimed) return NO;
    *claimed = YES;
    return YES;
}

static NSString *failure(NSError *error) {
    if (error.code == SCStreamErrorUserDeclined) return @"not_authorized";
    return [NSString stringWithFormat:@"stream_error_%ld", (long)error.code];
}

@interface Probe : NSObject <NSApplicationDelegate,SCContentSharingPickerObserver,SCStreamOutput>
@end
@implementation Probe {
    BOOL handled, received, started, stopRequested, stopped;
    CVPixelBufferRef firstFrame;
    NSString *invalidFrameReason;
    SCStream *capture;
}
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    SCContentSharingPickerConfiguration *config = [SCContentSharingPickerConfiguration new];
    config.allowedPickerModes = SCContentSharingPickerModeSingleWindow;
    config.allowsChangingSelectedContent = NO;
    NSMutableSet *excluded = [NSMutableSet set];
    for (NSRunningApplication *running in NSWorkspace.sharedWorkspace.runningApplications) {
        NSString *bid = running.bundleIdentifier;
        if (bid.length && ![bid isEqual:@"com.tencent.meeting"]) [excluded addObject:bid];
    }
    config.excludedBundleIDs = excluded.allObjects;
    SCContentSharingPicker *picker = SCContentSharingPicker.sharedPicker;
    picker.defaultConfiguration = config;
    [picker addObserver:self];
    picker.active = YES;
    [picker presentPickerUsingContentStyle:SCShareableContentStyleWindow];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 90LL*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        @synchronized(self) { if (!handled) finish(@"timeout",NO,NO); }
    });
}
- (void)contentSharingPickerStartDidFailWithError:(NSError *)error { finish(@"picker_error",NO,NO); }
- (void)contentSharingPicker:(SCContentSharingPicker *)picker didCancelForStream:(SCStream *)stream {
    finish(@"cancelled",NO,NO);
}
- (void)contentSharingPicker:(SCContentSharingPicker *)picker didUpdateWithFilter:(SCContentFilter *)filter
                  forStream:(SCStream *)stream {
    @synchronized(self) { if (handled) return; handled = YES; }
    if (filter.style != SCShareableContentStyleWindow || filter.includedWindows.count != 1) {
        finish(@"not_single_window",NO,NO); return;
    }
    SCWindow *window = filter.includedWindows.firstObject;
    if (!window.windowID) { finish(@"missing_window_id",NO,NO); return; }
    // Check only the selected window's PID, even if picker metadata is redacted.
    NSArray *info = CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionIncludingWindow,
                                                                window.windowID));
    NSDictionary *record = info.firstObject;
    pid_t pid = [record[(__bridge NSString *)kCGWindowOwnerPID] intValue];
    if (info.count != 1 || pid <= 0 ||
        [record[(__bridge NSString *)kCGWindowNumber] unsignedIntValue] != window.windowID) {
        finish(@"no_window_owner",NO,NO); return;
    }
    SCRunningApplication *owner = window.owningApplication;
    NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
    if ((owner.processID > 0 && owner.processID != pid) ||
        (owner.bundleIdentifier.length && ![owner.bundleIdentifier isEqual:@"com.tencent.meeting"]) ||
        ![app.bundleIdentifier isEqual:@"com.tencent.meeting"] ||
        ![app.bundleURL.path isEqual:@"/Applications/TencentMeeting.app"]) {
        finish(@"wrong_app",NO,NO); return;
    }
    if (unlink(file(@"meeting-labels.once").fileSystemRepresentation) != 0) {
        finish(@"not_armed",NO,NO); return;
    }
    dispatch_async(dispatch_get_main_queue(), ^{ [self startFilter:filter size:filter.contentRect.size]; });
}
- (void)startFilter:(SCContentFilter *)filter size:(CGSize)size {
    SCStreamConfiguration *c = [SCStreamConfiguration new];
    c.capturesAudio = c.captureMicrophone = c.showsCursor = c.includeChildWindows = NO;
    c.ignoreShadowsSingleWindow = YES;
    c.width = size.width * filter.pointPixelScale;
    c.height = size.height * filter.pointPixelScale;
    if (!c.width || !c.height || c.width > 8192 || c.height > 8192) {
        finish(@"invalid_size",NO,NO); return;
    }
    // Use the picker-issued filter unchanged. No retries or alternate screen sources.
    c.minimumFrameInterval = CMTimeMake(10,1);
    c.pixelFormat = kCVPixelFormatType_32BGRA;
    capture = [[SCStream alloc] initWithFilter:filter configuration:c delegate:nil];
    NSError *error = nil;
    if (![capture addStreamOutput:self type:SCStreamOutputTypeScreen
               sampleHandlerQueue:dispatch_get_main_queue() error:&error]) {
        finish(failure(error),NO,NO); return;
    }
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5LL*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if (!self->stopped) {
            if (self->started && !self->stopRequested) {
                self->stopRequested = YES;
                [self->capture stopCaptureWithCompletionHandler:nil];
            }
            finish(@"frame_timeout",NO,NO);
        }
    });
    [capture startCaptureWithCompletionHandler:^(NSError *err) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (err) { finish(failure(err),NO,NO); return; }
            [self didStart:self->capture];
        });
    }];
}
- (void)didStart:(SCStream *)stream {
    started = YES;
    [self stopIfReady:stream];
}
- (void)stream:(SCStream *)stream didOutputSampleBuffer:(CMSampleBufferRef)sample ofType:(SCStreamOutputType)type {
    if (type != SCStreamOutputTypeScreen || received) return;
    // Idle and suspended state notifications may precede the first image.
    CVPixelBufferRef buffer = CMSampleBufferGetImageBuffer(sample);
    if (!buffer || !claimFirst(&received)) return;
    NSArray *attachments = (__bridge NSArray *)CMSampleBufferGetSampleAttachmentsArray(sample,false);
    NSNumber *status = attachments.firstObject[SCStreamFrameInfoStatus];
    if (CMSampleBufferDataIsReady(sample) && status &&
        (status.integerValue == SCFrameStatusComplete || status.integerValue == SCFrameStatusStarted))
        firstFrame = CVPixelBufferRetain(buffer);
    else
        invalidFrameReason = [NSString stringWithFormat:@"incomplete_frame_%ld",
                              status ? (long)status.integerValue : -1L];
    [self stopIfReady:stream];
}
- (void)dealloc {
    if (firstFrame) CVPixelBufferRelease(firstFrame);
}
- (void)stopIfReady:(SCStream *)stream {
    // A screen sample can arrive before startCapture's completion (-3808 on an early stop).
    if (!started || !received || !claimFirst(&stopRequested)) return;
    CVPixelBufferRef buffer = firstFrame;
    firstFrame = NULL;
    [stream stopCaptureWithCompletionHandler:^(NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            self->stopped = YES;
            if (error || !buffer) {
                if (buffer) CVPixelBufferRelease(buffer);
                finish(error ? failure(error) : self->invalidFrameReason,NO,NO);
                return;
            }
            SCContentSharingPicker.sharedPicker.active = NO;
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 90LL*NSEC_PER_SEC),dispatch_get_main_queue(),^{
                finish(@"ocr_timeout",NO,NO);
            });
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0), ^{
                @autoreleasepool {
                    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc]
                        initWithCVPixelBuffer:buffer options:@{}];
                    CIImage *source = [CIImage imageWithCVPixelBuffer:buffer];
                    NSMutableSet *found = [labels(handler,source) mutableCopy];
                    if (found && found.count < 2 && CVPixelBufferGetWidth(buffer) <= 4096 &&
                        CVPixelBufferGetHeight(buffer) <= 4096) {
                        CIImage *scaled = [source imageByApplyingTransform:CGAffineTransformMakeScale(1.5,1.5)];
                        NSSet *extra = labels([[VNImageRequestHandler alloc] initWithCIImage:scaled options:@{}],scaled);
                        if (extra) [found unionSet:extra];
                    }
                    CVPixelBufferRelease(buffer);
                    finish(found ? @"checked" : @"ocr_error", [found containsObject:@"加入会议"],
                           [found containsObject:@"快速会议"]);
                }
            });
        });
    }];
}
@end

int main(void) {
    @autoreleasepool {
        if (access(file(@"meeting-labels.once").fileSystemRepresentation,F_OK) != 0) return 1;
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Probe *probe = [Probe new];
        app.delegate = probe;
        [app run];
        return 0;
    }
}
