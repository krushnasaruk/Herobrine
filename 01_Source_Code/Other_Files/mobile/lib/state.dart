import 'dart:convert';

import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api.dart';
import 'language.dart';
import 'models.dart';
import 'samples.dart';

/// The signed-in account. The token is kept in the phone's encrypted storage.
class Session extends ChangeNotifier {
  Session(this.api) {
    api.onExpired = signOut;
  }

  static const _storage = FlutterSecureStorage();
  static const _key = 'token', _staffKey = 'staff';

  final Api api;
  Profile? profile;

  /// Set when an officer or supervisor is signed in, instead of [profile].
  Staff? staff;
  SampleThreads? samples;
  bool ready = false;

  /// Set when the app starts with a saved token but cannot reach the server.
  ApiException? startError;

  bool get isSignedIn => api.token != null;

  Future<void> restore() async {
    startError = null;
    try {
      api.token ??= await _storage.read(key: _key);
      final saved = await _storage.read(key: _staffKey);
      if (saved != null) staff = Staff.fromJson(jsonDecode(saved) as Map<String, dynamic>);
      if (api.token != null && staff == null) await _loadProfile();
    } on PlatformException {
      // The saved key cannot be read on this phone any more, so sign in again.
      api.token = null;
    } on ApiException catch (e) {
      if (e.status == 403) {
        await signOut();
      } else if (api.token != null) {
        startError = e;
      }
    }
    ready = true;
    notifyListeners();
  }

  /// Firebase knows only email addresses. An account of the website signs in with its own.
  static String _address(String name) =>
      name.contains('@') ? name : '${name.toLowerCase()}@citizen.takrarsetu.invalid';

  Future<void> signIn(String name, String password) async =>
      _open(await api.firebaseToken(_address(name), password));

  /// Also finishes a sign-up that stopped after Firebase had made the account.
  Future<void> register(String username, String password, String phone) async {
    final email = _address(username);
    String idToken;
    try {
      idToken = await api.firebaseToken(email, password, isNew: true);
    } on ApiException catch (taken) {
      if (taken.code != 'username_taken') rethrow;
      try {
        idToken = await api.firebaseToken(email, password);
      } on ApiException catch (e) {
        throw e.code == 'invalid_credentials' ? taken : e;
      }
    }
    await _open(idToken, phone: phone);
  }

  Future<void> _open(String idToken, {String? phone}) async {
    final answer = await api.post('/auth/firebase', {'id_token': idToken, 'phone': ?phone});
    api.token = answer['access_token'] as String;
    await _storage.write(key: _key, value: api.token);
    await _loadProfile();
    notifyListeners();
  }

  /// With [newPassword], it replaces the temporary one that the level above gave.
  Future<void> signInStaff(String username, String password, {String? newPassword}) async {
    // The server makes the same address for a staff username (firebase_identity.py).
    final email = '${username.toLowerCase()}@staff.takrarsetu.invalid';
    final idToken = await api.firebaseToken(email, password);
    final answer = newPassword == null
        ? await api.post('/auth/firebase', {'id_token': idToken})
        : await api.post('/auth/staff/password', {
            'id_token': idToken,
            'new_password': newPassword,
          });
    final person = Staff.fromJson(answer);
    await _storage.write(key: _staffKey, value: jsonEncode(person.toJson()));
    api.token = answer['access_token'] as String;
    await _storage.write(key: _key, value: api.token);
    staff = person;
    notifyListeners();
  }

  Future<void> _loadProfile() async {
    final user = Profile.fromJson(await api.get('/citizen/profile'));
    if (kDebugMode) {
      final threads = SampleThreads(api.baseUrl);
      try {
        await threads.load();
        samples = threads;
      } on PlatformException {
        // A storage error in the demo must not prevent access to real complaints.
        samples = null;
      } on FormatException {
        samples = null;
      }
    }
    profile = user;
  }

  Future<void> setArea(String unitId) async {
    profile = Profile.fromJson(await api.put('/citizen/profile/area', {'unit_id': unitId}));
    notifyListeners();
  }

  Future<void> signOut() async {
    api.token = null;
    profile = null;
    staff = null;
    samples = null;
    startError = null;
    notifyListeners();
    await _storage.delete(key: _key);
    await _storage.delete(key: _staffKey);
  }
}

enum FeedSort { waiting, top, fixed }

/// One loaded list of the feed.
class FeedPage {
  List<String> ids = [];
  bool loading = false, loaded = false, hasMore = true;
  ApiException? error;
}

/// The area feed. All lists share one copy of each post, so a vote shows everywhere at once.
class Feed extends ChangeNotifier {
  Feed(this.api);

  static const _pageSize = 20;

  final Api api;
  final posts = <String, Post>{};
  final _voting = <String>{};
  var _pages = {for (final s in FeedSort.values) s: FeedPage()};

  /// Null until loaded, or when the server could not count.
  AreaSummary? summary;

  FeedPage page(FeedSort sort) => _pages[sort]!;

  /// Forget everything, for example after the area changed.
  void clear() {
    posts.clear();
    summary = null;
    _pages = {for (final s in FeedSort.values) s: FeedPage()};
    notifyListeners();
  }

  Future<void> refresh(FeedSort sort) => _load(sort, fromStart: true);

  /// Everything on the Home page.
  Future<void> refreshHome() =>
      Future.wait([_loadSummary(), for (final sort in FeedSort.values) refresh(sort)]);

  Future<void> _loadSummary() async {
    final pages = _pages;
    try {
      final loaded = AreaSummary.fromJson(await api.get('/community/area-summary'));
      if (pages != _pages) return;
      summary = loaded;
      notifyListeners();
    } on ApiException {
      // The lists below show the problem and offer a retry.
    }
  }

  Future<void> loadMore(FeedSort sort) async {
    if (page(sort).hasMore && page(sort).error == null) await _load(sort, fromStart: false);
  }

  Future<void> _load(FeedSort sort, {required bool fromStart}) async {
    final target = page(sort);
    if (target.loading) return;
    target
      ..loading = true
      ..error = null;
    notifyListeners();
    try {
      final answer = await api.get('/community/area-feed', {
        'sort': sort.name,
        'limit': '$_pageSize',
        'offset': '${fromStart ? 0 : target.ids.length}',
      });
      if (target != page(sort)) return;
      final loaded = [for (final item in answer['items']) Post.fromJson(item)];
      for (final post in loaded) {
        if (!_voting.contains(post.id)) posts[post.id] = post;
      }
      // A new post moves the others down, so a page can repeat one that is already listed.
      target
        ..ids = {if (!fromStart) ...target.ids, for (final post in loaded) post.id}.toList()
        ..hasMore = loaded.length == _pageSize
        ..loaded = true;
    } on ApiException catch (e) {
      target.error = e;
    } finally {
      target.loading = false;
      if (target == page(sort)) notifyListeners();
    }
  }

  /// Saves a neighbour's answer to "Is it really fixed?". Returns the reason if it failed.
  Future<String?> checkFix(Post post, bool? fixed) async {
    try {
      posts[post.id] = Post.fromJson(
        await api.put('/community/posts/${post.id}/fix-check', {'fixed': fixed}),
      );
      notifyListeners();
      return null;
    } on ApiException catch (e) {
      return e.message;
    }
  }

  /// Shows the vote at once and takes it back if the server refuses it. Returns the reason.
  Future<String?> vote(Post post, int value) async {
    if (!_voting.add(post.id)) return null;
    final pages = _pages;
    posts[post.id] = post.withVote(value);
    notifyListeners();
    Post result = post;
    String? problem;
    try {
      result = Post.fromJson(await api.put('/community/posts/${post.id}/vote', {'value': value}));
    } on ApiException catch (e) {
      problem = e.message;
    }
    _voting.remove(post.id);
    if (pages == _pages) {
      posts[post.id] = result;
      notifyListeners();
    }
    return problem;
  }
}

/// Everything the screens share.
class AppState {
  AppState(this.api) : session = Session(api), feed = Feed(api);

  final Api api;
  final Session session;
  final Feed feed;
  final language = LanguagePreference();
  final tab = ValueNotifier(0);
  List<Category>? _categories;

  Future<List<Category>> categories() async => _categories ??= [
    for (final c in (await api.get('/categories', {'limit': '200'}))['items']) Category.fromJson(c),
  ];
}

class AppScope extends InheritedWidget {
  const AppScope({super.key, required this.app, required super.child});

  final AppState app;

  static AppState of(BuildContext context) =>
      context.getInheritedWidgetOfExactType<AppScope>()!.app;

  @override
  bool updateShouldNotify(AppScope oldWidget) => false;
}
