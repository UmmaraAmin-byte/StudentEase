# ExamReady for Android

The app shows ExamReady from its server, so every feature works as on the website and an update of the server needs no new app. It needs Android 8 or later, with a current "Android System WebView" (version 111 or later, which the Play Store keeps up to date).

Students only install it and open it. The app from the download page opens `https://readyexam.streamlit.app` by itself. That free server sleeps after 12 hours without visitors. The app then shows Streamlit's page with the button that wakes it, and opens ExamReady when it is ready.

## Connect a phone to your computer

Use this to show ExamReady without the internet, or while you change it.

1. Start Docker Desktop, then double-click `infra\phone.cmd`. It starts ExamReady, lets phones on the same network reach it, and shows an address such as `192.168.1.5:8080`.
2. Put the phone on the same Wi-Fi as the computer. Where a Wi-Fi keeps devices apart, as at many universities, turn on the phone's hotspot and connect the computer to it, then run `phone.cmd` again.
3. Hold the app's icon, choose **Change server**, type the address and tap **Connect**. The app remembers it.

If the address changes, the app asks again. To go back, choose **Change server** and type `readyexam.streamlit.app`.

While this is on, anyone on the same Wi-Fi can open the sign-in page, and the connection is not encrypted. Use it on a network you trust, and run `infra\phone.cmd off` afterwards. For real students, put ExamReady on a server with HTTPS (see the main README) and type its name in the app. The app refuses plain HTTP for any address on the internet.

## Install the APK

Send `ExamReady.apk` to the phone, open it, and allow installing from that app when Android asks. Android asks because the app does not come from the Play Store.

## What is different from the website

- Files are chosen one by one or several at once, not as a whole folder. A ZIP works.
- PDF and Office files open in the phone's own app for them, and a copy is kept in Downloads.
- Without a connection to the server the app shows nothing.

## Build

With Android Studio, open this folder. Or, with JDK 17 or later and the Android SDK:

```sh
./gradlew lintDebug testDebugUnitTest assembleDebug
```

The workflow `.github/workflows/android.yml` does the same and tries the app on an emulator against the server from `docker-compose.yml`. Started by hand, it also tries `site/ExamReady.apk` against the server on the internet, with an account that it deletes again.

To build an app that opens another server by itself, set `EXAMREADY_SERVER`, such as `https://examready.example.com`. The debug build asks for the address.

To sign a version for students, set `ANDROID_KEYSTORE` and `ANDROID_KEYSTORE_PASSWORD` and run `./gradlew assembleRelease`. Keep the key out of this repository and do not lose it: an update must be signed with the same key. Raise `versionCode` in `app/build.gradle` for each update.
