#!/bin/sh
# Tries the app on the running emulator. Usage: android/try-on-emulator.sh FOLDER_WITH_APKS
# SERVER is the address of ExamReady as the emulator sees it.
set -eu
app=com.studentease.examready
# The server runs on the same machine, so the emulator is slow. Its home screen may say so, which is
# no business of this test.
adb shell settings put global hide_error_dialogs 1
mkdir -p frontend/test-results
adb logcat > frontend/test-results/phone.log &
trap "kill $! 2>/dev/null || true" EXIT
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
# It opens the server on the internet, which may sleep. So see only that the app stays open here.
# android/try-online.sh does the rest.
adb shell am start -W -n "$app/.MainActivity"
sleep 10
adb shell pidof "$app"
