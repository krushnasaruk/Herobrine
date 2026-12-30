import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'post.dart';

/// Open complaints of the area, most supported first. Officers see the same ranking.
class TopScreen extends StatefulWidget {
  const TopScreen({super.key});

  @override
  State<TopScreen> createState() => _TopScreenState();
}

class _TopScreenState extends State<TopScreen> {
  late final app = AppScope.of(context);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => app.feed.refresh(FeedSort.top));
  }

  @override
  Widget build(BuildContext context) => AnnotatedRegion(
    value: SystemUiOverlayStyle.light,
    child: ListenableBuilder(
      listenable: app.feed,
      builder: (context, _) {
        final feed = app.feed, page = feed.page(FeedSort.top);
        final posts = [for (final id in page.ids) feed.posts[id]!];
        return RefreshIndicator(
          onRefresh: () => feed.refresh(FeedSort.top),
          child: CustomScrollView(
            physics: const AlwaysScrollableScrollPhysics(),
            slivers: [
              SliverToBoxAdapter(child: _header(posts.firstOrNull)),
              if (page.error != null)
                SliverFillRemaining(
                  hasScrollBody: false,
                  child: CenterMessage.failed(
                    page.error!.message,
                    offline: page.error!.status == 0,
                    retry: () => feed.refresh(FeedSort.top),
                  ),
                )
              else if (!page.loaded)
                const SliverFillRemaining(
                  hasScrollBody: false,
                  child: Center(child: CircularProgressIndicator()),
                )
              else if (posts.isEmpty)
                const SliverFillRemaining(
                  hasScrollBody: false,
                  child: CenterMessage(
                    glyphs: [Glyph.top],
                    title: 'No votes yet',
                    text: 'Upvote a complaint on the Home page and it appears here.',
                  ),
                )
              else ...[
                SliverList.builder(
                  itemCount: posts.length - 1,
                  itemBuilder: (context, i) => _RankRow(i + 2, posts[i + 1]),
                ),
                if (page.hasMore)
                  SliverToBoxAdapter(
                    child: TextButton(
                      onPressed: page.loading ? null : () => feed.loadMore(FeedSort.top),
                      child: Text(context.t('Show more')),
                    ),
                  ),
              ],
            ],
          ),
        );
      },
    ),
  );

  Widget _header(Post? first) {
    final white = t16.copyWith(color: Colors.white);
    return ColoredBox(
      color: ink,
      child: SafeArea(
        bottom: false,
        child: InkWell(
          onTap: first == null ? null : () => openPost(context, first.id),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 16, 24, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  context.t('Top in {}', app.session.profile?.area?.name ?? ''),
                  style: t32.copyWith(color: Colors.white),
                ),
                const SizedBox(height: 4),
                Text(context.t('Open complaints with the most support'), style: white),
                if (first != null) ...[
                  const Divider(color: Color(0x40ffffff), height: 32),
                  if (first.hasPhoto) ...[
                    ServerPhoto('/community/posts/${first.id}/photo', ratio: 364 / 180),
                    const SizedBox(height: 16),
                  ],
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    spacing: 16,
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          spacing: 8,
                          children: [
                            Text(
                              '1.  ${context.t(first.title)}',
                              style: t20.copyWith(color: Colors.white),
                            ),
                            Text(
                              first.text,
                              style: white,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                            Text(
                              '${ago(first.createdAt, locale: context.language)}  ·  ${context.t(statusLabel(first.status))}',
                              style: t14.copyWith(color: sky),
                            ),
                          ],
                        ),
                      ),
                      Semantics(
                        label: context.t('{} points', first.score),
                        excludeSemantics: true,
                        child: Column(
                          children: [
                            const AppIcon(Glyph.up, color: sky, size: 32, filled: true),
                            Text('${first.score}', style: t32.copyWith(color: Colors.white)),
                          ],
                        ),
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _RankRow extends StatelessWidget {
  const _RankRow(this.rank, this.post);

  final int rank;
  final Post post;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: lineColor)),
    ),
    child: InkWell(
      onTap: () => openPost(context, post.id),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
        child: Row(
          spacing: 16,
          children: [
            Text('$rank', style: t32.copyWith(color: brand)),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 4,
                children: [
                  Text(context.t(post.title), style: t16b),
                  Text(
                    '${ago(post.createdAt, locale: context.language)}  ·  ${context.t(statusLabel(post.status))}',
                    style: t14,
                  ),
                ],
              ),
            ),
            const AppIcon(Glyph.up, color: iron, size: 20),
            Text('${post.score}', style: t20, semanticsLabel: context.t('{} points', post.score)),
          ],
        ),
      ),
    ),
  );
}
