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
  static const _key = 'token';

  final Api api;
  Profile? profile;
  SampleThreads? samples;
  bool ready = false;

  /// Set when the app starts with a saved token but cannot reach the server.
  ApiException? startError;

  bool get isSignedIn => api.token != null;

  Future<void> restore() async {
    startError = null;
    try {
      api.token ??= await _storage.read(key: _key);
      if (api.token != null) await _loadProfile();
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

  Future<void> signIn(String phone, String password) => _open('login', phone, password);

  Future<void> register(String phone, String password) => _open('register', phone, password);

  Future<void> _open(String action, String phone, String password) async {
    final answer = await api.post('/auth/citizen/$action', {'phone': phone, 'password': password});
    api.token = answer['access_token'] as String;
    await _storage.write(key: _key, value: api.token);
    await _loadProfile();
    notifyListeners();
  }

  Future<void> _loadProfile() async {
    final user = Profile.fromJson(await api.get('/citizen/profile'));
    if (kDebugMode) {
      final threads = SampleThreads(api.baseUrl, user.phone);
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
    samples = null;
    startError = null;
    notifyListeners();
    await _storage.delete(key: _key);
  }
}

enum FeedSort { newest, top }

/// One loaded list of the feed.
class FeedPage {
  List<String> ids = [];
  bool loading = false, loaded = false, hasMore = true;
  ApiException? error;
}

/// The area feed. Both lists share one copy of each post, so a vote shows everywhere at once.
class Feed extends ChangeNotifier {
  Feed(this.api);

  static const _pageSize = 20;

  final Api api;
  final posts = <String, Post>{};
  final _voting = <String>{};
  var _pages = {for (final s in FeedSort.values) s: FeedPage()};

  FeedPage page(FeedSort sort) => _pages[sort]!;

  /// Forget everything, for example after the area changed.
  void clear() {
    posts.clear();
    _pages = {for (final s in FeedSort.values) s: FeedPage()};
    notifyListeners();
  }

  Future<void> refresh(FeedSort sort) => _load(sort, fromStart: true);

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
        'sort': sort == FeedSort.top ? 'top' : 'new',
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
