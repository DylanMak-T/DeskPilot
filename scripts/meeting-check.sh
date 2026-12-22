#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")/.."
client=/Applications/TencentMeeting.app
if [ ! -d "$client" ]; then
    echo "未在应用程序中找到腾讯会议，客户端待验。"
    exit 1
fi
codesign --verify --deep --strict -R='anchor apple generic and identifier "com.tencent.meeting" and certificate leaf[subject.OU] = "88L2Q4487U"' "$client"
echo "已核对腾讯会议签名，版本 $(plutil -extract CFBundleShortVersionString raw "$client/Contents/Info.plist")"
app="$PWD/data/DeskPilot控件检查.app"
result="$PWD/data/meeting-capabilities.json"
flag="$PWD/data/request-ax"
if [ ! -x "$app/Contents/MacOS/MeetingProbe" ] || [ scripts/meeting-probe.m -nt "$app/Contents/MacOS/MeetingProbe" ]; then
  mkdir -p "$app/Contents/MacOS"
  cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.longxianao.meeting-probe</string>
<key>CFBundleName</key><string>DeskPilot控件检查</string>
<key>CFBundleDisplayName</key><string>DeskPilot控件检查</string>
<key>CFBundleExecutable</key><string>MeetingProbe</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
</dict></plist>
PLIST
  xcrun clang -fobjc-arc -framework Cocoa -framework ApplicationServices scripts/meeting-probe.m -o "$app/Contents/MacOS/MeetingProbe"
  codesign --force --sign - "$app"
fi
codesign --verify --strict "$app"
rm -f "$result" "$flag"
trap 'rm -f "$flag"' EXIT
if [ "${1:-}" = "--request" ]; then touch "$flag"; fi
open -g -n "$app"
for i in {1..150}; do
    if [ -s "$result" ]; then break; fi
    sleep 0.1
done
test -s "$result" || { echo '未获得检查结果'; exit 1; }
cat "$result"
echo
