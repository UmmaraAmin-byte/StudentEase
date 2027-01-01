#!/bin/sh
# Tries the app on the running emulator. Usage: android/try-on-emulator.sh FOLDER_WITH_APKS
# SERVER is the address of ExamReady as the emulator sees it.
set -eu
app=com.studentease.examready
adb install "$1/debug/app-debug.apk"
# The file picker shows what is in Downloads.
# The storage is ready a little later than the phone.
for i in $(seq 60); do adb shell ls -d /sdcard/Download && break; sleep 1; done
adb push "/tmp/sample/Lecture 1.pdf" "/sdcard/Download/Lecture 1.pdf"
adb shell content call --uri content://media --method scan_volume --arg external_primary
(cd frontend && npx playwright test -c e2e-android)

# The release build is what students get, so see that it starts as well.
adb uninstall "$app"
adb install "$1/release/app-release.apk"
adb logcat -c
adb shell am start -W -n "$app/.MainActivity"
sleep 5
adb shell uiautomator dump /sdcard/ui.xml
adb shell cat /sdcard/ui.xml | grep -q "Connect to ExamReady"
