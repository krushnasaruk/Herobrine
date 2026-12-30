import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../language.dart';
import '../samples.dart';
import '../style.dart';

Future<void> openSample(BuildContext context, SampleComplaint sample, SampleThreads threads) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => _Discussion(sample, threads)));

class SampleRow extends StatelessWidget {
  const SampleRow(this.sample, this.threads, {super.key});

  final SampleComplaint sample;
  final SampleThreads threads;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: lineColor)),
    ),
    child: InkWell(
      onTap: () => openSample(context, sample, threads),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 8,
          children: [
            Text('${context.t('Your complaint')}  ·  ${context.t('Sample')}', style: t14),
            Text(context.t(sample.title), style: t20),
            Text(context.t(sample.description)),
            Wrap(
              spacing: 20,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                _Counts(sample),
                ListenableBuilder(
                  listenable: threads,
                  builder: (context, _) => Row(
                    mainAxisSize: MainAxisSize.min,
                    spacing: 6,
                    children: [
                      const Icon(Icons.chat_bubble_outline, color: brand, size: 18),
                      Text(
                        '${context.t('Comments')} (${sample.comments.length + threads.replies(sample.id).length})',
                        style: t14.copyWith(color: brand, fontWeight: FontWeight.bold),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    ),
  );
}

class _Counts extends StatelessWidget {
  const _Counts(this.sample);
  final SampleComplaint sample;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    spacing: 6,
    children: [
      const AppIcon(Glyph.up, size: 20, color: brand, filled: true),
      Text(
        '${sample.upvotes}',
        style: t16b,
        semanticsLabel: '${context.t('Upvote')} ${sample.upvotes}',
      ),
      const SizedBox(width: 4),
      const AppIcon(Glyph.downvote, size: 20, color: iron),
      Text(
        '${sample.downvotes}',
        style: t16b,
        semanticsLabel: '${context.t('Downvote')} ${sample.downvotes}',
      ),
    ],
  );
}

class _Discussion extends StatefulWidget {
  const _Discussion(this.sample, this.threads);
  final SampleComplaint sample;
  final SampleThreads threads;

  @override
  State<_Discussion> createState() => _DiscussionState();
}

class _DiscussionState extends State<_Discussion> {
  final _text = TextEditingController();
  final _scroll = ScrollController();
  bool _sending = false;

  @override
  void dispose() {
    _text.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final comment = _text.text.trim();
    if (_sending || comment.isEmpty) return;
    setState(() => _sending = true);
    try {
      await widget.threads.add(widget.sample.id, comment);
      if (!mounted) return;
      _text.clear();
      FocusScope.of(context).unfocus();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) _scroll.jumpTo(_scroll.position.maxScrollExtent);
      });
    } on PlatformException {
      if (mounted) showMessage(context, 'Could not save. Try again.');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final sample = widget.sample;
    final replies = widget.threads.replies(sample.id);
    return Scaffold(
      appBar: pageBar('${context.t('Your complaint')}  ·  ${context.t('Sample')}'),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: ListView(
                controller: _scroll,
                padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 12),
                children: [
                  Text(context.t(sample.title), style: t32),
                  const SizedBox(height: 12),
                  Text(context.t(sample.description)),
                  const SizedBox(height: 16),
                  _Counts(sample),
                  const Divider(height: 36),
                  Text(
                    '${context.t('Comments')} (${sample.comments.length + replies.length})',
                    style: t20,
                  ),
                  for (final comment in sample.comments)
                    _comment(context.t('Neighbour'), context.t(comment)),
                  for (final comment in replies) _comment(context.t('You'), comment),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 8, 12, 12),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _text,
                      readOnly: _sending,
                      maxLength: 500,
                      minLines: 1,
                      maxLines: 3,
                      decoration: InputDecoration(
                        labelText: context.t('Add a comment'),
                        helperText: context.t('Saved on this device only'),
                        helperMaxLines: 2,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: context.t('Send'),
                    icon: const Icon(Icons.send_rounded, color: brand),
                    onPressed: _sending ? null : _send,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _comment(String author, String body) => Padding(
    padding: const EdgeInsets.only(top: 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(author, style: t14),
        Text(body, style: t16),
      ],
    ),
  );
}
