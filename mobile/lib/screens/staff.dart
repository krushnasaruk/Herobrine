import 'dart:math';

import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:http/http.dart' as http;

import '../api.dart';
import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'camera.dart';
import 'language_picker.dart';
import 'shell.dart';
import 'text_sheet.dart';

/// The app for officers and supervisors.
class StaffShell extends StatefulWidget {
  const StaffShell({super.key, this.findPosition = _knownPosition});

  /// Where the officer is, for the distances. Null hides them.
  final Future<Position?> Function() findPosition;

  @override
  State<StaffShell> createState() => _StaffShellState();
}

/// Never asks for permission: the camera does, when it is needed.
Future<Position?> _knownPosition() async {
  try {
    final permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
      return null;
    }
    return await Geolocator.getLastKnownPosition();
  } on Exception {
    return null;
  }
}

class _StaffShellState extends State<StaffShell> {
  late final app = AppScope.of(context);
  int _tab = 0;
  String? _department;
  List<FieldCase>? _cases;
  Position? _position;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final answer = await app.api.get('/staff/field-work');
      final cases = [for (final item in answer['items']) FieldCase.fromJson(item)];
      if (!mounted) return;
      setState(() {
        _department = answer['department_name'];
        _cases = cases;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
      return;
    }
    // The list never waits for the distances.
    final position = await widget.findPosition();
    if (mounted) setState(() => _position = position);
  }

  Future<void> _open(Widget screen) async {
    await Navigator.push(context, MaterialPageRoute<void>(builder: (_) => screen));
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final staff = app.session.staff;
    // Gone for one moment while the officer signs out.
    if (staff == null) return const Scaffold();
    final tabs = [
      (Glyph.mine, 'Work'),
      if (staff.canReview) (Glyph.check, 'To check'),
      (Glyph.user, 'Account'),
    ];
    final name = tabs[_tab].$2;
    return PopScope(
      canPop: _tab == 0,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) setState(() => _tab = 0);
      },
      child: Scaffold(
        body: SafeArea(
          bottom: false,
          child: name == 'Account' ? _account(staff) : _list(review: name == 'To check'),
        ),
        bottomNavigationBar: BottomBar(
          tabs: tabs,
          current: _tab,
          onTap: (i) => setState(() => _tab = i),
        ),
      ),
    );
  }

  Widget _list({required bool review}) {
    final all = _cases, error = _error;
    if (all == null) {
      return error == null
          ? const Center(child: CircularProgressIndicator())
          : CenterMessage.failed(error.message, offline: error.status == 0, retry: _load);
    }
    final cases = [...all.where((c) => c.reviewPending == review)];
    final now = DateTime.now();
    final soon = cases.where((c) => !c.isOverdue && c.dueAt.difference(now).inDays < 7).length;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
        children: [
          Text(context.t(review ? 'To check' : 'My work'), style: t32),
          Text(
            _department == null ? context.t('All departments') : context.t(_department!),
            style: t16.copyWith(color: iron),
          ),
          if (!review) ...[
            const SizedBox(height: 16),
            IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 12,
                children: [
                  _number(cases.where((c) => c.isOverdue).length, 'Overdue', danger),
                  const VerticalDivider(width: 1, color: lineColor),
                  _number(soon, 'Due this week', ink),
                  const VerticalDivider(width: 1, color: lineColor),
                  _number(cases.length, 'All open', ink),
                ],
              ),
            ),
          ],
          const SizedBox(height: 24),
          if (cases.isEmpty)
            Text(
              context.t(review ? 'Nothing waits for your check.' : 'No open cases. Well done.'),
              style: t16.copyWith(color: iron),
            )
          else
            Text(context.t('Do these first'), style: t20),
          for (final c in cases)
            _CaseRow(
              c,
              position: _position,
              onTap: () => _open(review ? ReviewScreen(c) : CaseScreen(c)),
            ),
        ],
      ),
    );
  }

  Widget _number(int value, String label, Color color) => Expanded(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('$value', style: t40.copyWith(color: value == 0 ? ink : color)),
        Text(context.t(label), style: t14),
      ],
    ),
  );

  Widget _account(Staff staff) => ListView(
    padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
    children: [
      Text(context.t('Account'), style: t32),
      const SizedBox(height: 12),
      Fact(
        context.t('Role'),
        context.t(switch (staff.role) {
          'supervisor' => 'Supervisor',
          'admin' => 'Administrator',
          _ => 'Officer',
        }),
      ),
      Fact(
        context.t('Department'),
        _department == null ? context.t('All departments') : context.t(_department!),
      ),
      Fact(context.t('Staff ID'), staff.id),
      const SizedBox(height: 24),
      OutlinedButton(
        onPressed: () => Navigator.push(
          context,
          MaterialPageRoute<void>(builder: (_) => const LanguagePicker()),
        ),
        child: Text('${context.t('Language')}: ${languages[context.language]}'),
      ),
      const SizedBox(height: 12),
      OutlinedButton.icon(
        onPressed: app.session.signOut,
        icon: const AppIcon(Glyph.out, color: brand),
        label: Text(context.t('Sign out')),
      ),
    ],
  );
}

String _due(BuildContext context, FieldCase c) {
  DateTime date(DateTime t) => DateTime.utc(t.year, t.month, t.day);
  final left = date(c.dueAt.toLocal()).difference(date(DateTime.now())).inDays;
  if (c.isOverdue) return context.t('Overdue by {}', days(context, max(1, -left)));
  return switch (left) {
    0 => context.t('Due today'),
    1 => context.t('Due tomorrow'),
    _ => context.t('Due {}', day(c.dueAt, locale: context.language)),
  };
}

Widget _casePhoto(BuildContext context, FieldCase c, {double? ratio, bool large = false}) =>
    c.hasPlace
    ? ServerPhoto(
        '/staff/complaints/${c.id}/photo',
        ratio: ratio,
        small: !large,
        rounded: !large,
        showTag: large,
      )
    : NoPhoto(context.t('No photo'), ratio: ratio ?? 2);

class _CaseRow extends StatelessWidget {
  const _CaseRow(this.c, {required this.position, required this.onTap});

  final FieldCase c;
  final Position? position;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final at = position;
    final metres = at == null ? null : distanceTo(c, at.latitude, at.longitude);
    return InkWell(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 14),
        decoration: const BoxDecoration(
          border: Border(bottom: BorderSide(color: lineColor)),
        ),
        child: Row(
          spacing: 14,
          children: [
            SizedBox(width: 88, child: _casePhoto(context, c, ratio: 1)),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 2,
                children: [
                  Text(context.t(c.title), style: t16b.copyWith(height: 1.3)),
                  Text(
                    _due(context, c),
                    style: t14.copyWith(
                      color: c.isOverdue ? danger : ink,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  Text(
                    [
                      c.areaName ?? context.t('Place not stored'),
                      if (c.isProtected)
                        context.t('Confidential')
                      else if (c.upvotes > 0)
                        voteCount(context, c.upvotes, 'upvote'),
                    ].join('  ·  '),
                    style: t14,
                  ),
                ],
              ),
            ),
            if (metres != null) Text(distance(metres), style: t16b.copyWith(color: brand)),
          ],
        ),
      ),
    );
  }
}

/// One case with what the officer can do next.
class CaseScreen extends StatefulWidget {
  const CaseScreen(this.c, {super.key, this.takePhoto = takeCompletionPhoto});

  final FieldCase c;
  final Future<SpotPhoto?> Function(BuildContext, FieldCase) takePhoto;

  @override
  State<CaseScreen> createState() => _CaseScreenState();
}

class _CaseScreenState extends State<CaseScreen> {
  late bool _started = widget.c.isStarted;
  bool _busy = false;
  String? _remarks;

  FieldCase get c => widget.c;

  @override
  void initState() {
    super.initState();
    _loadRemarks();
  }

  /// What the supervisor wants changed, if the last photo was sent back.
  Future<void> _loadRemarks() async {
    try {
      final work = await AppScope.of(context).api.get('/staff/complaints/${c.id}/execution');
      final review = work['latest_review'];
      if (mounted && review != null && review['decision'] == 'changes_requested') {
        setState(() => _remarks = review['remarks']);
      }
    } on ApiException {
      // Only a hint is missing. Sending the work checks everything again.
    }
  }

  Future<void> _start() async {
    setState(() => _busy = true);
    try {
      await AppScope.of(context).api.post('/complaints/${c.id}/status', {
        'status': 'under_review',
        'reason': 'Work started, sent from the staff app.',
      });
      if (mounted) setState(() => _started = true);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _finish() async {
    final photo = await widget.takePhoto(context, c);
    if (photo == null || !mounted) return;
    await Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (_) => CompletionScreen(c, photo)),
    );
  }

  Future<void> _ask() async {
    final question = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      builder: (_) => TextSheet(
        title: context.t('Ask the citizen a question'),
        button: context.t('Send question'),
        minLength: 5,
      ),
    );
    if (question == null || !mounted) return;
    try {
      await AppScope.of(context).api
          .post('/complaints/${c.id}/request-clarification', {'question': question});
      if (!mounted) return;
      showMessage(context, 'Question sent.');
      Navigator.pop(context);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final children = [
      Text(context.t(c.title), style: t32),
      Text(_due(context, c), style: t16b.copyWith(color: c.isOverdue ? danger : ink)),
      const SizedBox(height: 12),
      if (c.isProtected) ...[
        Panel(
          color: ink,
          child: Text(
            context.t('Confidential. Do not talk about this case with neighbours.'),
            style: t16b.copyWith(color: Colors.white),
          ),
        ),
        const SizedBox(height: 12),
      ],
      SelectableText(c.text),
      const SizedBox(height: 16),
      if (_remarks != null) ...[
        Panel(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(context.t('The supervisor sent it back'), style: t16b.copyWith(color: danger)),
              Text(_remarks!),
            ],
          ),
        ),
        const SizedBox(height: 16),
      ],
      if (c.hasPlace)
        OutlinedButton.icon(
          onPressed: () => openDirections(c),
          icon: const AppIcon(Glyph.pin, color: brand),
          label: Text(context.t('Directions to the reported place')),
        )
      else
        Text(
          context.t(
            'This complaint has no photo with a place. The supervisor cannot compare the position.',
          ),
          style: t14,
        ),
      const SizedBox(height: 12),
      Fact(context.t('Village or town'), c.areaName ?? context.t('Place not stored')),
      Fact(context.t('Reported'), dayAndTime(c.createdAt, locale: context.language)),
      Fact(context.t('Support'), voteCount(context, c.upvotes, 'upvote'), last: true),
    ];
    final actions = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (_started)
          FilledButton.icon(
            onPressed: _finish,
            icon: const AppIcon(Glyph.camera, color: Colors.white),
            label: Text(context.t('Work is finished: take photo')),
          )
        else
          BusyButton(context.t('Start work'), busy: _busy, onPressed: _start),
        OutlinedButton(onPressed: _ask, child: Text(context.t('Ask the citizen a question'))),
      ],
    );
    if (c.hasPlace) {
      return PhotoPage(
        photo: _casePhoto(context, c, large: true),
        title: c.id,
        bottom: actions,
        children: children,
      );
    }
    return Scaffold(
      appBar: pageBar(c.id),
      body: FormPage(
        actions: [actions],
        children: [Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children)],
      ),
    );
  }
}

/// Both photos side by side in time, and what was done.
class CompletionScreen extends StatefulWidget {
  const CompletionScreen(this.c, this.photo, {super.key});

  final FieldCase c;
  final SpotPhoto photo;

  @override
  State<CompletionScreen> createState() => _CompletionScreenState();
}

class _CompletionScreenState extends State<CompletionScreen> {
  // Kept for every retry, so a lost answer does not send the work twice.
  final _operation = _newId();
  final _note = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final note = _note.text.trim(), photo = widget.photo;
    if (note.length < 5) {
      setState(() => _error = context.t('Write at least {} characters.', 5));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final api = AppScope.of(context).api;
    final request =
        http.MultipartRequest('POST', api.uri('/staff/complaints/${widget.c.id}/completion'))
          ..fields.addAll({
            'latitude': '${photo.latitude}',
            'longitude': '${photo.longitude}',
            'accuracy_m': '${photo.accuracy}',
            'captured_at': photo.takenAt.toIso8601String(),
            'resolution_summary': note,
            'operation_id': _operation,
          })
          ..files.add(http.MultipartFile.fromBytes('photo', photo.bytes, filename: 'photo.jpg'));
    try {
      await api.send(request, timeout: const Duration(seconds: 120));
      if (!mounted) return;
      await Navigator.pushAndRemoveUntil(
        context,
        MaterialPageRoute<void>(builder: (_) => SubmittedScreen(widget.c, photo)),
        (route) => route.isFirst,
      );
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final photo = widget.photo;
    final metres = distanceTo(widget.c, photo.latitude, photo.longitude);
    return Scaffold(
      appBar: pageBar(context.t('Submit as completed')),
      body: FormPage(
        actions: [
          if (_error case final error?)
            Semantics(
              liveRegion: true,
              child: Text(error, style: t16.copyWith(color: danger)),
            ),
          BusyButton(context.t('Submit as completed'), busy: _busy, onPressed: _send),
        ],
        children: [
          if (widget.c.hasPlace)
            _named(
              'Reported photo',
              ServerPhoto('/staff/complaints/${widget.c.id}/photo', ratio: 1.5),
            ),
          _named(
            'Completed',
            ClipRRect(
              borderRadius: radius,
              child: AspectRatio(
                aspectRatio: 1.5,
                child: PhotoWithTag(photo, place: widget.c.areaName),
              ),
            ),
          ),
          _DistanceNote(metres),
          Labelled(
            context.t('What was done?'),
            child: TextField(
              controller: _note,
              minLines: 3,
              maxLines: 6,
              maxLength: 2000,
              textCapitalization: TextCapitalization.sentences,
              decoration: InputDecoration(
                counterText: '',
                hintText: context.t('The citizen reads this. Do not write names.'),
              ),
            ),
          ),
          Text(
            context.t(
              'A supervisor checks it, then the citizen confirms. The case stays open until then.',
            ),
            style: t14,
          ),
        ],
      ),
    );
  }

  Widget _named(String name, Widget child) => Labelled(context.t(name), child: child);
}

String _newId() {
  final random = Random.secure();
  final bytes = List.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = [for (final b in bytes) b.toRadixString(16).padLeft(2, '0')].join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-'
      '${hex.substring(16, 20)}-${hex.substring(20)}';
}

class _DistanceNote extends StatelessWidget {
  const _DistanceNote(this.metres);

  final double? metres;

  @override
  Widget build(BuildContext context) => Panel(
    child: Row(
      spacing: 12,
      children: [
        AppIcon(metres == null ? Glyph.warn : Glyph.check, color: metres == null ? iron : good),
        Expanded(
          child: Text(
            metres == null
                ? context.t('No place to compare')
                : context.t('Taken {} from the reported photo', distance(metres!)),
            style: t16b,
          ),
        ),
      ],
    ),
  );
}

/// What happens after the officer sent the work.
class SubmittedScreen extends StatelessWidget {
  const SubmittedScreen(this.c, this.photo, {super.key});

  final FieldCase c;
  final SpotPhoto photo;

  @override
  Widget build(BuildContext context) => PhotoPage(
    photo: PhotoWithTag(photo, place: c.areaName),
    bottom: SizedBox(
      width: double.infinity,
      child: FilledButton(
        onPressed: () => Navigator.pop(context),
        child: Text(context.t('Back to my work')),
      ),
    ),
    children: [
      Text(context.t('Sent for checking'), style: t32),
      Text('${context.t(c.title)}, ${c.id}', style: t16.copyWith(color: iron)),
      const SizedBox(height: 24),
      _step(context, 1, 'You submitted the photo', null),
      _step(context, 2, 'A supervisor checks it', 'Not the same person who did the work'),
      _step(context, 3, 'The citizen confirms the fix', 'Only then is the case resolved'),
    ],
  );

  Widget _step(BuildContext context, int number, String title, String? note) {
    final done = number == 1;
    return Padding(
      padding: const EdgeInsets.only(bottom: 20),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 16,
        children: [
          Container(
            width: 32,
            height: 32,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: done ? brand : Colors.white,
              border: Border.all(color: done ? brand : border, width: 2),
            ),
            child: done
                ? const AppIcon(Glyph.check, color: Colors.white, size: 18)
                : OneLine('$number', style: t14.copyWith(fontWeight: FontWeight.bold)),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(context.t(title), style: t16b),
                if (note != null) Text(context.t(note), style: t14),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// A supervisor compares both photos and decides.
class ReviewScreen extends StatefulWidget {
  const ReviewScreen(this.c, {super.key});

  final FieldCase c;

  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen> {
  Map<String, dynamic>? _work;
  ApiException? _error;
  bool _busy = false, _photoMayBePublic = false;

  String get _path => '/staff/complaints/${widget.c.id}/execution';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _error = null);
    try {
      final work = await AppScope.of(context).api.get(_path);
      if (mounted) setState(() => _work = work);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _decide(String decision) async {
    final approve = decision == 'approved';
    final remarks = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      builder: (_) => TextSheet(
        title: context.t(approve ? 'What did you check?' : 'What must be changed?'),
        button: context.t(approve ? 'Approve, ask the citizen' : 'Send back to the officer'),
        minLength: 3,
      ),
    );
    if (remarks == null || !mounted) return;
    setState(() => _busy = true);
    try {
      await AppScope.of(context).api.put(
        '$_path/reviews/${_work!['latest_review']['review_id']}/decision',
        {
          'decision': decision,
          'remarks': remarks,
          'photo_may_be_public': approve && _photoMayBePublic,
        },
      );
      if (!mounted) return;
      showMessage(context, approve ? 'The citizen is asked now.' : 'Sent back to the officer.');
      Navigator.pop(context);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final work = _work, error = _error;
    final review = work?['latest_review'];
    return Scaffold(
      appBar: pageBar(context.t('Check the work')),
      body: error != null
          ? CenterMessage.failed(error.message, offline: error.status == 0, retry: _load)
          : work == null
          ? const Center(child: CircularProgressIndicator())
          : review == null || review['decision'] != null
          ? CenterMessage(
              glyphs: const [Glyph.check],
              title: 'Already decided',
              text: 'Another supervisor was faster, or the work was sent again.',
              action: 'Try again',
              onAction: _load,
            )
          : _review(work, review),
    );
  }

  Widget _review(Map<String, dynamic> work, Map<String, dynamic> review) {
    final session = AppScope.of(context).session;
    final sent = [...review['evidence_ids'] as List];
    Map<String, dynamic>? newest(String role) => [
      for (final e in work['evidence'] as List)
        if (e['role'] == role && sent.contains(e['evidence_id'])) e as Map<String, dynamic>,
    ].lastOrNull;
    final before = newest('repair_before'), after = newest('repair_after');
    final metres = after?['verification']?['distance_m'] as num?;
    final taken = after?['verification']?['capture']?['captured_at'] as String?;
    final assessment = review['assessment'] as Map<String, dynamic>?;
    final own = review['submitted_by'] == session.staff?.id;
    return FormPage(
      actions: [
        if (own)
          Text(context.t('You sent this work, so another supervisor must check it.'), style: t16b)
        else ...[
          BusyButton(
            context.t('Approve, ask the citizen'),
            busy: _busy,
            onPressed: () => _decide('approved'),
          ),
          OutlinedButton(
            onPressed: _busy ? null : () => _decide('changes_requested'),
            child: Text(context.t('Send back to the officer')),
          ),
        ],
      ],
      children: [
        Text(context.t(widget.c.title), style: t32),
        for (final (name, item) in [('Reported photo', before), ('Completed', after)])
          if (item != null)
            Labelled(
              context.t(name),
              child: ServerPhoto('$_path/evidence/${item['evidence_id']}', small: false),
            )
          else
            Labelled(context.t(name), child: NoPhoto(context.t('No photo'), ratio: 3)),
        Column(
          children: [
            Fact(
              context.t('Distance'),
              metres == null
                  ? context.t('No place to compare')
                  : context.t('{} apart, limit 100 m', distance(metres.toDouble())),
            ),
            if (taken != null)
              Fact(context.t('Taken'), dayAndTime(DateTime.parse(taken), locale: context.language)),
            Fact(context.t('Officer note'), review['resolution_summary'], last: true),
          ],
        ),
        if (after != null && !own)
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            value: _photoMayBePublic,
            onChanged: (on) => setState(() => _photoMayBePublic = on),
            title: Text(context.t('Neighbours may see the completed photo'), style: t16b),
            subtitle: Text(
              context.t('It shows no faces, number plates or documents.'),
              style: t14,
            ),
          ),
        if (assessment != null)
          Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 4,
              children: [
                Text(context.t('Automatic check, only a hint'), style: t16b),
                Text(assessment['observation'], style: t14),
                for (final line in assessment['details'] as List? ?? const [])
                  Text('$line', style: t14),
                Text(context.t('Look at both photos yourself.'), style: t14),
              ],
            ),
          ),
      ],
    );
  }
}
