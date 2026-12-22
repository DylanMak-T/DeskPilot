#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")/.."
dir="$PWD/data/local-window-test"
app="$dir/Fixture.app"
mkdir -p "$app/Contents/MacOS"
cat > "$app/Contents/Info.plist" <<'PLIST'
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.longxianao.fixture</string>
<key>CFBundleExecutable</key><string>Fixture</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSUIElement</key><true/>
</dict></plist>
PLIST
xcrun clang -Werror -mmacosx-version-min=15.2 -fobjc-arc -framework Cocoa -framework ScreenCaptureKit -framework Vision -framework CoreImage -framework CoreGraphics -framework CoreMedia -framework CoreVideo scripts/meeting-window-test.m -o "$app/Contents/MacOS/Fixture"
codesign --force --sign - "$app"
if [ -f "$dir/meeting-labels.json" ]; then unlink "$dir/meeting-labels.json"; fi
open -g -W "$app"
python3 - "$dir/meeting-labels.json" <<'PY'
import json, sys
from pathlib import Path
result=json.loads(Path(sys.argv[1]).read_text())
print("Synthetic window only:",result)
sys.exit(0 if result == {"status":"checked", "join":True, "quick":True} else 1)
PY
