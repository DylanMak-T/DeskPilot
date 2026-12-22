#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")/.."
app="$PWD/data/DeskPilot开会识别.app"
bin="$app/Contents/MacOS/VisionHost"
mkdir -p "$app/Contents/MacOS"
if [ scripts/join.m -nt "$bin" ] || [ ! -x "$bin" ] || [ scripts/vision-create.m -nt "$bin" ]; then
  cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.longxianao.visionhost</string>
<key>CFBundleName</key><string>DeskPilot开会识别</string>
<key>CFBundleDisplayName</key><string>DeskPilot开会识别</string>
<key>CFBundleExecutable</key><string>VisionHost</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
</dict></plist>
PLIST
  xcrun clang -mmacosx-version-min=15.2 -framework CoreImage -framework ScreenCaptureKit -framework Vision -fobjc-arc -Wall -Werror -framework Cocoa -framework ApplicationServices -framework Security scripts/vision-create.m -o "$bin"
  codesign --force --sign - "$app"
fi
codesign --verify --strict "$app"
if [ "${1:-}" = --request ]; then
  open -g -n "$app" --args --request
elif [[ "${1:-}" =~ ^--(inspect|room|status)$ ]]; then
  backend/.venv/bin/python - "$app" "$1" <<'PYTHON'
import pathlib, subprocess, sys, tempfile, time
with tempfile.TemporaryDirectory() as folder:
    report = pathlib.Path(folder) / "status"
    report.touch()
    subprocess.run(["open", "-g", "-n", "--stdout", str(report), sys.argv[1], "--args", sys.argv[2]], check=True)
    for _ in range(300):
        if report.stat().st_size and (sys.argv[2] == "--status" or "result=" in report.read_text()):
            print(report.read_text(), end="")
            break
        time.sleep(0.1)
    else:
        sys.exit("检查超时，请确认腾讯会议未卡住。")
PYTHON
fi
