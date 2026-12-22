// Read only client identity and foreground state. No UI scripting.
ObjC.import("AppKit");


function run() {
  const target = "com.tencent.meeting";
  const apps = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(target);
  if (Number(apps.count) !== 1) return "starting";
  const app = apps.objectAtIndex(0);
  if (ObjC.unwrap(app.bundleURL.path) !== "/Applications/TencentMeeting.app") return "client";
  if ($.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier !== app.processIdentifier)
    return "background";
  return "front";
}
