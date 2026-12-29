# TakrarSetu app

Flutter app for citizens. What it does and its limits: [docs/COMMUNITY.md](../docs/COMMUNITY.md).

## Run on an Android phone

1. Start the backend on port 8000. The database needs migration `0017` and the villages from `scripts/seed_nanded_hierarchy.py`.
2. Turn on USB debugging on the phone and connect it.
3. Let the phone reach the computer: `adb reverse tcp:8000 tcp:8000`
4. In `mobile/`: `flutter run`

Debug builds show "Developer sign-in" on the first page: three test citizens, no typing. It makes the accounts when the database lacks them. Release builds leave it out.

The emulator works too, but its camera shows a drawn scene.

## Other server

`flutter run --dart-define=API_BASE_URL=https://api.example.org`

Release builds accept only `https://`. Plain HTTP works in debug builds only.

## Check

```bash
flutter analyze
flutter test
flutter build apk --debug
```

A store release still needs a signing key and the points listed as not built.
