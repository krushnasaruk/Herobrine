import 'package:flutter/material.dart';

import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';

/// Two equal buttons, or the totals when the user cannot vote.
class VoteButtons extends StatelessWidget {
  const VoteButtons(this.post, {super.key});

  final Post post;

  @override
  Widget build(BuildContext context) => post.canVote
      ? Row(spacing: 12, children: [_button(context, 1), _button(context, -1)])
      : Row(
          spacing: 6,
          children: [
            const AppIcon(Glyph.up, color: iron, size: 20),
            Expanded(
              child: Text(
                '${context.t('Upvote')} ${post.upvotes}  ·  ${context.t('Downvote')} ${post.downvotes}',
                style: t14,
              ),
            ),
          ],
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

/// Voting the same way again removes the vote.
Future<void> castVote(BuildContext context, Post post, int value) async {
  final problem = await AppScope.of(context).feed.vote(post, post.myVote == value ? 0 : value);
  if (problem != null && context.mounted) showMessage(context, problem);
}

/// The up arrow and the score, for photos and lists.
class Score extends StatelessWidget {
  const Score(this.score, {super.key, this.color = Colors.white, this.style = t20});

  final int score;
  final Color color;
  final TextStyle style;

  @override
  Widget build(BuildContext context) => Semantics(
    label: context.t('{} points', score),
    excludeSemantics: true,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      spacing: 6,
      children: [
        AppIcon(Glyph.up, color: color, size: 22, filled: true),
        Text('$score', style: style.copyWith(color: color == Colors.white ? color : ink)),
      ],
    ),
  );
}
