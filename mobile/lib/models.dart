import 'dart:typed_data';

/// "Water Supply: Pipeline leakage" is shown as "Pipeline leakage".
String shortLabel(String label) => label.substring(label.indexOf(': ') + 1).trim();

class Area {
  Area.fromJson(Map<String, dynamic> j)
    : id = j['unit_id'],
      name = j['name'],
      isTaluka = j['unit_type'] == 'taluka',
      parentName = j['parent_name'];

  final String id, name;
  final bool isTaluka;
  final String? parentName;
}

class Profile {
  Profile.fromJson(Map<String, dynamic> j)
    : phone = j['phone'],
      area = j['area'] == null ? null : Area.fromJson(j['area']);

  final String phone;
  final Area? area;
}

class Unit {
  Unit.fromJson(Map<String, dynamic> j) : id = j['id'], name = j['name'];

  final String id, name;
}

class Category {
  Category.fromJson(Map<String, dynamic> j)
    : code = j['category_code'],
      name = j['category_name'],
      isSensitive = j['is_sensitive'] == true || j['requires_identity_hiding'] == true,
      fixDays = j['default_sla_days'];

  final String code, name;
  final bool isSensitive;
  final int? fixDays;
}

/// The four stages a complaint passes on the bridge.
const stages = ['Received', 'With department', 'Fix proposed', 'Resolved'];

int stageOf(String status) => switch (status) {
  'awaiting_review' => 0,
  'under_review' || 'clarification_requested' || 'reopened' => 1,
  'resolution_proposed' => 2,
  _ => 3,
};

bool isPast(String status) => status == 'resolved' || status == 'closed';

String statusLabel(String status) => switch (status) {
  'closed' => 'Closed',
  'reopened' => 'Reopened',
  _ => stages[stageOf(status)],
};

class Post {
  Post._({
    required this.id,
    required this.title,
    required this.text,
    required this.areaName,
    required this.departmentName,
    required this.status,
    required this.createdAt,
    required this.upvotes,
    required this.downvotes,
    required this.myVote,
    required this.isOwn,
    required this.hasPhoto,
  });

  Post.fromJson(Map<String, dynamic> j)
    : this._(
        id: j['post_id'],
        title: shortLabel(j['category_label']),
        text: j['description'],
        areaName: j['area_name'],
        departmentName: j['department_name'],
        status: j['status'],
        createdAt: DateTime.parse(j['created_at']),
        upvotes: j['upvotes'],
        downvotes: j['downvotes'],
        myVote: j['my_vote'],
        isOwn: j['is_own'],
        hasPhoto: j['has_photo'],
      );

  final String id, title, text, areaName, status;
  final String? departmentName;
  final DateTime createdAt;
  final int upvotes, downvotes, myVote;
  final bool isOwn, hasPhoto;

  int get score => upvotes - downvotes;
  bool get canVote => !isOwn && !isPast(status);

  /// The post as it will look once the server accepts the vote.
  Post withVote(int vote) => Post._(
    id: id,
    title: title,
    text: text,
    areaName: areaName,
    departmentName: departmentName,
    status: status,
    createdAt: createdAt,
    upvotes: upvotes - (myVote == 1 ? 1 : 0) + (vote == 1 ? 1 : 0),
    downvotes: downvotes - (myVote == -1 ? 1 : 0) + (vote == -1 ? 1 : 0),
    myVote: vote,
    isOwn: isOwn,
    hasPhoto: hasPhoto,
  );
}

class Complaint {
  Complaint.fromJson(Map<String, dynamic> j)
    : id = j['complaint_id'],
      categoryCode = j['category_code'],
      title = shortLabel(j['category_label']),
      status = j['status'],
      wasReopened = (j['dispute_count'] as int) > 0,
      createdAt = DateTime.parse(j['created_at']),
      updatedAt = DateTime.parse(j['updated_at']),
      text = j['description'] ?? '',
      place = j['location'],
      resolution = j['resolution_summary'],
      confirmedAt = _date(j['citizen_resolution_confirmed_at']),
      departmentName = j['assigned_department_name'],
      dueAt = _date(j['sla_due_at']),
      updates = [for (final u in j['updates'] ?? const []) ComplaintUpdate.fromJson(u)];

  static DateTime? _date(Object? value) => value == null ? null : DateTime.parse(value as String);

  final String id, categoryCode, title, status, text, place;
  final bool wasReopened;
  final DateTime createdAt, updatedAt;
  final String? resolution, departmentName;
  final DateTime? dueAt, confirmedAt;
  final List<ComplaintUpdate> updates;
}

class ComplaintUpdate {
  ComplaintUpdate(this.title, this.body, this.at);

  ComplaintUpdate.fromJson(Map<String, dynamic> j)
    : title = switch (j['entry_type']) {
        'clarification_request' => 'The officer asked a question',
        'clarification_response' => 'You answered',
        'resolution_proposal' => 'Fix proposed',
        'resolution_dispute' => 'You said it is not fixed',
        'escalation_note' => 'Sent to a senior officer',
        _ => 'Update',
      },
      body = j['body'],
      at = DateTime.parse(j['created_at']);

  final String title, body;
  final DateTime at;
}

/// A photo with the place and time where the app took it. There is no other way to make one.
class SpotPhoto {
  SpotPhoto(this.bytes, this.latitude, this.longitude, this.accuracy, this.takenAt);

  final Uint8List bytes;
  final double latitude, longitude, accuracy;
  final DateTime takenAt;
}
