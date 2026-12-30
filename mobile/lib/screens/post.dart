import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'home.dart';

Future<void> openPost(BuildContext context, String id) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => PostScreen(id)));

/// One shared complaint with its full text and larger vote buttons.
class PostScreen extends StatelessWidget {
  const PostScreen(this.id, {super.key});

  final String id;

  @override
  Widget build(BuildContext context) {
    final feed = AppScope.of(context).feed;
    return ListenableBuilder(
      listenable: feed,
      builder: (context, _) {
        final post = feed.posts[id];
        if (post == null) return Scaffold(appBar: pageBar(''));
        return Scaffold(
          appBar: pageBar(
            post.areaName,
            actions: [
              if (post.hasPhoto && !post.isOwn)
                TextButton(
                  onPressed: () => _flag(context, post),
                  child: Text(context.t('Flag photo')),
                ),
              const SizedBox(width: 8),
            ],
          ),
          body: SafeArea(
            top: false,
            child: Column(
              children: [
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
                    children: [
                      Text(context.t(post.title), style: t32),
                      const SizedBox(height: 12),
                      if (post.hasPhoto) ...[
                        ServerPhoto('/community/posts/$id/photo', ratio: 4 / 3),
                        const SizedBox(height: 16),
                      ],
                      SelectableText(post.text, style: t16),
                      const SizedBox(height: 12),
                      Text(context.t('The reporter and the exact place are hidden.'), style: t14),
                      const SizedBox(height: 16),
                      BridgeProgress(post.status, showNames: true),
                      const SizedBox(height: 16),
                      Fact(context.t('Reported'), day(post.createdAt, locale: context.language)),
                      Fact(
                        context.t('Department'),
                        context.t(post.departmentName ?? 'Not chosen yet'),
                        last: true,
                      ),
                    ],
                  ),
                ),
                _VotePanel(post),
              ],
            ),
          ),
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

class _VotePanel extends StatelessWidget {
  const _VotePanel(this.post);

  final Post post;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
    decoration: const BoxDecoration(
      border: Border(top: BorderSide(color: lineColor)),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: post.canVote
          ? [
              Text(context.t('Is this a real problem here?'), style: t20),
              Row(spacing: 12, children: [_button(context, 1), _button(context, -1)]),
              Text(
                context.t(
                  'Votes help officers choose what to fix first. They never close a complaint.',
                ),
                style: t14,
              ),
            ]
          : [
              Text(
                '${voteCount(context, post.upvotes, 'upvote')}, ${voteCount(context, post.downvotes, 'downvote')}',
                style: t20,
              ),
              Text(
                post.isOwn
                    ? context.t('This is your complaint, so you cannot vote on it.')
                    : context.t('Voting has ended because the complaint is finished.'),
                style: t14,
              ),
            ],
    ),
  );

  Widget _button(BuildContext context, int value) {
    final chosen = post.myVote == value, up = value == 1;
    final name = up
        ? context.t(chosen ? 'Upvoted' : 'Upvote')
        : context.t(chosen ? 'Downvoted' : 'Downvote');
    final votes = up ? post.upvotes : post.downvotes;
    return Expanded(
      child: Semantics(
        selected: chosen,
        child: OutlinedButton(
          style: OutlinedButton.styleFrom(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            backgroundColor: chosen ? brand : Colors.white,
            foregroundColor: chosen ? Colors.white : ink,
            side: BorderSide(color: chosen ? brand : border),
          ),
          onPressed: () => castVote(context, post, value),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            spacing: 8,
            children: [
              AppIcon(
                up ? Glyph.up : Glyph.downvote,
                color: chosen ? Colors.white : ink,
                filled: chosen,
              ),
              Flexible(child: OneLine('$name · $votes')),
            ],
          ),
        ),
      ),
    );
  }
}
