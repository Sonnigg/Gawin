# Gawin on Android

Android is Linux underneath, and a Gawin program needs no C library (grt talks to the kernel itself), so a program for
Android is a normal static Linux executable. There are two ways to run one.

## A program for adb or Termux

```
gawinc build --target android-arm64 hello.gw          # android-arm32 for old phones, android-x64 for the emulator
adb push hello /data/local/tmp/ && adb shell /data/local/tmp/hello
```

## An app

```
gawinc build --target android -o hello.apk hello.gw
```

`--target android` puts the program for all three kinds of CPU into one APK (arm64-v8a, armeabi-v7a, x86_64); one of
`android-arm64`, `android-arm32`, `android-x64` with `-o something.apk` makes an APK for that one. Install it with
`adb install hello.apk`, or copy it to the phone and open it there (Android asks once whether it may install apps from that place).

A program that uses `gui` or `window` gets the whole screen, with touch, the keyboard, the clipboard and the file pickers: see
[GUI.md](./GUI.md). `examples/gui/*.gw` are apps without a change. Any other program shows what it prints.

What is in it:

* **The Java entry**: `dev.gawin.GawinActivity` (`tools/android/GawinActivity.java`). It starts the Gawin program, and shows
  everything it writes (`println`, `eprintln`) on the screen while it runs, in a scrolling, selectable text. A program that
  ends with another exit code than 0 says so at the end. Turning the phone does not start the program again; leaving the
  app ends it. When the program opens a window, the text gives way to a surface: pixels go through a file that both have in memory,
  everything else through a local socket (the other half is `std/window/linux/AndroidWindow.gw`). The program works in the app's own folder (`HOME` and the current folder; `TMPDIR` is the app's cache).
* **The program**: `lib/<abi>/libgawinmain.so`. It is no library: it only has that name because Android unpacks the files of
  `lib/` into the one folder from which an app may start programs.
* **AndroidManifest.xml**, written by gawinc in Android's binary XML: Android 7.0 (API 24) and later, built for API 34. It asks for the
  permissions INTERNET and ACCESS_NETWORK_STATE, which Android grants without a question, for `net` and `http`.
* **The signature**: APK Signature Scheme v2 with ECDSA P-256 (`gawinc/gw/src/apk_crypto.gw`, `apk.gw`). The key is made the
  first time and kept in `%LOCALAPPDATA%\gawin\android-debug.key` (Windows), `~/.gawin/android-debug.key` (elsewhere), or the
  file `GAWIN_ANDROID_KEY` names. Keep it: Android only updates an app with one signed by the same key. It is a key for your
  own phones; an app for Google Play is signed with a key of Play's (`apksigner` can sign the APK again).

No Android SDK, no Java and no Gradle are needed. The activity is compiled into gawinc (`gawinc/gw/src/apk_dex.gw`);
`tools/android/build_dex.sh` makes that file again after a change to `GawinActivity.java` (needs javac, android.jar and d8 or dx).

Options: `--android-package dev.you.app` (the app's id; default `dev.gawin.<file name>`) and `--android-label "My App"` (the
name under the icon; default the file name). Every build gets a higher version code (the minutes since 1970), so a new APK
always installs over the old one.

In the program, `__TARGET` is `"android-arm64"` (and so on) and `__MYOS` is `"Linux"`, so everything for Linux works.

Not there yet: stdin and an icon. `tools/test_gui.py --android` tests windows with a stand-in for the activity; `tools/test_android.py` checks an APK (with `apksigner` and `aapt`, and the programs with qemu-user, where installed).
