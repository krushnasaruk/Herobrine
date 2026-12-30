import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'camera.dart';
import 'mine.dart';

const _urgencies = ['low', 'normal', 'high', 'urgent'];

String _urgencyName(String urgency) => urgency[0].toUpperCase() + urgency.substring(1);

/// What the user is about to send.
class Draft {
  const Draft({
    required this.category,
    required this.text,
    required this.urgency,
    required this.isPublic,
    this.photo,
    this.place,
  });

  final Category category;
  final String text, urgency;
  final bool isPublic;
  final SpotPhoto? photo;
  final String? place;
}

class ReportScreen extends StatefulWidget {
  const ReportScreen({super.key, this.takePhoto = takeSpotPhoto});

  final Future<SpotPhoto?> Function(BuildContext) takePhoto;

  @override
  State<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends State<ReportScreen> {
  final _text = TextEditingController(), _place = TextEditingController();
  Category? _category;
  SpotPhoto? _photo;
  String _urgency = 'normal';
  bool _share = true;
  String? _categoryError, _photoError, _textError, _placeError;

  bool get _isSensitive => _category?.isSensitive ?? false;
  String? get _firstError => _categoryError ?? _photoError ?? _textError ?? _placeError;

  @override
  void dispose() {
    _text.dispose();
    _place.dispose();
    super.dispose();
  }

  Future<void> _chooseCategory() async {
    final chosen = await Navigator.push(
      context,
      MaterialPageRoute<Category>(builder: (_) => const CategoryScreen()),
    );
    if (chosen == null || !mounted) return;
    setState(() {
      _category = chosen;
      _categoryError = null;
    });
  }

  Future<void> _takePhoto() async {
    final photo = await widget.takePhoto(context);
    if (photo == null || !mounted) return;
    setState(() {
      _photo = photo;
      _photoError = null;
    });
  }

  void _continue() {
    final text = _text.text.trim(), place = _place.text.trim();
    setState(() {
      _categoryError = _category == null ? context.t('Choose the type of problem.') : null;
      _photoError = !_isSensitive && _photo == null
          ? context.t('Take a photo of the problem.')
          : null;
      _textError = text.length < 10 ? context.t('Write at least 10 characters.') : null;
      _placeError = _isSensitive && place.length < 2 ? context.t('Write where it happened.') : null;
    });
    if (_firstError != null) return;
    Navigator.push(
      context,
      MaterialPageRoute<void>(
        builder: (_) => PreviewScreen(
          Draft(
            category: _category!,
            text: text,
            urgency: _urgency,
            isPublic: _share && !_isSensitive,
            photo: _isSensitive ? null : _photo,
            place: _isSensitive ? place : null,
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: pageBar(context.t('Report a problem')),
    body: FormPage(
      actions: [
        // The field with the error may be scrolled out of sight.
        if (_firstError case final error?)
          Semantics(
            liveRegion: true,
            child: Text(error, style: t14.copyWith(color: danger)),
          ),
        FilledButton(
          onPressed: _continue,
          child: Text(_isSensitive ? context.t('Continue') : context.t('Preview')),
        ),
      ],
      children: [
        Labelled(
          context.t('Type of problem'),
          child: Semantics(
            button: true,
            child: InkWell(
              onTap: _chooseCategory,
              child: InputDecorator(
                decoration: InputDecoration(
                  errorText: _categoryError,
                  suffixIcon: const Padding(
                    padding: EdgeInsets.all(16),
                    child: AppIcon(Glyph.down, color: iron),
                  ),
                ),
                child: Text(
                  _category == null ? context.t('Choose') : context.t(shortLabel(_category!.name)),
                  style: _category == null ? t16.copyWith(color: iron) : t16,
                ),
              ),
            ),
          ),
        ),
        if (_isSensitive) ...[const _Confidential(), const _Emergency()] else _photoField(),
        Labelled(
          context.t('What is wrong?'),
          child: TextField(
            controller: _text,
            minLines: 3,
            maxLines: 8,
            maxLength: 2000,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              counterText: '',
              errorText: _textError,
              hintText: _isSensitive
                  ? context.t('Write only what the officer needs to know')
                  : context.t('Write in Marathi, Hindi or English'),
            ),
          ),
        ),
        if (_isSensitive)
          Labelled(
            context.t('Exact place'),
            child: TextField(
              controller: _place,
              maxLength: 255,
              decoration: InputDecoration(
                counterText: '',
                errorText: _placeError,
                hintText: context.t('Where did it happen?'),
              ),
            ),
          ),
        Labelled(
          context.t('How urgent is it?'),
          child: SegmentedButton<String>(
            showSelectedIcon: false,
            segments: [
              for (final u in _urgencies)
                ButtonSegment(value: u, label: OneLine(context.t(_urgencyName(u)))),
            ],
            selected: {_urgency},
            onSelectionChanged: (s) => setState(() => _urgency = s.single),
            style: SegmentedButton.styleFrom(
              minimumSize: const Size(0, 48),
              padding: EdgeInsets.zero,
              foregroundColor: ink,
              selectedBackgroundColor: brand,
              selectedForegroundColor: Colors.white,
              side: const BorderSide(color: border),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(4)),
              textStyle: const TextStyle(fontFamily: 'InstrumentSans', fontSize: 16),
            ),
          ),
        ),
        DecoratedBox(
          decoration: const BoxDecoration(
            border: Border(top: BorderSide(color: lineColor)),
          ),
          child: Material(
            type: MaterialType.transparency,
            // The whole row is the switch, so it is easy to tap.
            child: SwitchListTile(
              contentPadding: const EdgeInsets.symmetric(vertical: 8),
              value: _share && !_isSensitive,
              onChanged: _isSensitive ? null : (on) => setState(() => _share = on),
              title: Text(
                _isSensitive
                    ? context.t('Not shown in the area feed')
                    : context.t('Show in my area feed'),
                style: t16b,
              ),
              subtitle: Text(
                _isSensitive
                    ? context.t('Always private. No photo needed.')
                    : context.t(
                        'Neighbours see your words and photo, and vote. Only officers see the location.',
                      ),
                style: t14,
              ),
            ),
          ),
        ),
      ],
    ),
  );

  Widget _photoField() {
    final photo = _photo;
    return Labelled(
      context.t('Photo from the spot'),
      child: photo == null
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                OutlinedButton.icon(
                  onPressed: _takePhoto,
                  icon: const AppIcon(Glyph.camera, color: brand),
                  label: Text(context.t('Take a photo')),
                ),
                Text(
                  _photoError ??
                      context.t('Stand at the problem. The app also saves the location.'),
                  style: _photoError == null ? t14 : t14.copyWith(color: danger),
                ),
              ],
            )
          : Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 16,
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(4),
                  child: Image.memory(
                    photo.bytes,
                    width: 104,
                    height: 104,
                    cacheWidth: 312,
                    fit: BoxFit.cover,
                    semanticLabel: context.t('Your photo'),
                  ),
                ),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        spacing: 8,
                        children: [
                          const AppIcon(Glyph.pin, color: brand, size: 20),
                          Flexible(child: Text(context.t('Location saved'), style: t16b)),
                        ],
                      ),
                      Text(
                        '${dayAndTime(photo.takenAt, locale: context.language)}  ·  ${context.t('Within {} m', photo.accuracy.ceil())}',
                        style: t14,
                      ),
                      TextButton.icon(
                        style: TextButton.styleFrom(padding: EdgeInsets.zero),
                        onPressed: _takePhoto,
                        icon: const AppIcon(Glyph.camera, color: brand, size: 20),
                        label: Text(context.t('Take it again')),
                      ),
                    ],
                  ),
                ),
              ],
            ),
    );
  }
}

class _Confidential extends StatelessWidget {
  const _Confidential();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(color: ink, borderRadius: BorderRadius.circular(4)),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 8,
      children: [
        Row(
          spacing: 8,
          children: [
            const AppIcon(Glyph.lock, color: Colors.white),
            Expanded(
              child: Text(
                context.t('This stays confidential'),
                style: t20.copyWith(color: Colors.white),
              ),
            ),
          ],
        ),
        Text(
          context.t(
            'An authorised officer reviews it. Your identity is hidden, and it is never closed automatically.',
          ),
          style: t16.copyWith(color: Colors.white),
        ),
      ],
    ),
  );
}

class _Emergency extends StatelessWidget {
  const _Emergency();

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
    style: OutlinedButton.styleFrom(
      foregroundColor: danger,
      side: const BorderSide(color: danger, width: 2),
      alignment: Alignment.centerLeft,
    ),
    onPressed: () => launchUrl(Uri(scheme: 'tel', path: '112')),
    icon: const AppIcon(Glyph.phone, color: danger),
    label: Text(context.t('In danger now? Call 112')),
  );
}

/// All types of problem, under their subject.
class CategoryScreen extends StatefulWidget {
  const CategoryScreen({super.key});

  @override
  State<CategoryScreen> createState() => _CategoryScreenState();
}

class _CategoryScreenState extends State<CategoryScreen> {
  late Future<List<Category>> _categories = AppScope.of(context).categories();

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: pageBar(context.t('Type of problem')),
    body: FutureBuilder(
      future: _categories,
      builder: (context, loaded) {
        final error = loaded.error;
        if (error != null) {
          return CenterMessage.failed(
            error is ApiException ? error.message : context.t('The list could not be read.'),
            offline: error is ApiException && error.status == 0,
            retry: () => setState(() {
              _categories = AppScope.of(context).categories();
            }),
          );
        }
        if (!loaded.hasData || loaded.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        final rows = <Widget>[];
        String? subject;
        for (final category in loaded.data!) {
          final own = category.name.split(': ').first;
          if (own != subject) {
            rows.add(
              Padding(
                padding: const EdgeInsets.fromLTRB(24, 24, 24, 4),
                child: Semantics(header: true, child: Text(context.t(own), style: t14)),
              ),
            );
            subject = own;
          }
          rows.add(
            ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 24),
              title: Text(context.t(shortLabel(category.name)), style: t16),
              trailing: category.isSensitive
                  ? Semantics(
                      label: context.t('Confidential'),
                      child: const AppIcon(Glyph.lock, color: iron, size: 20),
                    )
                  : null,
              onTap: () => Navigator.pop(context, category),
            ),
          );
        }
        return ListView(padding: const EdgeInsets.only(bottom: 32), children: rows);
      },
    ),
  );
}

/// Shows exactly what neighbours will see, then sends the complaint.
class PreviewScreen extends StatefulWidget {
  const PreviewScreen(this.draft, {super.key});

  final Draft draft;

  @override
  State<PreviewScreen> createState() => _PreviewScreenState();
}

class _PreviewScreenState extends State<PreviewScreen> {
  // Kept for every retry of this draft, so a lost answer does not create a second complaint.
  final _key = List.generate(16, (_) => Random.secure().nextInt(256).toRadixString(16)).join('-');
  String? _publicText;
  ApiException? _error;
  bool _busy = false;

  Draft get draft => widget.draft;

  @override
  void initState() {
    super.initState();
    if (draft.isPublic) _loadPublicText();
  }

  Future<void> _loadPublicText() async {
    setState(() => _error = null);
    try {
      final answer = await AppScope.of(context).api
          .post('/community/preview', {'description': draft.text});
      if (mounted) setState(() => _publicText = answer['description'] as String);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _send() async {
    setState(() => _busy = true);
    final app = AppScope.of(context), photo = draft.photo;
    final request = http.MultipartRequest('POST', app.api.uri('/community/complaints'))
      ..fields.addAll({
        'category_code': draft.category.code,
        'description': draft.text,
        'urgency': draft.urgency,
        // Marathi and Hindi both use Devanagari.
        'language': RegExp(r'[\u0900-\u097f]').hasMatch(draft.text)
            ? (context.language == 'hi' ? 'hi' : 'mr')
            : 'en',
        'idempotency_key': _key,
        'is_public': '${draft.isPublic}',
        'location': ?draft.place,
        if (photo != null) ...{
          'latitude': '${photo.latitude}',
          'longitude': '${photo.longitude}',
          'accuracy_m': '${photo.accuracy}',
          'captured_at': photo.takenAt.toIso8601String(),
        },
      });
    if (photo != null) {
      request.files.add(http.MultipartFile.fromBytes('photo', photo.bytes, filename: 'photo.jpg'));
    }
    try {
      final answer = await app.api.send(request, timeout: const Duration(seconds: 90));
      if (!mounted) return;
      await Navigator.pushAndRemoveUntil(
        context,
        MaterialPageRoute<void>(
          builder: (_) => SentScreen(id: answer['complaint_id'], isPublic: answer['is_public']),
        ),
        (route) => route.isFirst,
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      showMessage(context, e.message);
      setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final photo = draft.photo, publicText = _publicText;
    final areaName = AppScope.of(context).session.profile?.area?.name ?? '';
    final waiting = draft.isPublic && publicText == null;
    return Scaffold(
      appBar: pageBar(context.t('Check before you send')),
      body: _error != null
          ? CenterMessage.failed(
              _error!.message,
              offline: _error!.status == 0,
              retry: _loadPublicText,
            )
          : FormPage(
              actions: [
                BusyButton(
                  context.t('Send complaint'),
                  busy: _busy,
                  onPressed: waiting ? null : _send,
                ),
                OutlinedButton(
                  onPressed: _busy ? null : () => Navigator.pop(context),
                  child: Text(context.t('Change something')),
                ),
              ],
              children: [
                _heading(
                  draft.isPublic ? Glyph.eye : Glyph.lock,
                  draft.isPublic
                      ? context.t('Neighbours will see')
                      : context.t('Only officers will see'),
                ),
                if (waiting)
                  const Center(child: CircularProgressIndicator())
                else
                  Container(
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: tint,
                      border: Border.all(color: brand),
                      borderRadius: BorderRadius.circular(4),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      spacing: 8,
                      children: [
                        Text(context.t(shortLabel(draft.category.name)), style: t16b),
                        if (photo != null)
                          AspectRatio(
                            aspectRatio: 2,
                            child: ClipRRect(
                              borderRadius: BorderRadius.circular(4),
                              child: Image.memory(
                                photo.bytes,
                                fit: BoxFit.cover,
                                cacheWidth: 1080,
                                semanticLabel: context.t('Your photo'),
                              ),
                            ),
                          ),
                        Text(publicText ?? draft.text),
                        if (draft.isPublic)
                          Text('$areaName  ·  ${context.t('Just now')}', style: t14),
                      ],
                    ),
                  ),
                if (draft.isPublic && !waiting)
                  Text(
                    '${publicText != draft.text ? context.t('We hid a number or address you typed. ') : ''}'
                    '${context.t('Remove any name or address. Take the photo again if it shows a face or number plate.')}',
                    style: t14,
                  ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (draft.isPublic) ...[
                      _heading(Glyph.lock, context.t('Hidden from neighbours')),
                      const SizedBox(height: 8),
                    ],
                    Fact(
                      context.t('Exact place'),
                      draft.place ?? context.t('Location of the photo'),
                    ),
                    Fact(context.t('Urgency'), context.t(_urgencyName(draft.urgency))),
                    if (draft.isPublic)
                      Fact(context.t('Reporter'), context.t('Your phone number'), last: true),
                  ],
                ),
              ],
            ),
    );
  }

  Widget _heading(Glyph glyph, String text) => Row(
    spacing: 8,
    children: [
      AppIcon(glyph, color: draft.isPublic && glyph == Glyph.eye ? brand : ink),
      Expanded(child: Text(text, style: t20)),
    ],
  );
}

/// The receipt.
class SentScreen extends StatefulWidget {
  const SentScreen({super.key, required this.id, required this.isPublic});

  final String id;
  final bool isPublic;

  @override
  State<SentScreen> createState() => _SentScreenState();
}

class _SentScreenState extends State<SentScreen> {
  Complaint? _complaint;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final app = AppScope.of(context);
    try {
      final complaint = Complaint.fromJson(await app.api.get('/citizen/complaints/${widget.id}'));
      if (mounted) setState(() => _complaint = complaint);
    } on ApiException {
      // The complaint is saved. The receipt then shows only its number.
    }
    await app.feed.refresh(FeedSort.newest);
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context), complaint = _complaint;
    return AnnotatedRegion(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        backgroundColor: brand,
        body: SafeArea(
          child: CustomScrollView(
            slivers: [
              SliverFillRemaining(
                hasScrollBody: false,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(24, 48, 24, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Spacer(),
                      const Center(child: LogoMark(size: 168, people: Colors.white)),
                      const SizedBox(height: 24),
                      Text(
                        context.t('Your complaint is sent'),
                        style: t32.copyWith(color: Colors.white),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 8),
                      Text(
                        widget.isPublic
                            ? context.t(
                                'People in {} can now vote on it.',
                                app.session.profile?.area?.name ?? '',
                              )
                            : context.t('It is private. Only officers can see it.'),
                        style: t16.copyWith(color: Colors.white),
                        textAlign: TextAlign.center,
                      ),
                      const Spacer(),
                      const SizedBox(height: 24),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                        decoration: BoxDecoration(
                          color: Colors.white,
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Column(
                          children: [
                            Fact(context.t('Number'), widget.id, last: complaint == null),
                            if (complaint != null) ...[
                              Fact(
                                context.t('Department'),
                                context.t(complaint.departmentName ?? 'Not chosen yet'),
                              ),
                              Fact(
                                context.t('Fix due by'),
                                complaint.dueAt == null
                                    ? context.t('No date yet')
                                    : day(complaint.dueAt!, locale: context.language),
                                last: true,
                              ),
                            ],
                          ],
                        ),
                      ),
                      const SizedBox(height: 24),
                      FilledButton(
                        style: FilledButton.styleFrom(
                          backgroundColor: Colors.white,
                          foregroundColor: ink,
                        ),
                        onPressed: () {
                          app.tab.value = 3;
                          Navigator.pushReplacement(
                            context,
                            MaterialPageRoute<void>(builder: (_) => ComplaintScreen(widget.id)),
                          );
                        },
                        child: Text(context.t('Follow my complaint')),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton(
                        style: OutlinedButton.styleFrom(
                          foregroundColor: Colors.white,
                          side: const BorderSide(color: Colors.white, width: 1.5),
                        ),
                        onPressed: () {
                          app.tab.value = 0;
                          Navigator.pop(context);
                        },
                        child: Text(context.t('Back to home')),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
