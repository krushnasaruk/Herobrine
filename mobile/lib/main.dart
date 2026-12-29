import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'models.dart';
import 'screens/area.dart';
import 'screens/shell.dart';
import 'screens/welcome.dart';
import 'state.dart';
import 'style.dart';

/// The default reaches a server on the developer's computer after `adb reverse tcp:8000 tcp:8000`.
const _baseUrl = String.fromEnvironment('API_BASE_URL', defaultValue: 'http://127.0.0.1:8000');

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  if (kReleaseMode && !_baseUrl.startsWith('https://')) {
    throw StateError('Build with --dart-define=API_BASE_URL=https://...');
  }
  LicenseRegistry.addLicense(() async* {
    final text = await rootBundle.loadString('assets/fonts/InstrumentSans-OFL.txt');
    yield LicenseEntryWithLineBreaks(['Instrument Sans'], text);
  });
  runApp(TakrarSetuApp(AppState(Api(_baseUrl))));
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
    _session
      ..addListener(_onSession)
      ..restore();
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
  Widget build(BuildContext context) => MaterialApp(
    title: 'TakrarSetu',
    debugShowCheckedModeBanner: false,
    theme: appTheme(),
    navigatorKey: _navigator,
    builder: (_, child) => AppScope(app: widget.app, child: child!),
    home: ListenableBuilder(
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
        Session(profile: null) || Session(profile: Profile(area: null)) => const AreaScreen(),
        _ => const ShellScreen(),
      },
    ),
  );
}
