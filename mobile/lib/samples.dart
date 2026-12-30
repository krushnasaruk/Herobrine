import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Local examples never enter the complaint workflow or the server's voting totals.
class SampleComplaint {
  const SampleComplaint({
    required this.id,
    required this.title,
    required this.description,
    required this.upvotes,
    required this.downvotes,
    required this.comments,
  });

  final String id, title, description;
  final int upvotes, downvotes;
  final List<String> comments;
}

const samples = <SampleComplaint>[
  SampleComplaint(
    id: 'road',
    title: 'Potholes near the bus stand',
    description: 'Rain fills two deep potholes at the turn. Riders have to swerve into traffic.',
    upvotes: 38,
    downvotes: 2,
    comments: ['The larger one is right by the crossing.', 'It gets hard to see after sunset.'],
  ),
  SampleComplaint(
    id: 'water',
    title: 'Water leaking by the market',
    description: 'A pipe beside the vegetable stalls has been leaking since Monday. Water is pooling across the footpath.',
    upvotes: 26,
    downvotes: 1,
    comments: ['The flow is strongest in the morning.'],
  ),
  SampleComplaint(
    id: 'lamps',
    title: 'Dark lane outside the school',
    description: 'Three streetlights have been off for a week. Children walk home from evening classes in the dark.',
    upvotes: 19,
    downvotes: 3,
    comments: ['The light at the gate is out too.', 'Please check the whole lane.'],
  ),
  SampleComplaint(
    id: 'waste',
    title: 'Waste piling up by the park',
    description: 'The collection truck missed our lane twice. The bins at the park entrance are overflowing.',
    upvotes: 14,
    downvotes: 2,
    comments: ['The smell reaches the playground.'],
  ),
  SampleComplaint(
    id: 'drain',
    title: 'Blocked drain on Station Road',
    description:
        'Leaves and mud are blocking the drain. Even light rain sends water into the shops.',
    upvotes: 31,
    downvotes: 6,
    comments: ['Water was still there this morning.'],
  ),
];

class SampleThreads extends ChangeNotifier {
  SampleThreads(String server, String phone)
    : _key = 'sample-comments-${sha256.convert(utf8.encode('$server|$phone'))}';

  static const _storage = FlutterSecureStorage();
  final String _key;
  Map<String, List<String>> _replies = {};

  List<String> replies(String id) => _replies[id] ?? const [];

  Future<void> load() async {
    final saved = await _storage.read(key: _key);
    if (saved == null) return;
    final data = jsonDecode(saved) as Map<String, dynamic>;
    _replies = data.map((id, items) => MapEntry(id, List<String>.from(items)));
  }

  Future<void> add(String id, String text) async {
    final next = {
      ..._replies,
      id: [...replies(id), text],
    };
    await _storage.write(key: _key, value: jsonEncode(next));
    _replies = next;
    notifyListeners();
  }
}
