import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../samples.dart';
import '../state.dart';
import '../style.dart';
import 'account.dart';
import 'sample_row.dart';

/// The user's own complaints, current and past.
class MineScreen extends StatefulWidget {
  const MineScreen({super.key});

  @override
  State<MineScreen> createState() => _MineScreenState();
}

class _MineScreenState extends State<MineScreen> {
  List<Complaint>? _all;
  Map<String, int?> _fixDays = const {};
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final app = AppScope.of(context);
    try {
      final all = <Complaint>[];
      while (true) {
        final answer = await app.api.get('/citizen/complaints', {
          'limit': '100',
          'offset': '${all.length}',
        });
        final page = [for (final c in answer['items']) Complaint.fromJson(c)];
        all.addAll(page);
        if (page.length < 100) break;
      }
      final fixDays = {for (final c in await app.categories()) c.code: c.fixDays};
      if (!mounted) return;
      setState(() {
        _all = all;
        _fixDays = fixDays;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _open(Complaint complaint, {bool answer = false}) async {
    await Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (_) => ComplaintScreen(complaint.id, answer: answer)),
    );
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final all = _all, error = _error;
    final threads = AppScope.of(context).session.samples;
    final sampleCount = threads == null ? 0 : samples.length;
    final current = [...?all?.where((c) => !isPast(c.status))];
    final past = [...?all?.where((c) => isPast(c.status))];
    return SafeArea(
      bottom: false,
      child: DefaultTabController(
        length: 2,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 13, 8, 13),
              child: Row(
                children: [
                  Expanded(child: Text(context.t('My complaints'), style: t32)),
                  IconButton(
                    tooltip: context.t('Account'),
                    onPressed: () => Navigator.push(
                      context,
                      MaterialPageRoute<void>(builder: (_) => const AccountScreen()),
                    ),
                    icon: const AppIcon(Glyph.user),
                  ),
                ],
              ),
            ),
            TabBar(
              labelColor: brand,
              unselectedLabelColor: iron,
              indicatorColor: brand,
              indicatorSize: TabBarIndicatorSize.tab,
              dividerColor: lineColor,
              labelStyle: t16b.copyWith(fontFamily: 'InstrumentSans'),
              unselectedLabelStyle: t16.copyWith(fontFamily: 'InstrumentSans'),
              tabs: [
                Tab(text: '${context.t('Current')} (${current.length + sampleCount})'),
                Tab(text: '${context.t('Past')} (${past.length})'),
              ],
            ),
            Expanded(
              child: all == null
                  ? error == null
                        ? const Center(child: CircularProgressIndicator())
                        : CenterMessage.failed(
                            error.message,
                            offline: error.status == 0,
                            retry: () {
                              setState(() => _error = null);
                              _load();
                            },
                          )
                  : TabBarView(
                      children: [
                        _list(current, context.t('No open complaints'), _current, threads),
                        _list(past, context.t('Nothing finished yet'), _past),
                      ],
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _list(
    List<Complaint> items,
    String empty,
    Widget Function(Complaint) row, [
    SampleThreads? threads,
  ]) {
    final total = items.length + (threads == null ? 0 : samples.length);
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: EdgeInsets.zero,
        itemCount: total == 0 ? 1 : total,
        itemBuilder: (_, i) => total == 0
            ? Padding(
                padding: const EdgeInsets.all(24),
                child: Text(empty, style: t16.copyWith(color: iron)),
              )
            : i < items.length
            ? row(items[i])
            : SampleRow(samples[i - items.length], threads!),
      ),
    );
  }

  Widget _row(Complaint c, String dates, List<Widget> below) => DecoratedBox(
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: lineColor)),
    ),
    child: InkWell(
      onTap: () => _open(c),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    spacing: 4,
                    children: [
                      Text(context.t(c.title), style: t20),
                      Text(c.id),
                      Text(dates, style: t14),
                    ],
                  ),
                ),
                const AppIcon(Glyph.next, color: iron),
              ],
            ),
            ...below,
          ],
        ),
      ),
    ),
  );

  Widget _current(Complaint c) {
    final fixDays = _fixDays[c.categoryCode];
    final due = fixDays == null ? null : c.createdAt.add(Duration(days: fixDays));
    final needsAnswer = c.status == 'resolution_proposed' || c.status == 'clarification_requested';
    return _row(c, '${context.t('Sent')} ${dayAndTime(c.createdAt, locale: context.language)}', [
      BridgeProgress(c.status),
      Text(switch (c.status) {
        'resolution_proposed' => context.t('Fix proposed. Your answer is needed.'),
        'clarification_requested' => context.t(
          'The officer asked a question. Your answer is needed.',
        ),
        _ =>
          '${context.t(statusLabel(c.status))}.${due == null ? '' : ' ${context.t('Fix due by')} ${day(due, locale: context.language)}.'}',
      }, style: t16b.copyWith(color: brand)),
      if (needsAnswer)
        FilledButton(
          onPressed: () => _open(c, answer: true),
          child: Text(
            c.status == 'resolution_proposed'
                ? context.t('Is it fixed?')
                : context.t('Answer the question'),
          ),
        ),
    ]);
  }

  Widget _past(Complaint c) {
    final days = c.updatedAt.difference(c.createdAt).inDays;
    return _row(
      c,
      '${context.t('Sent')} ${dayAndTime(c.createdAt, locale: context.language)}  ·  ${context.t('Closed')} ${dayAndTime(c.updatedAt, locale: context.language)}',
      [
        Row(
          spacing: 8,
          children: [
            const AppIcon(Glyph.check, color: brand, size: 20),
            Expanded(
              child: Text(
                '${context.t(statusLabel(c.status))} '
                '${days == 0
                    ? context.t('on the same day')
                    : context.language == 'en'
                    ? 'in ${count(days, 'day')}'
                    : context.t('in {}', days)}'
                '${c.wasReopened ? context.t(', after you reopened it') : ''}',
                style: t16b,
              ),
            ),
          ],
        ),
      ],
    );
  }
}

/// One of the user's own complaints with everything that happened to it.
class ComplaintScreen extends StatefulWidget {
  const ComplaintScreen(this.id, {super.key, this.answer = false});

  final String id;

  /// Ask the open question as soon as the complaint is loaded.
  final bool answer;

  @override
  State<ComplaintScreen> createState() => _ComplaintScreenState();
}

class _ComplaintScreenState extends State<ComplaintScreen> {
  Complaint? _complaint;
  bool _isPublic = false, _hasPhoto = false, _busy = false;
  int _upvotes = 0, _downvotes = 0;
  ApiException? _error;

  String get _path => '/citizen/complaints/${widget.id}';

  @override
  void initState() {
    super.initState();
    _load().then((_) {
      if (widget.answer && mounted && _complaint != null) _answer();
    });
  }

  Future<void> _load() async {
    final api = AppScope.of(context).api;
    try {
      final complaint = Complaint.fromJson(await api.get(_path));
      final community = await api.get('$_path/community');
      if (!mounted) return;
      setState(() {
        _complaint = complaint;
        _isPublic = community['is_public'];
        _hasPhoto = community['has_photo'];
        _upvotes = community['upvotes'];
        _downvotes = community['downvotes'];
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _post(String action, [Map<String, String> body = const {}]) async {
    setState(() => _busy = true);
    try {
      await AppScope.of(context).api.post('$_path/$action', body);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    }
    await _load();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _answer() async {
    final complaint = _complaint!;
    if (complaint.status == 'clarification_requested') {
      final question = complaint.updates
          .where((u) => u.title == 'The officer asked a question')
          .fold<ComplaintUpdate?>(null, (a, b) => a == null || b.at.isAfter(a.at) ? b : a);
      final text = await _askText(
        title: context.t('Answer the officer'),
        intro: question?.body ?? context.t('The officer needs more information.'),
        button: context.t('Send answer'),
        minLength: 2,
      );
      if (text != null) await _post('clarify', {'response_text': text});
      return;
    }
    if (complaint.status != 'resolution_proposed') return;
    final fixed = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (context) => _FixedSheet(complaint.resolution),
    );
    if (fixed == null || !mounted) return;
    if (fixed) return _post('resolution/confirm');
    final reason = await _askText(
      title: context.t('What is still wrong?'),
      intro: context.t('We send this to the department and reopen the complaint.'),
      button: context.t('Reopen the complaint'),
      minLength: 5,
    );
    if (reason != null) await _post('resolution/dispute', {'reason': reason});
  }

  Future<String?> _askText({
    required String title,
    required String intro,
    required String button,
    required int minLength,
  }) => showModalBottomSheet<String>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _TextSheet(title: title, intro: intro, button: button, minLength: minLength),
  );

  @override
  Widget build(BuildContext context) {
    final c = _complaint, error = _error;
    final needsAnswer =
        c?.status == 'resolution_proposed' || c?.status == 'clarification_requested';
    return Scaffold(
      appBar: pageBar(widget.id),
      body: c == null
          ? error == null
                ? const Center(child: CircularProgressIndicator())
                : CenterMessage.failed(error.message, offline: error.status == 0, retry: _load)
          : SafeArea(
              top: false,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(
                    child: RefreshIndicator(
                      onRefresh: _load,
                      child: ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
                        children: _details(c),
                      ),
                    ),
                  ),
                  if (needsAnswer)
                    Container(
                      padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
                      decoration: const BoxDecoration(
                        border: Border(top: BorderSide(color: lineColor)),
                      ),
                      child: BusyButton(
                        c.status == 'resolution_proposed'
                            ? context.t('Is it fixed?')
                            : context.t('Answer the question'),
                        busy: _busy,
                        onPressed: _answer,
                      ),
                    ),
                ],
              ),
            ),
    );
  }

  List<Widget> _details(Complaint c) {
    final updates = [
      ...c.updates,
      ComplaintUpdate('Received', '', c.createdAt),
      if (c.confirmedAt != null) ComplaintUpdate('You confirmed the fix', '', c.confirmedAt!),
    ]..sort((a, b) => b.at.compareTo(a.at));
    return [
      Text(context.t(c.title), style: t20),
      const SizedBox(height: 16),
      BridgeProgress(c.status, showNames: true),
      const SizedBox(height: 16),
      Fact(context.t('Sent'), dayAndTime(c.createdAt, locale: context.language)),
      Fact(context.t('Department'), context.t(c.departmentName ?? 'Not chosen yet')),
      if (c.dueAt != null && !isPast(c.status))
        Fact(context.t('Fix due by'), day(c.dueAt!, locale: context.language)),
      Fact(context.t('Place'), c.place),
      Fact(
        context.t('Support'),
        _isPublic
            ? '${voteCount(context, _upvotes, 'upvote')}, ${voteCount(context, _downvotes, 'downvote')}'
            : context.t('Private, not in the area feed'),
        last: true,
      ),
      const SizedBox(height: 16),
      Text(context.t('What you wrote'), style: t20),
      const SizedBox(height: 8),
      Text(c.text),
      if (_hasPhoto) ...[const SizedBox(height: 12), ServerPhoto('$_path/photo', ratio: 4 / 3)],
      const SizedBox(height: 24),
      Text(context.t('Updates'), style: t20),
      const SizedBox(height: 8),
      for (final u in updates)
        Padding(
          padding: const EdgeInsets.only(bottom: 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(dayAndTime(u.at, locale: context.language), style: t14),
              Text(context.t(u.title), style: t16b),
              if (u.body.isNotEmpty) Text(u.body, style: t16.copyWith(color: iron)),
            ],
          ),
        ),
    ];
  }
}

class _FixedSheet extends StatelessWidget {
  const _FixedSheet(this.resolution);

  final String? resolution;

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Text(context.t('Is the problem fixed?'), style: t32),
          if (resolution != null)
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(4)),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 4,
                children: [
                  Text(context.t('What the department did'), style: t14),
                  Text(resolution!),
                ],
              ),
            ),
          Text(
            context.t('Please look at the place first. If you say no, we ask why and reopen it.'),
            style: t16.copyWith(color: iron),
          ),
          OutlinedButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.t('Yes, it is fixed')),
          ),
          OutlinedButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(context.t('No, it is not fixed')),
          ),
        ],
      ),
    ),
  );
}

class _TextSheet extends StatefulWidget {
  const _TextSheet({
    required this.title,
    required this.intro,
    required this.button,
    required this.minLength,
  });

  final String title, intro, button;
  final int minLength;

  @override
  State<_TextSheet> createState() => _TextSheetState();
}

class _TextSheetState extends State<_TextSheet> {
  final _text = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(24, 0, 24, 16 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Text(widget.title, style: t20),
          Text(widget.intro),
          TextField(
            controller: _text,
            autofocus: true,
            minLines: 3,
            maxLines: 6,
            maxLength: 2000,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              labelText: context.t('Your answer'),
              counterText: '',
              errorText: _error,
            ),
          ),
          FilledButton(
            onPressed: () {
              final text = _text.text.trim();
              if (text.length >= widget.minLength) return Navigator.pop(context, text);
              setState(() => _error = context.t('Write at least {} characters.', widget.minLength));
            },
            child: Text(widget.button),
          ),
        ],
      ),
    ),
  );
}
