import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'api.dart';
import 'language.dart';
import 'models.dart';
import 'screens/area.dart';
import 'screens/language_picker.dart';
import 'screens/shell.dart';
import 'screens/welcome.dart';
import 'state.dart';
import 'style.dart';

Future<String> apiBaseUrl({
  String configured = const String.fromEnvironment('API_BASE_URL'),
}) async {
  final url = configured.trim();
  if (kReleaseMode && !url.startsWith('https://')) {
    throw StateError('Build with --dart-define=API_BASE_URL=https://...');
  }
  if (url.isNotEmpty) return url;
  if (kDebugMode && defaultTargetPlatform == TargetPlatform.android) {
    const device = MethodChannel('in.takrarsetu.app/device');
    // Android Studio emulators expose the development machine's loopback here.
    if (await device.invokeMethod<bool>('isEmulator') == true) return 'http://10.0.2.2:8000';
  }
  // Physical Android devices use adb reverse tcp:8000 tcp:8000.
  return 'http://127.0.0.1:8000';
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  LicenseRegistry.addLicense(() async* {
    final text = await rootBundle.loadString('assets/fonts/InstrumentSans-OFL.txt');
    yield LicenseEntryWithLineBreaks(['Instrument Sans'], text);
  });
  runApp(TakrarSetuApp(AppState(Api(await apiBaseUrl()))));
}

class TakrarSetuApp extends StatefulWidget {
  const TakrarSetuApp(this.app, {super.key});

  final AppState app;

  @override
  State<TakrarSetuApp> createState() => _TakrarSetuAppState();
}

class _TakrarSetuAppState extends State<TakrarSetuApp> {
  final _navigator = GlobalKey<NavigatorState>();
  bool _wasSignedIn = false;
  String? _areaId;

  Session get _session => widget.app.session;

  @override
  void initState() {
    super.initState();
    _session.addListener(_onSession);
    _start();
  }

  bool _languageLoaded = false;

  Future<void> _start() async {
    try {
      await widget.app.language.restore();
    } on PlatformException {
      // Prompt again if the saved preference cannot be read.
    }
    if (!mounted) return;
    setState(() => _languageLoaded = true);
    if (widget.app.language.value != null) await _session.restore();
  }

  @override
  void dispose() {
    _session.removeListener(_onSession);
    super.dispose();
  }

  void _onSession() {
    final areaId = _session.profile?.area?.id;
    if (areaId != _areaId) widget.app.feed.clear();
    // Signing in or out replaces the first page, so close whatever is open above it.
    if (_session.isSignedIn != _wasSignedIn || (_areaId == null && areaId != null)) {
      _navigator.currentState?.popUntil((route) => route.isFirst);
      widget.app.tab.value = 0;
    }
    _areaId = areaId;
    _wasSignedIn = _session.isSignedIn;
  }

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
    valueListenable: widget.app.language,
    builder: (context, code, _) => MaterialApp(
      locale: Locale(code ?? 'en'),
      supportedLocales: [for (final code in languages.keys) Locale(code)],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      title: 'TakrarSetu',
      debugShowCheckedModeBanner: false,
      theme: appTheme(),
      navigatorKey: _navigator,
      builder: (_, child) => AppScope(app: widget.app, child: child!),
      home: !_languageLoaded
          ? const Scaffold(body: Center(child: LogoMark(size: 88)))
          : code == null
          ? const LanguagePicker()
          : ListenableBuilder(
              listenable: _session,
              builder: (_, _) => switch (_session) {
                Session(ready: false) => const Scaffold(body: Center(child: LogoMark(size: 88))),
                Session(:final startError?) => Scaffold(
                  body: CenterMessage.failed(
                    startError.message,
                    offline: startError.status == 0,
                    retry: _session.restore,
                  ),
                ),
                Session(isSignedIn: false) => const WelcomeScreen(),
                Session(profile: null) ||
                Session(profile: Profile(area: null)) => const AreaScreen(),
                _ => const ShellScreen(),
              },
            ),
    ),
  );
}
