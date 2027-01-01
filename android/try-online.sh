#!/bin/sh
# Tries the app against the server on the internet. Usage: android/try-online.sh FOLDER_WITH_APKS
# ONLINE is the address of the server. Without it, only the app that students download is tried.
set -eu
app=com.studentease.examready
texts() {
  adb shell uiautomator dump /sdcard/ui.xml > /dev/null 2>&1 || true
  adb shell cat /sdcard/ui.xml | grep -o 'text="[^"]\+"' || true
}

# The emulator's home screen is slow at first, and a message about it would cover the app.
adb shell settings put global hide_error_dialogs 1
# The signed app from the download page, which opens the server by itself.
adb install site/ExamReady.apk
adb shell am start -W -n "$app/.MainActivity"
for i in $(seq 30); do
  sleep 4
  texts > /tmp/texts
  ! grep -q "Create an account" /tmp/texts || break
done
cat /tmp/texts
grep -q "Create an account" /tmp/texts
adb uninstall "$app"

[ -n "${ONLINE:-}" ] || exit 0
adb install "$1/debug/app-debug.apk"
for i in $(seq 60); do adb shell ls -d /sdcard/Download && break; sleep 1; done
adb push "/tmp/sample/Lecture 1.pdf" "/sdcard/Download/Lecture 1.pdf"
adb shell content call --uri content://media --method scan_volume --arg external_primary
(cd frontend && npx playwright test -c e2e-android online)
