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
    : area = j['area'] == null ? null : Area.fromJson(j['area']),
      phone = j['phone'];

  final Area? area;

  /// The ten digits given at sign-up. Calls from it are listed as the user's own complaints.
  final String? phone;
}

/// The numbers on the Home page.
class AreaSummary {
  AreaSummary.fromJson(Map<String, dynamic> j)
    : fixedThisMonth = j['fixed_this_month'],
      usualDays = j['usual_days'],
      waiting = j['waiting'],
      newThisWeek = j['new_this_week'],
      fixedThisWeek = j['fixed_this_week'];

  final int fixedThisMonth, waiting, newThisWeek, fixedThisWeek;
  final int? usualDays;
}

/// A signed-in officer or supervisor.
class Staff {
  Staff.fromJson(Map<String, dynamic> j)
    : id = j['actor_id'],
      role = j['role'],
      department = j['department_code'];

  final String id, role;
  final String? department;

  /// Supervisors check the work of others.
  bool get canReview => role == 'supervisor' || role == 'admin';

  Map<String, String?> toJson() => {'actor_id': id, 'role': role, 'department_code': department};
}

/// An open case in the officers' app.
class FieldCase {
  FieldCase.fromJson(Map<String, dynamic> j)
    : id = j['complaint_id'],
      title = shortLabel(j['category_label']),
      text = j['description'],
      areaName = j['area_name'],
      status = j['status'],
      createdAt = DateTime.parse(j['created_at']),
      dueAt = DateTime.parse(j['due_at']),
      upvotes = j['upvotes'],
      latitude = j['latitude'],
      longitude = j['longitude'],
      isProtected = j['is_protected'],
      reviewPending = j['review_pending'];

  final String id, title, text, status;
  final String? areaName;
  final DateTime createdAt, dueAt;
  final int upvotes;
  final double? latitude, longitude;
  final bool isProtected, reviewPending;

  bool get hasPlace => latitude != null && longitude != null;
  bool get isOverdue => dueAt.isBefore(DateTime.now());

  /// Work can be finished only after it was started.
  bool get isStarted => status == 'under_review' || status == 'reopened';
}

class Unit {
  Unit.fromJson(Map<String, dynamic> j)
    : id = j['id'],
      name = j['name'],
      isTaluka = j['unit_type'] == 'taluka';

  final String id, name;
  final bool isTaluka;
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
    required this.fixedAt,
    required this.fixYes,
    required this.fixNo,
    required this.myFixCheck,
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
        fixedAt: j['fixed_at'] == null ? null : DateTime.parse(j['fixed_at']),
        fixYes: j['fix_yes'],
        fixNo: j['fix_no'],
        myFixCheck: j['my_fix_check'],
      );

  final String id, title, text, areaName, status;
  final String? departmentName;
  final DateTime createdAt;
  final int upvotes, downvotes, myVote;
  final bool isOwn, hasPhoto;

  /// When the reporter confirmed the fix.
  final DateTime? fixedAt;
  final int fixYes, fixNo;
  final bool? myFixCheck;

  bool get canCheckFix => !isOwn && (status == 'resolution_proposed' || status == 'resolved');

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
    fixedAt: fixedAt,
    fixYes: fixYes,
    fixNo: fixNo,
    myFixCheck: myFixCheck,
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

  /// The form fields that the server wants next to the photo.
  Map<String, String> get fields => {
    'latitude': '$latitude',
    'longitude': '$longitude',
    'accuracy_m': '$accuracy',
    'captured_at': takenAt.toIso8601String(),
  };
}
