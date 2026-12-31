import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'fixed.dart';
import 'share.dart';
import 'votes.dart';

Future<void> openPost(BuildContext context, String id) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => PostScreen(id)));

/// One shared complaint: its photo, its progress, and what a neighbour can do now.
class PostScreen extends StatelessWidget {
  const PostScreen(this.id, {super.key});

  final String id;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context), feed = app.feed;
    return ListenableBuilder(
      listenable: feed,
      builder: (context, _) {
        final post = feed.posts[id];
        if (post == null) return Scaffold(appBar: pageBar(''));
        final children = [
          Text(context.t(post.title), style: t32),
          const SizedBox(height: 8),
          if (post.fixedAt != null) ...[
            Text(fixedIn(context, post), style: t16b.copyWith(color: good)),
            Text(supporters(context, post), style: t14),
            const SizedBox(height: 8),
          ],
          SelectableText(post.text, style: t16),
          const SizedBox(height: 8),
          Text(context.t('The reporter and the exact place are hidden.'), style: t14),
          const SizedBox(height: 20),
          BridgeProgress(post.status, showNames: true),
          const SizedBox(height: 12),
          if (post.canCheckFix) ...[
            const SizedBox(height: 12),
            _FixCheck(post),
            const SizedBox(height: 12),
          ],
          Fact(context.t('Reported'), day(post.createdAt, locale: context.language)),
          Fact(
            context.t('Department'),
            context.t(post.departmentName ?? 'Not chosen yet'),
            last: true,
          ),
          if (post.fixedAt != null) ...[
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: () => shareCard(
                context,
                ShareCard(
                  intro: context.t('Fixed in {}', '').trim(),
                  number: days(context, daysBetween(post.createdAt, post.fixedAt!)),
                  title: context.t(post.title),
                  area: post.areaName,
                  note: context.t(
                    'Confirmed by the person who reported it. Prototype with sample data.',
                  ),
                ),
              ),
              icon: const AppIcon(Glyph.share, color: brand),
              label: Text(context.t('Share')),
            ),
          ],
        ];
        final votes = _VotePanel(post);
        if (!post.hasPhoto) {
          return Scaffold(
            appBar: pageBar(post.areaName),
            body: SafeArea(
              top: false,
              child: Column(
                children: [
                  Expanded(
                    child: ListView(
                      padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
                      children: children,
                    ),
                  ),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
                    decoration: const BoxDecoration(
                      border: Border(top: BorderSide(color: lineColor)),
                    ),
                    child: votes,
                  ),
                ],
              ),
            ),
          );
        }
        return PhotoPage(
          photo: ServerPhoto(
            '/community/posts/$id/photo',
            ratio: null,
            small: false,
            rounded: false,
          ),
          title: post.areaName,
          action: post.isOwn
              ? null
              : TextButton(
                  style: TextButton.styleFrom(foregroundColor: Colors.white),
                  onPressed: () => _flag(context, post),
                  child: Text(context.t('Flag photo')),
                ),
          bottom: votes,
          children: children,
        );
      },
    );
  }

  Future<void> _flag(BuildContext context, Post post) async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(context.t('Flag this photo?'), style: t20),
        content: Text(
          context.t(
            'Flag it if it shows a face, a number plate or something that should not be public. An officer decides whether to hide it.',
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(context.t('Cancel'))),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.t('Flag photo')),
          ),
        ],
      ),
    );
    if (sure != true || !context.mounted) return;
    var message = context.t('Thank you. An officer will check this photo.');
    try {
      await AppScope.of(context).api.post('/community/posts/${post.id}/flag-photo');
    } on ApiException catch (e) {
      message = e.message;
    }
    if (context.mounted) showMessage(context, message);
  }
}

/// Asks a neighbour who has seen the place. The answers are a hint and close nothing.
class _FixCheck extends StatefulWidget {
  const _FixCheck(this.post);

  final Post post;

  @override
  State<_FixCheck> createState() => _FixCheckState();
}

class _FixCheckState extends State<_FixCheck> {
  bool _busy = false;

  Future<void> _answer(bool fixed) async {
    final post = widget.post;
    setState(() => _busy = true);
    final problem = await AppScope.of(context).feed
        .checkFix(post, post.myFixCheck == fixed ? null : fixed);
    if (!mounted) return;
    setState(() => _busy = false);
    if (problem != null) showMessage(context, problem);
  }

  @override
  Widget build(BuildContext context) {
    final post = widget.post;
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(context.t('Is it really fixed?'), style: t20),
          Text(context.t('Go and look first. Your answer helps the officer.')),
          Row(
            spacing: 12,
            children: [
              _button(true, Glyph.check, 'Yes, fixed'),
              _button(false, Glyph.close, 'Not fixed'),
            ],
          ),
          if (post.fixYes + post.fixNo > 0)
            Text(fixAnswers(context, post.fixYes, post.fixNo), style: t16b),
          Text(
            context.t(
              'This is a hint for the officer. Only the person who reported it can confirm the fix.',
            ),
            style: t14,
          ),
        ],
      ),
    );
  }

  Widget _button(bool fixed, Glyph glyph, String name) {
    final chosen = widget.post.myFixCheck == fixed;
    return Expanded(
      child: Semantics(
        selected: chosen,
        child: OutlinedButton(
          style: OutlinedButton.styleFrom(
            minimumSize: const Size(0, 84),
            padding: const EdgeInsets.all(8),
            backgroundColor: chosen ? brand : Colors.white,
            foregroundColor: chosen ? Colors.white : ink,
            side: BorderSide(color: chosen ? brand : border),
          ),
          onPressed: _busy ? null : () => _answer(fixed),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            spacing: 6,
            children: [
              AppIcon(glyph, color: chosen ? Colors.white : ink),
              OneLine(context.t(name)),
            ],
          ),
        ),
      ),
    );
  }
}

/// The neighbours' answers in one line.
String fixAnswers(BuildContext context, int yes, int no) =>
    '${context.t('Neighbours')}: ${context.t('{} say fixed', yes)}, ${context.t('{} say not fixed', no)}';

class _VotePanel extends StatelessWidget {
  const _VotePanel(this.post);

  final Post post;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    mainAxisSize: MainAxisSize.min,
    spacing: 12,
    children: [
      if (post.canVote) Text(context.t('Is this a real problem here?'), style: t20),
      VoteButtons(post),
      Text(
        context.t(
          post.canVote
              ? 'Votes help officers choose what to fix first. They never close a complaint.'
              : post.isOwn
              ? 'This is your complaint, so you cannot vote on it.'
              : 'Voting has ended because the complaint is finished.',
        ),
        style: t14,
      ),
    ],
  );
}
