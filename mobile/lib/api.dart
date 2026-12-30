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

/// Talks to the TakrarSetu server.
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
    final http.Response response;
    try {
      response = await _client.send(request).then(http.Response.fromStream).timeout(timeout);
    } on TimeoutException {
      throw ApiException.unreachable;
    } on IOException {
      throw ApiException.unreachable;
    } on http.ClientException {
      throw ApiException.unreachable;
    }
    final text = utf8.decode(response.bodyBytes, allowMalformed: true);
    if (response.statusCode < 300) return text.isEmpty ? null : jsonDecode(text);
    if (response.statusCode == 401 && sentToken != null && sentToken == token) onExpired?.call();
    throw _error(response.statusCode, text);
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
