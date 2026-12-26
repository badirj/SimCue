#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
app=.build/Lab.app
mkdir -p "$app"
cat > "$app/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.simcue.lab</string>
<key>CFBundleExecutable</key><string>Lab</string>
<key>CFBundleName</key><string>Cue Lab</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>MinimumOSVersion</key><string>16.0</string>
<key>UILaunchScreen</key><dict/>
</dict></plist>
PLIST
xcrun -sdk iphonesimulator swiftc -parse-as-library -target "$(uname -m)-apple-ios16.0-simulator" examples/Lab.swift -o "$app/Lab"
codesign --force --sign - "$app"
xcrun simctl install "${1:-booted}" "$app"
