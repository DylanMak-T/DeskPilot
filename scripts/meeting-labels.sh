#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")/.."
app="$PWD/data/DeskPilot单窗检查.app"
mkdir -p data
# Closing the launching terminal can leave its app alive after the lock goes away.
for pid in $(pgrep -x WindowLabels || true); do
    if [ "$(ps -p "$pid" -o comm= 2>/dev/null || true)" = "$app/Contents/MacOS/WindowLabels" ]; then
        echo "上次单窗检查仍在等待，请勿重复启动。若没有选择器，等待它自动退出即可。"
        exit 1
    fi
done
if ! mkdir data/labels-in-progress 2>/dev/null; then echo "已有单窗检查，请勿重复启动"; exit 1; fi
cleanup() {
    if [ -f data/meeting-labels.once ]; then unlink data/meeting-labels.once; fi
    rmdir data/labels-in-progress
}
trap cleanup EXIT
mkdir -p "$app/Contents/MacOS"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.longxianao.window-labels</string>
<key>CFBundleName</key><string>DeskPilot单窗检查</string>
<key>CFBundleExecutable</key><string>WindowLabels</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
</dict></plist>
PLIST
if [ ! -x "$app/Contents/MacOS/WindowLabels" ] || [ scripts/meeting-labels.m -nt "$app/Contents/MacOS/WindowLabels" ] || [ scripts/meeting-labels.sh -nt "$app/Contents/MacOS/WindowLabels" ]; then
xcrun clang -mmacosx-version-min=15.2 -fobjc-arc -framework Cocoa -framework ScreenCaptureKit -framework Vision -framework CoreImage -framework CoreGraphics -framework CoreMedia -framework CoreVideo scripts/meeting-labels.m -o "$app/Contents/MacOS/WindowLabels"
codesign --force --sign - "$app"
fi
codesign --verify --strict "$app"
if [ "${1:-}" != "--once" ]; then echo "已编译，未读取窗口"; exit 0; fi
codesign --verify --deep --strict -R='anchor apple generic and identifier "com.tencent.meeting" and certificate leaf[subject.OU] = "88L2Q4487U"' /Applications/TencentMeeting.app
if [ -f data/meeting-labels.json ]; then unlink data/meeting-labels.json; fi
touch data/meeting-labels.once
echo '正在等待系统的单窗口选择器。没有弹出时请勿重复打开，约 90 秒后自动结束。'
if ! open -W "$app" || [ ! -s data/meeting-labels.json ]; then
    echo '检查程序已退出，但没有生成有效结果。请回复「未生成结果」，不要重复启动。'
    exit 1
fi
