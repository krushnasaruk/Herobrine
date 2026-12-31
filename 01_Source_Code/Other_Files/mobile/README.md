# TakrarSetu app

Flutter app for citizens and department staff. What it does and its limits: [COMMUNITY.md](../../../02_Documentation/Project_Docs/COMMUNITY.md).

## Run on Android

1. Open `01_Source_Code/Other_Files/mobile/` as a Flutter project. Use Flutter 3.47.8 (Dart 3.13.7) or a compatible newer SDK. Run `flutter doctor -v` to check the Android toolchain.
2. Start the [local backend](../../../02_Documentation/Project_Docs/implementation/START_HERE.md#run-the-local-app) on port 8000 with the migrations and Nanded hierarchy loaded. Check `http://127.0.0.1:8000/api/v1/health` on the computer.
3. Start an Android Studio emulator, or connect a phone with USB debugging enabled. For a USB phone, run `adb reverse tcp:8000 tcp:8000` after connecting. Debug builds on Android Studio emulators use `10.0.2.2` automatically.
4. From `01_Source_Code/Other_Files/mobile/`, run `flutter pub get` and `flutter run`. The Flutter tool prepares the Android Gradle wrapper and SDK paths on first build.

Debug builds show "Developer sign-in" on the first page: three test citizens, no typing. It makes the accounts when the database lacks them. Release builds leave it out.

Staff sign in with the account that the level above made for them ([STAFF_ACCOUNTS.md](../../../02_Documentation/Project_Docs/STAFF_ACCOUNTS.md)). For demo complaints, run `01_Source_Code/Other_Files/scripts/seed_app_demo.py` on a local database.

## Other server

`flutter run --dart-define=API_BASE_URL=https://api.example.org`

Set the server origin without `/api/v1`. This overrides the local device defaults. A phone away from the development computer needs a reachable server.

Release builds accept only `https://`. Plain HTTP works in debug builds only.

## Check

```bash
flutter analyze
flutter test
flutter build apk --debug
```

A store release still needs a signing key and the points listed as not built.
