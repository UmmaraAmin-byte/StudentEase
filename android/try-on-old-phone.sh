#!/bin/sh
# On an old phone with an old WebView the app must say what to update. Usage: see the other script.
set -eu
adb install "$1/release/app-release.apk"
adb shell am start -W -n com.studentease.examready/.MainActivity
sleep 10
adb shell uiautomator dump /sdcard/ui.xml
adb shell cat /sdcard/ui.xml > /tmp/ui.xml
grep -o 'text="[^"]*"' /tmp/ui.xml
adb logcat -d -t 400 | grep -iE "webview|chromium|AndroidRuntime" || true
grep -q "web component is too old" /tmp/ui.xml
