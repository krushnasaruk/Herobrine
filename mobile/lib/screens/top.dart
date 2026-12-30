import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'post.dart';
import 'votes.dart';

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
    final title = SafeArea(
      bottom: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 12, 24, 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              context.t('Top in {}', app.session.profile?.area?.name ?? ''),
              style: t32.copyWith(color: Colors.white),
            ),
            Text(
              context.t('Open complaints with the most support'),
              style: t16.copyWith(color: Colors.white),
            ),
          ],
        ),
      ),
    );
    if (first == null) return ColoredBox(color: ink, child: title);
    final words = Row(
      crossAxisAlignment: CrossAxisAlignment.end,
      spacing: 16,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '1.  ${context.t(first.title)}',
                style: t20.copyWith(color: Colors.white, fontSize: 24, height: 1.25),
              ),
              Text(_when(context, first), style: t14.copyWith(color: Colors.white)),
            ],
          ),
        ),
        Score(first.score, style: t32),
      ],
    );
    return Semantics(
      button: true,
      child: InkWell(
        onTap: () => openPost(context, first.id),
        child: first.hasPhoto
            ? AspectRatio(
                aspectRatio: 1.05,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    ServerPhoto(
                      '/community/posts/${first.id}/photo',
                      ratio: null,
                      rounded: false,
                      showTag: false,
                    ),
                    const Fade(top: true, height: 170),
                    const Fade(height: 200),
                    Align(alignment: Alignment.topCenter, child: title),
                    Positioned(left: 24, right: 24, bottom: 16, child: words),
                  ],
                ),
              )
            : ColoredBox(
                color: ink,
                child: Column(
                  children: [
                    title,
                    Padding(padding: const EdgeInsets.fromLTRB(24, 12, 24, 20), child: words),
                  ],
                ),
              ),
      ),
    );
  }
}

String _when(BuildContext context, Post post) =>
    '${ago(post.createdAt, locale: context.language)}  ·  ${context.t(statusLabel(post.status))}';

class _RankRow extends StatelessWidget {
  const _RankRow(this.rank, this.post);

  final int rank;
  final Post post;

  @override
  Widget build(BuildContext context) => InkWell(
    onTap: () => openPost(context, post.id),
    child: Container(
      margin: const EdgeInsets.symmetric(horizontal: 24),
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: lineColor)),
      ),
      child: Row(
        spacing: 14,
        children: [
          SizedBox(width: 26, child: OneLine('$rank', style: t20.copyWith(fontSize: 24))),
          SizedBox(
            width: 72,
            child: post.hasPhoto
                ? ServerPhoto('/community/posts/${post.id}/photo', ratio: 1, showTag: false)
                : NoPhoto(context.t('No photo'), ratio: 1),
          ),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(context.t(post.title), style: t16b.copyWith(height: 1.3)),
                Text(_when(context, post), style: t14),
              ],
            ),
          ),
          Score(post.score, color: brand),
        ],
      ),
    ),
  );
}
