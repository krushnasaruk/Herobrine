import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:takrarsetu/api.dart';
import 'package:takrarsetu/format.dart';
import 'package:takrarsetu/main.dart';
import 'package:takrarsetu/models.dart';
import 'package:takrarsetu/language.dart';
import 'package:takrarsetu/screens/area.dart';
import 'package:takrarsetu/screens/camera.dart';
import 'package:takrarsetu/screens/fixed.dart';
import 'package:takrarsetu/screens/mine.dart';
import 'package:takrarsetu/screens/post.dart';
import 'package:takrarsetu/screens/report.dart';
import 'package:takrarsetu/screens/shell.dart';
import 'package:takrarsetu/screens/staff.dart';
import 'package:takrarsetu/screens/top.dart';
import 'package:takrarsetu/screens/welcome.dart';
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
  String status = 'under_review', caseStatus = 'under_review', staffRole = 'officer';
  String? fixedAt;
  bool hasPhoto = false, reviewPending = false;
  bool? myCheck;
  int? usualDays = 6;
  List<Map<String, dynamic>> evidence = [];
  Map<String, dynamic>? review;
  Map<String, dynamic>? detected;
  bool offline = false, tokenExpired = false, hasAccount = true, nameTaken = false;
  bool isPublic = false, ownPhoto = false, canShare = false;

  /// When set, votes wait for it and are then refused with its message.
  Completer<String>? refuseVote;

  Map<String, dynamic> get post => {
    'post_id': 'p1',
    'category_label': 'Water Supply: Pipeline leakage',
    'description': 'Water leaks near the bus stand.',
    'area_name': 'Bhokar Town',
    'department_name': 'Water Supply Department',
    'status': status,
    'created_at': '2026-12-26T05:00:00Z',
    'upvotes': upvotes,
    'downvotes': downvotes,
    'score': upvotes - downvotes,
    'my_vote': myVote,
    'is_own': false,
    'has_photo': hasPhoto,
    'fixed_at': fixedAt,
    'fix_yes': 3 + (myCheck == true ? 1 : 0),
    'fix_no': 1 + (myCheck == false ? 1 : 0),
    'my_fix_check': myCheck,
  };

  /// One roads case about 18 m from [near].
  Map<String, dynamic> get fieldCase => {
    'complaint_id': 'HF-2026-9RT3BXNE',
    'category_label': 'Roads: Potholes / damaged roads',
    'description': 'Deep potholes near the school.',
    'area_name': 'Bhokar Town',
    'status': caseStatus,
    'created_at': '2026-12-29T05:11:00Z',
    'due_at': '2026-12-30T05:11:00Z',
    'upvotes': 48,
    'latitude': 19.219,
    'longitude': 77.67,
    'is_protected': false,
    'review_pending': reviewPending,
  };

  /// Staff passwords in these tests are 'right' and 'temporary'. The ID token says which was used.
  http.Response _firebase(http.Request request) {
    expect(request.headers.keys.map((k) => k.toLowerCase()), isNot(contains('authorization')));
    if (request.url.path.endsWith(':sendOobCode')) return _json({});
    final {'email': String email, 'password': String password} =
        jsonDecode(request.body) as Map<String, dynamic>;
    final isStaff = email.endsWith('@staff.takrarsetu.invalid');
    final known = isStaff ? password == 'right' || password == 'temporary' : hasAccount;
    if (!known && !request.url.path.endsWith(':signUp')) {
      return _json({
        'error': {'message': 'INVALID_LOGIN_CREDENTIALS'},
      }, 400);
    }
    if (nameTaken && request.url.path.endsWith(':signUp')) {
      return _json({
        'error': {'message': 'EMAIL_EXISTS'},
      }, 400);
    }
    return _json({'idToken': isStaff ? password : 'citizen'});
  }

  Future<http.Response> answer(http.Request request) async {
    requests.add(request);
    if (offline) throw http.ClientException('no network');
    if (tokenExpired) return _json({'code': 'unauthenticated', 'message': 'Sign in.'}, 401);
    if (request.url.host == 'identitytoolkit.googleapis.com') return _firebase(request);
    final path = request.url.path.replaceFirst('/api/v1', '');
    switch (path) {
      case '/auth/firebase' when jsonDecode(request.body)['id_token'] == 'citizen':
        return _json({'access_token': 'token-1'});
      case '/citizen/profile':
        return _json({'area': area});
      case '/citizen/complaints':
        return _json({'items': mine});
      case '/citizen/complaints/HF-2026-9RT3BXNE' when mine.isNotEmpty:
        return _json(mine.single);
      case '/citizen/complaints/HF-2026-9RT3BXNE/community' when mine.isNotEmpty:
        return _json({
          'is_public': isPublic,
          'has_photo': ownPhoto,
          'can_share': canShare,
          'upvotes': 0,
          'downvotes': 0,
          'fix_yes': 0,
          'fix_no': 0,
        });
      case '/citizen/complaints/HF-2026-9RT3BXNE/publish':
        isPublic = true;
        return http.Response('', 204);
      case '/citizen/complaints/HF-2026-9RT3BXNE/photo' when request.method == 'POST':
        ownPhoto = true;
        return http.Response('', 204);
      case '/community/area-feed':
        final isFixed = fixedAt != null;
        final wanted = (request.url.queryParameters['sort'] == 'fixed') == isFixed;
        return _json({
          'items': [if (wanted) post],
        });
      case '/community/area-summary':
        return _json({
          'fixed_this_month': 12,
          'usual_days': usualDays,
          'waiting': 9,
          'new_this_week': 4,
          'fixed_this_week': 3,
        });
      case '/community/posts/p1/fix-check':
        myCheck = jsonDecode(request.body)['fixed'];
        return _json(post);
      case '/citizen/detect-area':
        return _json({'area': detected});
      case '/citizen/profile/area':
        area = detected;
        return _json({'area': area});
      case '/hierarchy/units':
        return _json({
          'items': [
            if (request.url.queryParameters['unit_type'] == 'taluka')
              {'id': 't1', 'name': 'Bhokar Taluka', 'unit_type': 'taluka'},
            if (request.url.queryParameters['unit_type'] == 'urban_local_body')
              {'id': 'u1', 'name': 'Sample Town', 'unit_type': 'urban_local_body'},
            if (request.url.queryParameters['parent_id'] == 'u1')
              {'id': 'w1', 'name': 'Sample Ward', 'unit_type': 'ward'},
          ],
        });
      case '/auth/firebase' when jsonDecode(request.body)['id_token'] == 'temporary':
        return _json({'code': 'password_change_required', 'message': 'Choose your own.'}, 403);
      case '/auth/staff/password':
        return _json({'access_token': 'staff-1', 'actor_id': 'dev.officer', 'role': 'officer'});
      case '/auth/firebase':
        return _json({
          'access_token': 'staff-1',
          'actor_id': 'OFF-ROADS-01',
          'role': staffRole,
          'department_code': 'd001',
        });
      case '/staff/field-work':
        return _json({
          'department_name': 'Public Works Department',
          'items': [fieldCase],
        });
      case '/staff/complaints/HF-2026-9RT3BXNE/execution':
        return _json({'available': true, 'evidence': evidence, 'latest_review': review});
      case '/complaints/HF-2026-9RT3BXNE/status':
        caseStatus = 'under_review';
        return _json({});
      case '/staff/complaints/HF-2026-9RT3BXNE/completion':
        return _json({'review_id': 'r1'}, 201);
      case '/staff/complaints/HF-2026-9RT3BXNE/execution/reviews/r1/decision':
        return _json({'review_id': 'r1'});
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
    // A phone whose location is switched off.
    TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('flutter.baseflow.com/geolocator'),
      (call) async => switch (call.method) {
        'isLocationServiceEnabled' => false,
        'checkPermission' => 0,
        _ => null,
      },
    );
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

  testWidgets('the first page asks who you are and keeps the chosen language', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    await openApp(tester);
    expect(find.text('I am a citizen'), findsOneWidget);
    expect(find.text('I am an officer'), findsOneWidget);
    expect(server.requests, isEmpty);
    await tester.tap(find.text('मराठी'));
    await tester.pumpAndSettle();
    expect(find.text('मी नागरिक आहे'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    app = AppState(Api('http://test', MockClient(server.answer)));
    await openApp(tester);
    expect(find.text('मी अधिकारी आहे'), findsOneWidget);
  });

  testWidgets('Account changes the language of every page', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'token': 'token-1', 'language': 'mr'});
    await openApp(tester);
    expect(find.text('मुख्यपृष्ठ'), findsOneWidget);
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

  /// The card is below the area's numbers.
  Future<void> showCard(WidgetTester tester) async {
    await tester.dragUntilVisible(
      find.textContaining('Downvote'),
      find.byType(CustomScrollView),
      const Offset(0, -200),
    );
    await tester.pumpAndSettle();
  }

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
    await showCard(tester);
    await tester.tap(find.text('Upvote · 5'));
    await tester.pumpAndSettle();
    expect(find.text('Upvoted · 6'), findsOneWidget);
    await tester.tap(find.text('Downvote · 1'));
    await tester.pumpAndSettle();
    expect(find.text('Upvote · 5'), findsOneWidget);
    await tester.tap(find.text('Downvoted · 2'));
    await tester.pumpAndSettle();
    expect(find.text('Downvote · 1'), findsOneWidget);
    expect(server.myVote, 0);
  });

  testWidgets('a refused vote is taken back with the reason', (tester) async {
    await openApp(tester);
    await showCard(tester);
    server.refuseVote = Completer();
    await tester.tap(find.text('Upvote · 5'));
    await tester.pump();
    expect(find.text('Upvoted · 6'), findsOneWidget, reason: 'shown before the server answers');

    server.refuseVote!.complete('Voting has ended for this complaint.');
    await tester.pumpAndSettle();
    expect(find.text('Upvote · 5'), findsOneWidget);
    expect(find.text('Voting has ended for this complaint.'), findsOneWidget);
  });

  testWidgets('Home shows the numbers and says when there is not enough data', (tester) async {
    await openApp(tester);
    expect(find.text('12'), findsOneWidget);
    expect(find.text('6 days'), findsOneWidget);
    expect(find.text('9'), findsOneWidget);
    expect(find.text('4 new, 3 fixed, 9 still waiting.'), findsOneWidget);
    server.usualDays = null;
    await tester.runAsync(app.feed.refreshHome);
    await tester.pumpAndSettle();
    expect(find.text('Usual time: not enough data'), findsOneWidget);
  });

  testWidgets('a confirmed fix shows its days and who supported it', (tester) async {
    server
      ..status = 'resolved'
      ..fixedAt = '2026-12-29T05:00:00Z'
      ..myVote = 1;
    await openApp(tester);
    await tester.tap(find.text('See all'));
    await tester.pumpAndSettle();
    expect(find.text('Fixed in 3 days'), findsWidgets);
    expect(find.text('You and 4 neighbours supported this'), findsOneWidget);
    await tester.tap(find.text('Pipeline leakage').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Not fixed'));
    await tester.pumpAndSettle();
    expect(server.myCheck, isFalse);
    expect(find.text('Neighbours: 3 say fixed, 2 say not fixed'), findsOneWidget);
    await tester.tap(find.text('Not fixed'));
    await tester.pumpAndSettle();
    expect(server.myCheck, isNull, reason: 'the same answer again removes it');
  });

  testWidgets('an expired session returns to the first page and forgets the token', (tester) async {
    await openApp(tester);
    await showCard(tester);
    await tester.ensureVisible(find.text('Pipeline leakage'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Pipeline leakage'));
    await tester.pumpAndSettle();
    server.tokenExpired = true;
    await tester.tap(find.text('Upvote · 5'));
    await tester.pumpAndSettle();
    expect(find.text('I am a citizen'), findsOneWidget);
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

  testWidgets('sign in takes a username or an email address, then asks for an area', (
    tester,
  ) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    server.area = null;
    await openApp(tester);
    await tester.tap(find.text('I am a citizen'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'secret-password');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Enter your username.'), findsOneWidget);
    expect(server.requests, isEmpty);

    server.hasAccount = false;
    await tester.enterText(find.byType(TextField).first, ' Asha.Patil ');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('The username or password is wrong.'), findsOneWidget);
    expect(
      jsonDecode(server.requests.single.body)['email'],
      'asha.patil@citizen.takrarsetu.invalid',
    );

    server
      ..hasAccount = true
      ..requests.clear();
    await tester.enterText(find.byType(TextField).first, ' asha@example.org ');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(jsonDecode(server.requests.first.body)['email'], 'asha@example.org');
    expect(jsonDecode(server.requests[1].body), {'id_token': 'citizen'});
    expect(app.session.isSignedIn, isTrue);
    expect(find.text('Welcome back'), findsNothing);
  });

  testWidgets('a new account needs a username and a mobile number', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    await openApp(tester);
    await tester.tap(find.text('I am a citizen'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Create an account'));
    await tester.pumpAndSettle();

    Future<void> create(String username, String phone) async {
      await tester.enterText(find.byType(TextField).at(0), username);
      await tester.enterText(find.byType(TextField).at(1), phone);
      await tester.enterText(find.byType(TextField).at(2), 'secret-password');
      await tester.tap(find.text('Create account'));
      await tester.pumpAndSettle();
    }

    await create('asha..patil', '12345');
    expect(find.textContaining('Use 3 to 32 English letters'), findsOneWidget);
    expect(find.text('Enter your 10-digit mobile number.'), findsOneWidget);
    expect(server.requests, isEmpty);

    // Somebody else has the name: their password is not this one.
    server
      ..nameTaken = true
      ..hasAccount = false;
    await create('asha', '98220 11223');
    expect(find.textContaining('This username is taken.'), findsOneWidget);
    expect(app.session.isSignedIn, isFalse);

    // The same person comes back after a sign-up that was cut off.
    server
      ..hasAccount = true
      ..requests.clear();
    await create('asha', '98220 11223');
    final opened = server.requests.firstWhere((r) => r.url.path.endsWith('/auth/firebase'));
    expect(jsonDecode(opened.body), {'id_token': 'citizen', 'phone': '9822011223'});
    expect(app.session.isSignedIn, isTrue);
  });

  testWidgets('a forgotten password of a username cannot get a link', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    await openApp(tester);
    await tester.tap(find.text('I am a citizen'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'asha');
    await tester.ensureVisible(find.text('Forgot your password?'));
    await tester.tap(find.text('Forgot your password?'));
    await tester.pumpAndSettle();
    expect(server.requests, isEmpty);
    expect(find.textContaining('Ask the TakrarSetu team'), findsOneWidget);
  });

  testWidgets('a forgotten password gets a link by email', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    await openApp(tester);
    await tester.tap(find.text('I am a citizen'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'asha@example.org');
    await tester.ensureVisible(find.text('Forgot your password?'));
    await tester.tap(find.text('Forgot your password?'));
    await tester.pumpAndSettle();
    expect(jsonDecode(server.requests.single.body), {
      'requestType': 'PASSWORD_RESET',
      'email': 'asha@example.org',
    });
    expect(find.textContaining('we sent it a link'), findsOneWidget);
  });

  testWidgets('developer sign-in makes the test account with its number', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'language': 'en'});
    await openApp(tester);
    await tester.tap(find.text('Developer sign-in'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Citizen 2'));
    await tester.pumpAndSettle();
    expect(find.text('Bhokar Town'), findsOneWidget);
    expect(server.requests.first.url.path, endsWith('accounts:signUp'));
    expect(jsonDecode(server.requests[1].body)['phone'], '9000000002');
  });

  Widget inApp(Widget home, {double textScale = 1, String language = 'en'}) => MaterialApp(
    theme: appTheme(),
    locale: Locale(language),
    supportedLocales: [for (final code in languages.keys) Locale(code)],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
      child: AppScope(app: app, child: child!),
    ),
    home: home,
  );

  testWidgets('the village is found from the phone and saved with one tap', (tester) async {
    usePhone(tester);
    server.detected = {
      'unit_id': 'u2',
      'name': 'Takli',
      'unit_type': 'village',
      'parent_name': 'Umri Taluka',
    };
    await app.session.restore();
    Future<PhonePlace?> phone() async => (names: ['Takli', 'Umri'], district: 'Nanded');
    await tester.pumpWidget(inApp(AreaScreen(findPlace: phone)));
    await tester.pumpAndSettle();
    expect(find.text('Takli'), findsOneWidget);
    expect(find.text('Taluka or municipal body'), findsNothing, reason: 'no list to go through');
    final asked = server.requests.lastWhere((r) => r.url.path.endsWith('/detect-area'));
    expect(jsonDecode(asked.body), {
      'places': ['Takli', 'Umri'],
      'district': 'Nanded',
    });
    await tester.tap(find.text('Save my area'));
    await tester.pumpAndSettle();
    expect(app.session.profile!.area!.name, 'Takli');
  });

  testWidgets('without a position the user chooses from the list', (tester) async {
    usePhone(tester);
    await app.session.restore();
    await tester.pumpWidget(inApp(AreaScreen(findPlace: () async => null)));
    await tester.pumpAndSettle();
    expect(find.text('We could not find your village'), findsOneWidget);
    expect(find.text('Choose from the list'), findsOneWidget);
    await tester.tap(find.text('Choose from the list'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sample Town').last);
    await tester.pumpAndSettle();
    expect(find.text('Sample Ward'), findsOneWidget);
    expect(find.text('All of Sample Town'), findsOneWidget);
    final save = tester.widget<BusyButton>(find.byType(BusyButton));
    expect(save.onPressed, isNull);
  });

  group('staff', () {
    Future<void> signIn(WidgetTester tester, String role) async {
      FlutterSecureStorage.setMockInitialValues({'language': 'en'});
      server.staffRole = role;
      await openApp(tester);
      await tester.tap(find.text('I am an officer'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'officer_roads');
      await tester.enterText(find.byType(TextField).last, 'right');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
    }

    testWidgets('an officer signs in, stays signed in, and cannot review', (tester) async {
      await signIn(tester, 'officer');
      expect(find.text('My work'), findsOneWidget);
      expect(find.text('Public Works Department'), findsOneWidget);
      expect(find.text('Potholes / damaged roads'), findsOneWidget);
      expect(find.text('To check'), findsNothing);

      await tester.pumpWidget(const SizedBox());
      app = AppState(Api('http://test', MockClient(server.answer)));
      await openApp(tester);
      expect(find.text('My work'), findsOneWidget);
      expect(server.requests.any((r) => r.url.path.endsWith('/citizen/profile')), isFalse);

      server.tokenExpired = true;
      await tester.fling(find.text('My work'), const Offset(0, 400), 1000);
      await tester.pumpAndSettle();
      expect(find.text('I am an officer'), findsOneWidget);
      expect(await const FlutterSecureStorage().read(key: 'staff'), isNull);
    });

    testWidgets('a temporary password must be replaced first', (tester) async {
      FlutterSecureStorage.setMockInitialValues({'language': 'en'});
      await openApp(tester);
      await tester.tap(find.text('I am an officer'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'dev.officer');
      await tester.enterText(find.byType(TextField).last, 'temporary');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(find.text('Choose your own password'), findsOneWidget);
      expect(app.session.isSignedIn, isFalse);

      await tester.enterText(find.byType(TextField).first, 'my own words');
      await tester.enterText(find.byType(TextField).last, 'something else');
      await tester.tap(find.text('Save and sign in'));
      await tester.pumpAndSettle();
      expect(find.text('The two passwords are not the same.'), findsOneWidget);

      await tester.enterText(find.byType(TextField).last, 'my own words');
      await tester.tap(find.text('Save and sign in'));
      await tester.pumpAndSettle();
      expect(find.text('My work'), findsOneWidget);
      final sent = server.requests.lastWhere((r) => r.url.path.endsWith('/auth/staff/password'));
      expect(jsonDecode(sent.body), {'id_token': 'temporary', 'new_password': 'my own words'});
    });

    testWidgets('a wrong staff password is explained', (tester) async {
      FlutterSecureStorage.setMockInitialValues({'language': 'en'});
      await openApp(tester);
      await tester.tap(find.text('I am an officer'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'officer_roads');
      await tester.enterText(find.byType(TextField).last, 'wrong');
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(find.text('The username or password is wrong.'), findsOneWidget);
      expect(app.session.isSignedIn, isFalse);
    });

    testWidgets('finished work is sent with its photo, place and note', (tester) async {
      usePhone(tester);
      server.caseStatus = 'awaiting_review';
      final photo = SpotPhoto(_pixel, 19.21914, 77.67009, 6, DateTime.utc(2027, 1, 2, 10, 50));
      await tester.pumpWidget(
        inApp(CaseScreen(FieldCase.fromJson(server.fieldCase), takePhoto: (_, _) async => photo)),
      );
      await tester.pumpAndSettle();
      expect(find.text('Work is finished: take photo'), findsNothing);
      await tester.tap(find.text('Start work'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Work is finished: take photo'));
      await tester.pumpAndSettle();
      expect(find.text('Taken 18 m from the reported photo'), findsOneWidget);
      await tester.tap(find.widgetWithText(BusyButton, 'Submit as completed'));
      await tester.pumpAndSettle();
      expect(find.text('Write at least 5 characters.'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Filled the potholes.');
      await tester.tap(find.widgetWithText(BusyButton, 'Submit as completed'));
      await tester.pumpAndSettle();
      expect(find.text('Sent for checking'), findsOneWidget);
      final sent = latin1.decode(
        server.requests.lastWhere((r) => r.url.path.endsWith('/completion')).bodyBytes,
      );
      for (final part in ['19.21914', '77.67009', '2027-01-02T10:50:00.000Z', 'Filled the']) {
        expect(sent, contains(part));
      }
      expect(
        sent,
        matches(RegExp(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')),
      );
    });

    testWidgets('a supervisor compares both photos and decides', (tester) async {
      server
        ..reviewPending = true
        ..evidence = [
          {'evidence_id': 'e1', 'role': 'repair_before'},
          {
            'evidence_id': 'e2',
            'role': 'repair_after',
            'verification': {
              'distance_m': 18.2,
              'capture': {'captured_at': '2027-01-02T10:50:00Z'},
            },
          },
        ]
        ..review = {
          'review_id': 'r1',
          'decision': null,
          'submitted_by': 'OFF-OTHER',
          'resolution_summary': 'Filled the potholes.',
          'evidence_ids': ['e1', 'e2'],
        };
      await signIn(tester, 'supervisor');
      expect(find.text('No open cases. Well done.'), findsOneWidget);
      await tester.tap(find.text('To check'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Potholes / damaged roads'));
      await tester.pumpAndSettle();
      final photoSwitch = find.byType(SwitchListTile);
      await tester.scrollUntilVisible(photoSwitch, 200, scrollable: find.byType(Scrollable).last);
      await tester.pumpAndSettle();
      expect(tester.widget<SwitchListTile>(photoSwitch).value, isFalse);
      await tester.tap(photoSwitch);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Approve, ask the citizen'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'Looks the same.');
      await tester.tap(find.text('Approve, ask the citizen').last);
      await tester.pumpAndSettle();
      final decided = server.requests.lastWhere((r) => r.url.path.endsWith('/decision'));
      expect(jsonDecode(decided.body), {
        'decision': 'approved',
        'remarks': 'Looks the same.',
        'photo_may_be_public': true,
      });
    });

    testWidgets('nobody checks their own work', (tester) async {
      usePhone(tester);
      server.review = {
        'review_id': 'r1',
        'decision': null,
        'submitted_by': 'OFF-ROADS-01',
        'resolution_summary': 'Filled the potholes.',
        'evidence_ids': <String>[],
      };
      await app.session.signInStaff('supervisor_roads', 'right');
      await tester.pumpWidget(inApp(ReviewScreen(FieldCase.fromJson(server.fieldCase))));
      await tester.pumpAndSettle();
      expect(find.text('You sent this work, so another supervisor must check it.'), findsOneWidget);
      expect(find.text('Approve, ask the citizen'), findsNothing);
    });

    test('100 m from the reported photo is the limit', () {
      final target = FieldCase.fromJson(server.fieldCase);
      expect(distanceTo(target, 19.21914, 77.67009), closeTo(18, 1));
      expect(distanceTo(target, 19.2199, 77.67)! > maxCompletionDistance, isTrue);
      final unknown = FieldCase.fromJson({
        ...server.fieldCase,
        'latitude': null,
        'longitude': null,
      });
      expect(distanceTo(unknown, 19.2, 77.6), isNull);
    });
  });

  // An overflow fails the test by itself.
  for (final (language, scale) in [('mr', 1.0), ('hi', 1.0), ('en', 1.6), ('mr', 1.6)]) {
    testWidgets('pages fit in $language with letters at $scale', (tester) async {
      usePhone(tester);
      server.hasPhoto = true;
      await app.session.restore();
      final post = Post.fromJson({...server.post, 'status': 'resolution_proposed'});
      final target = FieldCase.fromJson(server.fieldCase);
      final photo = SpotPhoto(_pixel, 19.21914, 77.67009, 6, DateTime.utc(2027, 1, 2, 10, 50));
      app.feed.posts['p1'] = post;
      server.status = 'resolution_proposed';
      for (final page in [
        const WelcomeScreen(),
        const SignInScreen(isNew: true),
        const StaffSignInScreen(),
        AreaScreen(findPlace: () async => null),
        const ShellScreen(),
        const PostScreen('p1'),
        const FixedScreen(),
        const TopScreen(),
        CheckPhotoScreen(photo),
        CaseScreen(target),
        CompletionScreen(target, photo),
        SubmittedScreen(target, photo),
      ]) {
        await tester.pumpWidget(
          KeyedSubtree(
            key: ValueKey(page.runtimeType),
            child: inApp(
              Material(child: page),
              textScale: scale,
              language: language,
            ),
          ),
        );
        await tester.pump(const Duration(seconds: 1));
        await tester.pump(const Duration(seconds: 1));
      }
    });
  }

  testWidgets('a complaint made by phone call gets a photo and is posted', (tester) async {
    usePhone(tester);
    server
      ..canShare = true
      ..mine = [
        {
          'complaint_id': 'HF-2026-9RT3BXNE',
          'category_code': 'c001',
          'category_label': 'Roads: Potholes / damaged roads',
          'description': 'Deep potholes. Call 98220 11223.',
          'location': 'Bhokar Town',
          'dispute_count': 0,
          'status': 'under_review',
          'created_at': '2026-12-29T05:11:00Z',
          'updated_at': '2026-12-29T05:11:00Z',
        },
      ];
    await app.session.restore();
    await tester.pumpWidget(
      inApp(
        ComplaintScreen(
          'HF-2026-9RT3BXNE',
          takePhoto: (_) async =>
              SpotPhoto(_pixel, 19.219, 77.67, 7.6, DateTime.utc(2026, 12, 29, 5, 11)),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Post to public'));
    await tester.tap(find.text('Post to public'));
    await tester.pumpAndSettle();
    expect(find.text('Deep potholes. Call [number hidden].'), findsOneWidget);
    await tester.tap(find.text('Keep it private'));
    await tester.pumpAndSettle();
    expect(server.isPublic, isFalse);

    await tester.tap(find.text('Post to public'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Post to public').last);
    await tester.pumpAndSettle();
    expect(server.isPublic, isTrue);
    expect(find.text('Post to public'), findsNothing);
    expect(find.text('Neighbours will see this photo.'), findsOneWidget);

    await tester.tap(find.text('Attach photo'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    final sent = latin1.decode(
      server.requests
          .lastWhere((r) => r.url.path.endsWith('/photo') && r.method == 'POST')
          .bodyBytes,
    );
    for (final part in ['19.219', '77.67', '2026-12-29T05:11:00.000Z', 'filename="photo.jpg"']) {
      expect(sent, contains(part));
    }
    expect(find.text('Attach photo'), findsNothing);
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
    expect(coordinates(19.219, 77.67), '19.21900° N, 77.67000° E');
    expect(coordinates(-1.5, -2), '1.50000° S, 2.00000° W');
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
