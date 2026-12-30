import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:takrarsetu/api.dart';
import 'package:takrarsetu/format.dart';
import 'package:takrarsetu/main.dart';
import 'package:takrarsetu/models.dart';
import 'package:takrarsetu/screens/home.dart';
import 'package:takrarsetu/screens/report.dart';
import 'package:takrarsetu/state.dart';
import 'package:takrarsetu/style.dart';

/// A small stand-in for the server that keeps one post and remembers every request.
class FakeServer {
  final requests = <http.Request>[];
  Map<String, dynamic>? area = {
    'unit_id': 'u1',
    'name': 'Bhokar Town',
    'unit_type': 'village',
    'parent_name': 'Bhokar Taluka',
  };
  int upvotes = 5, downvotes = 1, myVote = 0;
  List<Map<String, dynamic>> mine = [];
  bool offline = false, tokenExpired = false, hasAccount = true;

  /// When set, votes wait for it and are then refused with its message.
  Completer<String>? refuseVote;

  Map<String, dynamic> get post => {
    'post_id': 'p1',
    'category_label': 'Water Supply: Pipeline leakage',
    'description': 'Water leaks near the bus stand.',
    'area_name': 'Bhokar Town',
    'department_name': 'Water Supply Department',
    'status': 'under_review',
    'created_at': '2026-12-26T05:00:00Z',
    'upvotes': upvotes,
    'downvotes': downvotes,
    'score': upvotes - downvotes,
    'my_vote': myVote,
    'is_own': false,
    'has_photo': false,
  };

  Future<http.Response> answer(http.Request request) async {
    requests.add(request);
    if (offline) throw http.ClientException('no network');
    if (tokenExpired) return _json({'code': 'unauthenticated', 'message': 'Sign in.'}, 401);
    final path = request.url.path.replaceFirst('/api/v1', '');
    switch (path) {
      case '/auth/citizen/login' when !hasAccount:
        return _json({'code': 'invalid_credentials', 'message': 'Wrong.'}, 401);
      case '/auth/citizen/login' || '/auth/citizen/register':
        return _json({'access_token': 'token-1'});
      case '/citizen/profile':
        return _json({'phone': '+919876543210', 'area': area});
      case '/citizen/complaints':
        return _json({'items': mine});
      case '/citizen/complaints/HF-2026-9RT3BXNE' when mine.isNotEmpty:
        return _json(mine.single);
      case '/citizen/complaints/HF-2026-9RT3BXNE/community' when mine.isNotEmpty:
        return _json({'is_public': false, 'has_photo': false, 'upvotes': 0, 'downvotes': 0});
      case '/community/area-feed':
        return _json({
          'items': [post],
        });
      case '/community/posts/p1/vote':
        final refusal = await refuseVote?.future;
        if (refusal != null) return _json({'code': 'voting_closed', 'message': refusal}, 409);
        final value = jsonDecode(request.body)['value'] as int;
        upvotes += (value == 1 ? 1 : 0) - (myVote == 1 ? 1 : 0);
        downvotes += (value == -1 ? 1 : 0) - (myVote == -1 ? 1 : 0);
        myVote = value;
        return _json(post);
      case '/community/preview':
        return _json({'description': 'Deep potholes. Call [number hidden].'});
      case '/categories':
        return _json({
          'items': [
            _category('c001', 'Roads: Potholes / damaged roads', false),
            _category('c017', 'Women: Women safety / harassment concern', true),
          ],
        });
      case '/community/complaints':
        return _json({'complaint_id': 'HF-2026-9RT3BXNE', 'is_public': true}, 201);
    }
    return _json({'code': 'not_found', 'message': 'Not found.'}, 404);
  }

  Map<String, dynamic> _category(String code, String name, bool sensitive) => {
    'category_code': code,
    'category_name': name,
    'is_sensitive': sensitive,
    'requires_identity_hiding': sensitive,
    'default_sla_days': 5,
  };

  http.Response _json(Object body, [int status = 200]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: {'content-type': 'application/json'},
  );
}

final _pixel = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
);

void main() {
  late FakeServer server;
  late AppState app;

  // Tests use very wide letters unless the real font is loaded.
  setUpAll(() async {
    final font = FontLoader('InstrumentSans');
    for (final file in Directory('assets/fonts').listSync().whereType<File>()) {
      if (file.path.endsWith('.ttf')) {
        font.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
      }
    }
    await font.load();
  });

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({'token': 'token-1', 'language': 'en'});
    server = FakeServer();
    app = AppState(Api('http://test', MockClient(server.answer)));
  });

  void usePhone(WidgetTester tester) {
    tester.view
      ..physicalSize = const Size(1080, 2400)
      ..devicePixelRatio = 2.625;
    addTearDown(tester.view.reset);
  }

  Future<void> openApp(WidgetTester tester) async {
    usePhone(tester);
    await tester.pumpWidget(TakrarSetuApp(app));
    await tester.pumpAndSettle();
  }

  testWidgets('Android selects the host for the device and respects an explicit API URL', (
    tester,
  ) async {
    const channel = MethodChannel('in.takrarsetu.app/device');
    var emulator = true;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'isEmulator');
      return emulator;
    });
    expect(await apiBaseUrl(configured: ''), 'http://10.0.2.2:8000');
    final custom = await apiBaseUrl(configured: 'https://api.example.org/');
    expect(Api(custom).uri('/health').toString(), 'https://api.example.org/api/v1/health');
    emulator = false;
    expect(await apiBaseUrl(configured: ''), 'http://127.0.0.1:8000');
  });

  testWidgets('first launch saves Marathi and Account can switch to Hindi', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'token': 'token-1'});
    await openApp(tester);
    expect(find.text('English'), findsOneWidget);
    expect(find.text('हिन्दी'), findsOneWidget);
    expect(server.requests, isEmpty);
    await tester.tap(find.text('मराठी'));
    await tester.pumpAndSettle();
    expect(find.text('मुख्यपृष्ठ'), findsOneWidget);
    expect(find.text('बसस्थानकाजवळ खड्डे'), findsOneWidget);
    await tester.tap(find.text('माझ्या तक्रारी'));
    await tester.pumpAndSettle();
    expect(find.text('चालू (5)'), findsOneWidget);
    await tester.tap(find.byTooltip('खाते'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('बदला').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('हिन्दी'));
    await tester.pumpAndSettle();
    expect(find.text('खाता'), findsOneWidget);
    expect(find.text('नमूना शिकायतें'), findsOneWidget);
    await tester.tap(find.text('बस स्टैंड के पास गड्ढे'));
    await tester.pumpAndSettle();
    expect(find.text('टिप्पणियाँ (2)'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    app = AppState(Api('http://test', MockClient(server.answer)));
    await openApp(tester);
    expect(find.text('Choose your language'), findsNothing);
    expect(find.text('बस स्टैंड के पास गड्ढे'), findsOneWidget);
  });

  testWidgets('five sample threads share replies across Home, Mine and restart', (tester) async {
    await openApp(tester);
    const title = 'Potholes near the bus stand';
    expect(find.text('38'), findsOneWidget);
    await tester.tap(find.text(title));
    await tester.pumpAndSettle();
    expect(find.text('Comments (2)'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '  ');
    await tester.tap(find.byTooltip('Send'));
    await tester.pumpAndSettle();
    expect(find.text('Comments (2)'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '  Please check the crossing.  ');
    await tester.tap(find.byTooltip('Send'));
    await tester.pumpAndSettle();
    expect(find.text('Comments (3)'), findsOneWidget);
    expect(find.text('Please check the crossing.'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mine'));
    await tester.pumpAndSettle();
    expect(find.text('Current (5)'), findsOneWidget);
    expect(find.text('Comments (3)'), findsOneWidget);
    await tester.tap(find.text(title));
    await tester.pumpAndSettle();
    expect(find.text('Please check the crossing.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    app = AppState(Api('http://test', MockClient(server.answer)));
    await openApp(tester);
    await tester.tap(find.text(title));
    await tester.pumpAndSettle();
    expect(find.text('Please check the crossing.'), findsOneWidget);
    expect(server.requests.every((r) => r.method == 'GET'), isTrue);
  });

  Finder postScore(int score) =>
      find.descendant(of: find.byType(PostRow), matching: find.text('$score'));

  testWidgets('a solved problem is told once, with the question if it is fixed', (tester) async {
    server.mine = [
      {
        'complaint_id': 'HF-2026-9RT3BXNE',
        'category_code': 'c001',
        'category_label': 'Roads: Potholes / damaged roads',
        'status': 'under_review',
        'dispute_count': 0,
        'description': 'Deep potholes.',
        'location': 'Bhokar',
        'resolution_summary': null,
        'created_at': '2026-12-26T05:00:00Z',
        'updated_at': '2026-12-26T05:00:00Z',
        'updates': <Object>[],
      },
    ];
    await openApp(tester);
    expect(find.text('Your problem is solved'), findsNothing);

    server.mine.single.addAll({
      'status': 'resolution_proposed',
      'resolution_summary': 'Filled the potholes.',
      'updated_at': '2026-12-27T05:00:00Z',
    });
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.text('Your problem is solved'), findsOneWidget);
    await tester.tap(find.text('See what was done and answer'));
    await tester.pumpAndSettle();
    expect(find.text('Is the problem fixed?'), findsOneWidget);
    expect(find.text('Filled the potholes.'), findsOneWidget);

    // Closed without an answer: the same fix is not told again.
    await tester.tapAt(const Offset(20, 20));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.text('Your problem is solved'), findsNothing);
  });

  testWidgets('a vote shows at once, changes and can be removed', (tester) async {
    await openApp(tester);
    expect(find.text('Pipeline leakage'), findsOneWidget);
    expect(postScore(4), findsOneWidget);

    await tester.tap(find.byTooltip('Upvote'));
    await tester.pumpAndSettle();
    expect(postScore(5), findsOneWidget);
    await tester.tap(find.byTooltip('Downvote'));
    await tester.pumpAndSettle();
    expect(postScore(3), findsOneWidget);
    await tester.tap(find.byTooltip('Downvote'));
    await tester.pumpAndSettle();
    expect(postScore(4), findsOneWidget);
    expect(server.myVote, 0);
  });

  testWidgets('a refused vote is taken back with the reason', (tester) async {
    await openApp(tester);
    server.refuseVote = Completer();
    await tester.tap(find.byTooltip('Upvote'));
    await tester.pump();
    expect(postScore(5), findsOneWidget, reason: 'shown before the server answers');

    server.refuseVote!.complete('Voting has ended for this complaint.');
    await tester.pumpAndSettle();
    expect(postScore(4), findsOneWidget);
    expect(find.text('Voting has ended for this complaint.'), findsOneWidget);
  });

  testWidgets('an expired session returns to the first page and forgets the token', (tester) async {
    await openApp(tester);
    await tester.tap(find.text('Pipeline leakage'));
    await tester.pumpAndSettle();
    server.tokenExpired = true;
    await tester.tap(find.text('Upvote · 5'));
    await tester.pumpAndSettle();
    expect(find.text('Create account'), findsOneWidget);
    expect(await const FlutterSecureStorage().read(key: 'token'), isNull);
  });

  testWidgets('unreachable server at startup keeps the user signed in', (tester) async {
    server.offline = true;
    await openApp(tester);
    expect(find.text('Cannot reach TakrarSetu'), findsOneWidget);
    expect(find.text(ApiException.unreachable.message), findsOneWidget);
    server.offline = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Bhokar Town'), findsOneWidget);
  });

  testWidgets('sign in asks for a valid number, then for an area', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    server.area = null;
    await openApp(tester);
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, '12345');
    await tester.enterText(find.byType(TextField).last, 'secret-password');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Enter your 10-digit mobile number.'), findsOneWidget);
    expect(server.requests, isEmpty);

    await tester.enterText(find.byType(TextField).first, '98765 43210');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(jsonDecode(server.requests.first.body)['phone'], '9876543210');
    expect(app.session.isSignedIn, isTrue);
    expect(find.text('Welcome back'), findsNothing);
  });

  testWidgets('developer sign-in makes the test account when it is missing', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    server.hasAccount = false;
    await openApp(tester);
    await tester.tap(find.text('Developer sign-in'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Citizen 2'));
    await tester.pumpAndSettle();
    expect(find.text('Pipeline leakage'), findsOneWidget);
    expect(server.requests.take(2).map((r) => r.url.path.split('/').last), ['login', 'register']);
  });

  group('report', () {
    Future<void> openReportForm(WidgetTester tester) async {
      usePhone(tester);
      await app.session.restore();
      await tester.pumpWidget(
        MaterialApp(
          theme: appTheme(),
          builder: (_, child) => AppScope(app: app, child: child!),
          home: ReportScreen(
            takePhoto: (_) async =>
                SpotPhoto(_pixel, 19.219, 77.67, 7.6, DateTime.utc(2026, 12, 29, 5, 11)),
          ),
        ),
      );
    }

    Future<void> chooseCategory(WidgetTester tester, String name) async {
      await tester.tap(find.byType(InputDecorator).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text(name));
      await tester.pumpAndSettle();
    }

    testWidgets('needs a photo from the camera and shows the masked text', (tester) async {
      await openReportForm(tester);
      await chooseCategory(tester, 'Potholes / damaged roads');
      await tester.enterText(find.byType(TextField), 'Deep potholes. Call 98220 11223.');
      await tester.tap(find.text('Preview'));
      await tester.pumpAndSettle();
      expect(find.text('Take a photo of the problem.'), findsWidgets);

      await tester.tap(find.text('Take a photo'));
      await tester.pumpAndSettle();
      expect(find.text('Location saved'), findsOneWidget);
      await tester.tap(find.text('Preview'));
      await tester.pumpAndSettle();
      expect(find.text('Neighbours will see'), findsOneWidget);
      expect(find.text('Deep potholes. Call [number hidden].'), findsOneWidget);

      await tester.tap(find.text('Send complaint'));
      await tester.pumpAndSettle();
      expect(find.text('Your complaint is sent'), findsOneWidget);
      final sent = latin1.decode(
        server.requests.lastWhere((r) => r.url.path.endsWith('/complaints')).bodyBytes,
      );
      for (final part in ['19.219', '77.67', '2026-12-29T05:11:00.000Z', 'filename="photo.jpg"']) {
        expect(sent, contains(part));
      }
      expect(sent, matches(RegExp('name="is_public"\\s+true')));
    });

    testWidgets('a sensitive type locks sharing off and needs no photo', (tester) async {
      await openReportForm(tester);
      expect(tester.widget<SwitchListTile>(find.byType(SwitchListTile)).value, isTrue);
      await chooseCategory(tester, 'Women safety / harassment concern');

      final sharing = tester.widget<SwitchListTile>(find.byType(SwitchListTile));
      expect((sharing.value, sharing.onChanged), (false, null));
      expect(find.text('This stays confidential'), findsOneWidget);
      expect(find.text('Take a photo'), findsNothing);

      await tester.enterText(find.byType(TextField).first, 'A man follows women every evening.');
      await tester.enterText(find.byType(TextField).last, 'Near the old well');
      await tester.tap(find.text('Continue'));
      await tester.pumpAndSettle();
      expect(find.text('Only officers will see'), findsOneWidget);
      await tester.tap(find.text('Send complaint'));
      await tester.pumpAndSettle();
      final sent = latin1.decode(
        server.requests.lastWhere((r) => r.url.path.endsWith('/complaints')).bodyBytes,
      );
      expect(sent, matches(RegExp('name="is_public"\\s+false')));
      expect(sent, contains('Near the old well'));
      expect(sent, isNot(contains('filename')));
    });
  });

  test('dates and places read naturally', () {
    final now = DateTime(2026, 12, 29, 9);
    expect(ago(DateTime(2026, 12, 28, 23), now: now), 'Yesterday');
    expect(ago(DateTime(2026, 12, 26, 1), now: now), '3 days ago');
    expect(ago(DateTime(2026, 11, 2), now: now), '2 Nov 2026');
    expect(coordinates(19.219, 77.67), '19.2190° N, 77.6700° E');
    expect(coordinates(-1.5, -2), '1.5000° S, 2.0000° W');
  });

  test('every icon can be drawn', () {
    for (final glyph in Glyph.values) {
      final bounds = parsePath(glyph.path).getBounds();
      expect(bounds.left >= 0 && bounds.right <= 24, isTrue, reason: glyph.name);
    }
  });

  test('server errors become readable messages', () async {
    final api = Api(
      'http://test',
      MockClient((_) async => http.Response('<html>Bad gateway</html>', 502)),
    );
    await expectLater(
      api.get('/x'),
      throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('server'))),
    );
  });
}
