import 'package:flutter/material.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'post.dart';

Future<void> openFixed(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => const FixedScreen()));

String fixedIn(BuildContext context, Post post) =>
    context.t('Fixed in {}', days(context, daysBetween(post.createdAt, post.fixedAt!)));

/// Who voted for it. It does not say that the votes brought the fix.
String supporters(BuildContext context, Post post) {
  final others = post.upvotes - (post.myVote == 1 ? 1 : 0);
  return switch ((post.myVote == 1, others)) {
    (true, 0) => context.t('You supported this'),
    (true, _) => context.t('You and {} neighbours supported this', others),
    (false, _) => context.t('{} neighbours supported this', others),
  };
}

/// Problems of the area that the reporter confirmed as fixed, newest first.
class FixedScreen extends StatelessWidget {
  const FixedScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context), feed = app.feed;
    return Scaffold(
      appBar: pageBar(context.t('Fixed in {}', app.session.profile?.area?.name ?? '')),
      body: ListenableBuilder(
        listenable: feed,
        builder: (context, _) {
          final page = feed.page(FeedSort.fixed), summary = feed.summary;
          final posts = [for (final id in page.ids) feed.posts[id]!];
          if (page.error != null && posts.isEmpty) {
            return CenterMessage.failed(
              page.error!.message,
              offline: page.error!.status == 0,
              retry: feed.refreshHome,
            );
          }
          return RefreshIndicator(
            onRefresh: feed.refreshHome,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(24, 8, 24, 32),
              children: [
                if (summary != null)
                  Row(
                    spacing: 16,
                    children: [
                      Text(
                        '${summary.fixedThisMonth}',
                        style: t32.copyWith(fontSize: 60, height: 1.1),
                      ),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(context.t('Fixed this month'), style: t16b),
                            Text(context.t('Confirmed by the person who reported it'), style: t14),
                          ],
                        ),
                      ),
                    ],
                  ),
                if (posts.isEmpty && !page.loading)
                  Padding(
                    padding: const EdgeInsets.only(top: 24),
                    child: Text(
                      context.t('Nothing is confirmed as fixed yet.'),
                      style: t16.copyWith(color: iron),
                    ),
                  ),
                for (final post in posts) _row(context, post),
                if (page.hasMore && posts.isNotEmpty)
                  TextButton(
                    onPressed: page.loading ? null : () => feed.loadMore(FeedSort.fixed),
                    child: Text(context.t('Show more')),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }

  Widget _row(BuildContext context, Post post) => Padding(
    padding: const EdgeInsets.only(top: 24),
    child: InkWell(
      borderRadius: radius,
      onTap: () => openPost(context, post.id),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 2,
        children: [
          if (post.hasPhoto)
            ServerPhoto('/community/posts/${post.id}/photo', ratio: 1.6)
          else
            NoPhoto(context.t('No photo'), ratio: 3),
          const SizedBox(height: 8),
          Text(context.t(post.title), style: t20),
          Text(fixedIn(context, post), style: t16b.copyWith(color: good)),
          Text(supporters(context, post), style: t14),
        ],
      ),
    ),
  );
}
