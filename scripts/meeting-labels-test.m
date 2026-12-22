// Standalone in-memory fixtures. No picker or user window.
#define main picker_main
#include "meeting-labels.m"
#undef main
// Don't create a real SCStream. Hold completion to simulate slow shutdown.
@interface FakeStream : NSObject
@property(nonatomic) int stopRequests;
@end
@implementation FakeStream
- (void)stopCaptureWithCompletionHandler:(void (^)(NSError *))completion {
    self.stopRequests++;
}
@end

static BOOL testStop(BOOL frameBeforeStart) {
    Probe *probe = [Probe new];
    FakeStream *fake = [FakeStream new];
    CMSampleBufferRef empty = NULL;
    if (CMSampleBufferCreate(kCFAllocatorDefault, NULL, true, NULL, NULL, NULL,
                             0, 0, NULL, 0, NULL, &empty) != noErr) return NO;
    CVPixelBufferRef pixel = NULL;
    CMVideoFormatDescriptionRef format = NULL;
    CMSampleBufferRef image = NULL;
    CMSampleTimingInfo timing = {CMTimeMake(1,30), kCMTimeZero, kCMTimeInvalid};
    if (CVPixelBufferCreate(NULL, 8, 8, kCVPixelFormatType_32BGRA, NULL, &pixel) ||
        CMVideoFormatDescriptionCreateForImageBuffer(NULL, pixel, &format) ||
        CMSampleBufferCreateReadyWithImageBuffer(NULL, pixel, format, &timing, &image)) return NO;
    NSArray *attachments = (__bridge NSArray *)CMSampleBufferGetSampleAttachmentsArray(image,true);
    attachments.firstObject[SCStreamFrameInfoStatus] = @(SCFrameStatusComplete);
    CFRelease(pixel);
    CFRelease(format);
    [probe stream:(SCStream *)fake didOutputSampleBuffer:image ofType:SCStreamOutputTypeAudio];
    BOOL ignoredAudio = fake.stopRequests == 0;
    if (!frameBeforeStart) [probe didStart:(SCStream *)fake];
    [probe stream:(SCStream *)fake didOutputSampleBuffer:empty ofType:SCStreamOutputTypeScreen];
    if (fake.stopRequests) return NO;
    for (int i=0; i<100; i++) {
        [probe stream:(SCStream *)fake didOutputSampleBuffer:image ofType:SCStreamOutputTypeScreen];
        if (fake.stopRequests != (frameBeforeStart ? 0 : 1)) { CFRelease(empty); return NO; }
    }
    [probe didStart:(SCStream *)fake];
    [probe didStart:(SCStream *)fake];
    CFRelease(empty);
    CFRelease(image);
    printf("early frame=%d, stop requests=%d/100, audio ignored=%d\n",
           frameBeforeStart, fake.stopRequests, ignoredAudio);
    return ignoredAudio && fake.stopRequests == 1;
}

static NSSet *sample(NSString *first, NSString *second) {
    NSBitmapImageRep *r = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL
        pixelsWide:850 pixelsHigh:200 bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES
        isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
    [NSGraphicsContext saveGraphicsState];
    NSGraphicsContext.currentContext=[NSGraphicsContext graphicsContextWithBitmapImageRep:r];
    [NSColor.whiteColor setFill];
    NSRectFill(NSMakeRect(0,0,850,200));
    NSDictionary *attrs=@{NSFontAttributeName:[NSFont systemFontOfSize:42],
                          NSForegroundColorAttributeName:NSColor.blackColor};
    [first drawAtPoint:NSMakePoint(50,80) withAttributes:attrs];
    [second drawAtPoint:NSMakePoint(520,80) withAttributes:attrs];
    [NSGraphicsContext restoreGraphicsState];
    return labels([[VNImageRequestHandler alloc] initWithCGImage:r.CGImage options:@{}], [CIImage imageWithCGImage:r.CGImage]);
}
int main(void) {
    @autoreleasepool {
        NSSet *both=sample(@"加入会议",@"快速会议");
        NSSet *other=sample(@"预约会议",@"历史会议");
        NSSet *just=sample(@"加入会议",@"取消");
        BOOL pass=both.count==2 && other && !other.count && just.count==1 && [just containsObject:@"加入会议"];
        printf("synthetic OCR checks: both=%lu unrelated=%lu join-only=%lu pass=%d\n",
               both.count,other.count,just.count,pass);
        NSSet *longer = sample(@"加入会议", @"快速会议室");
        if (!longer || [longer containsObject:@"快速会议"] || dropdownSuffix(@"快速会议室") ||
            !dropdownSuffix(@"快速会议～") || dropdownSuffix(@"快速会议中")) return 1;
        puts("dropdown glyph and longer negative labels passed");
        BOOL claimed = NO;
        int accepted = 0;
        for (int i=0;i<100;i++) if (claimFirst(&claimed)) accepted++;
        printf("simulated frame callbacks accepted: %d/100\n",accepted);
        return pass && accepted==1 && testStop(NO) && testStop(YES) ? 0:1;
    }
}
