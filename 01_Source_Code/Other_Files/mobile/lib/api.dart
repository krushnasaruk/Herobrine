import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// A failed request, with a message that can be shown to the user.
class ApiException implements Exception {
  const ApiException(this.status, this.code, this.message);

  static const unreachable = ApiException(
    0,
    'server_unreachable',
    'Check your connection and try again. The TakrarSetu server may be unavailable.',
  );

  final int status;
  final String code, message;

  @override
  String toString() => '$status $code';
}

// Public: it names the Firebase project and gives no access to it. The website uses the same one.
const _firebaseKey = 'AIzaSyDEsjQyMHpXb9Chg36H7BOBhA0bjVxTIlc';

/// Talks to the TakrarSetu server, and to Firebase for passwords.
class Api {
  Api(String baseUrl, [http.Client? client])
    : baseUrl = baseUrl.trim().replaceFirst(RegExp(r'/+$'), ''),
      _client = client ?? http.Client();

  final String baseUrl;
  final http.Client _client;
  String? token;

  /// Called when the server no longer accepts the token.
  void Function()? onExpired;

  Map<String, String> get authHeaders => {if (token != null) 'Authorization': 'Bearer $token'};

  Uri uri(String path, [Map<String, String>? query]) =>
      Uri.parse('$baseUrl/api/v1$path').replace(queryParameters: query);

  Future<dynamic> get(String path, [Map<String, String>? query]) =>
      send(http.Request('GET', uri(path, query)));

  Future<dynamic> put(String path, Object body) => _withBody('PUT', path, body);

  Future<dynamic> post(String path, [Object body = const <String, Object>{}]) =>
      _withBody('POST', path, body);

  Future<dynamic> _withBody(String method, String path, Object body) => send(
    http.Request(method, uri(path))
      ..headers['Content-Type'] = 'application/json'
      ..body = jsonEncode(body),
  );

  Future<dynamic> send(
    http.BaseRequest request, {
    Duration timeout = const Duration(seconds: 20),
  }) async {
    final sentToken = token;
    request.headers.addAll(authHeaders);
    final response = await _reach(request, timeout);
    final text = utf8.decode(response.bodyBytes, allowMalformed: true);
    if (response.statusCode < 300) return text.isEmpty ? null : jsonDecode(text);
    if (response.statusCode == 401 && sentToken != null && sentToken == token) onExpired?.call();
    throw _error(response.statusCode, text);
  }

  Future<http.Response> _reach(http.BaseRequest request, Duration timeout) async {
    try {
      return await _client.send(request).then(http.Response.fromStream).timeout(timeout);
    } on TimeoutException {
      throw ApiException.unreachable;
    } on IOException {
      throw ApiException.unreachable;
    } on http.ClientException {
      throw ApiException.unreachable;
    }
  }

  /// Checks a password at Firebase, or makes an account. Our server accepts the returned ID token.
  Future<String> firebaseToken(String email, String password, {bool isNew = false}) async {
    final answer = await _firebase(isNew ? 'signUp' : 'signInWithPassword', {
      'email': email,
      'password': password,
      'returnSecureToken': true,
    });
    return answer['idToken'] as String;
  }

  /// Firebase does not say whether the address has an account.
  Future<void> sendResetLink(String email) =>
      _firebase('sendOobCode', {'requestType': 'PASSWORD_RESET', 'email': email});

  Future<Map<String, dynamic>> _firebase(String action, Map<String, Object> body) async {
    // Not through [send]: our own token must not go to another service.
    final response = await _reach(
      http.Request(
          'POST',
          Uri.https('identitytoolkit.googleapis.com', '/v1/accounts:$action', {
            'key': _firebaseKey,
          }),
        )
        ..headers['Content-Type'] = 'application/json'
        ..body = jsonEncode(body),
      const Duration(seconds: 20),
    );
    final Object? answer;
    try {
      answer = jsonDecode(utf8.decode(response.bodyBytes, allowMalformed: true));
    } on FormatException {
      throw _error(500, '');
    }
    if (response.statusCode < 300) return answer as Map<String, dynamic>;
    final reason = answer is Map && answer['error'] is Map ? '${answer['error']['message']}' : '';
    throw switch (reason.split(' ').first) {
      'EMAIL_EXISTS' => const ApiException(
        409,
        'username_taken',
        'This username is taken. Sign in or choose another.',
      ),
      'INVALID_LOGIN_CREDENTIALS' || 'INVALID_PASSWORD' || 'EMAIL_NOT_FOUND' || 'INVALID_EMAIL' =>
        const ApiException(401, 'invalid_credentials', 'The username or password is wrong.'),
      'TOO_MANY_ATTEMPTS_TRY_LATER' => const ApiException(
        429,
        'too_many_attempts',
        'Too many wrong tries. Wait a few minutes.',
      ),
      _ => _error(500, ''),
    };
  }

  ApiException _error(int status, String text) {
    var code = 'error';
    String? message;
    try {
      final body = jsonDecode(text);
      if (body is Map) {
        code = '${body['code']}';
        message = '${body['message']}';
      }
    } on FormatException {
      // A proxy in front of the server may answer with HTML.
    }
    if (status == 429) message = 'Too many requests from this network. Wait a minute.';
    if (status >= 500 || message == null) {
      message = 'The server has a problem. Try again in a few minutes.';
    }
    return ApiException(status, code, message);
  }
}
