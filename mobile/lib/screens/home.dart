import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'area.dart';
import 'post.dart';
import 'shell.dart';

/// The area feed: complaints that neighbours chose to share, newest first.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late final app = AppScope.of(context);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => app.feed.refresh(FeedSort.newest));
  }

  @override
  Widget build(BuildContext context) => AnnotatedRegion(
    value: SystemUiOverlayStyle.light,
    child: ListenableBuilder(
      listenable: Listenable.merge([app.feed, app.session]),
      builder: (context, _) {
        final feed = app.feed, page = feed.page(FeedSort.newest);
        final area = app.session.profile?.area;
        if (area == null) return const SizedBox();
        // A new area empties the list while this screen stays open.
        if (!page.loaded && !page.loading && page.error == null) {
          WidgetsBinding.instance.addPostFrameCallback((_) => feed.refresh(FeedSort.newest));
        }
        if (page.loaded && page.ids.isEmpty) return _Empty(area);
        return Column(
          children: [
            _AreaHeader(area, height: 104),
            Expanded(
              child: !page.loaded
                  ? page.error != null
                        ? CenterMessage.failed(
                            page.error!.message,
                            offline: page.error!.status == 0,
                            retry: () => feed.refresh(FeedSort.newest),
                          )
                        : const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(
                      onRefresh: () => feed.refresh(FeedSort.newest),
                      child: ListView.builder(
                        key: const PageStorageKey('feed'),
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: EdgeInsets.zero,
                        itemCount: page.ids.length + 1,
                        itemBuilder: (context, i) {
                          if (i < page.ids.length) return PostRow(feed.posts[page.ids[i]]!);
                          if (page.error != null) {
                            return TextButton(
                              onPressed: () => feed.refresh(FeedSort.newest),
                              child: const Text('Could not load more. Try again'),
                            );
                          }
                          if (!page.hasMore) return const SizedBox(height: 24);
                          WidgetsBinding.instance.addPostFrameCallback(
                            (_) => feed.loadMore(FeedSort.newest),
                          );
                          return const Padding(
                            padding: EdgeInsets.all(24),
                            child: Center(child: CircularProgressIndicator()),
                          );
                        },
                      ),
                    ),
            ),
          ],
        );
      },
    ),
  );
}

class _AreaHeader extends StatelessWidget {
  const _AreaHeader(this.area, {required this.height, this.photo = 'street'});

  final Area area;
  final double height;
  final String photo;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: deep,
      image: DecorationImage(image: AssetImage('assets/photos/$photo.jpg'), fit: BoxFit.cover),
    ),
    child: DecoratedBox(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          stops: [0, 0.4, 1],
          colors: [Color(0x991c3049), Color(0x661c3049), Color(0xf21c3049)],
        ),
      ),
      child: SafeArea(
        bottom: false,
        child: ConstrainedBox(
          constraints: BoxConstraints(minHeight: height),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              spacing: 8,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(area.name, style: t32.copyWith(color: Colors.white)),
                      Text(
                        area.isTaluka ? 'All villages and towns' : area.parentName ?? '',
                        style: t16.copyWith(color: Colors.white),
                      ),
                    ],
                  ),
                ),
                OutlinedButton(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 48),
                    foregroundColor: Colors.white,
                    side: const BorderSide(color: Colors.white),
                  ),
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute<void>(builder: (_) => const AreaScreen()),
                  ),
                  child: const Text('Change', semanticsLabel: 'Change area'),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

class _Empty extends StatelessWidget {
  const _Empty(this.area);

  final Area area;

  @override
  Widget build(BuildContext context) => CustomScrollView(
    slivers: [
      SliverToBoxAdapter(child: _AreaHeader(area, height: 300, photo: 'tank')),
      SliverFillRemaining(
        hasScrollBody: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 32, 24, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('No public complaints here yet', style: t20),
              const SizedBox(height: 12),
              Text(
                'When someone in ${area.name} shares a problem, it appears here '
                'and you can vote on it.',
                style: t16.copyWith(color: iron),
              ),
              const Spacer(),
              const SizedBox(height: 24),
              FilledButton(
                onPressed: () => openReport(context),
                child: const Text('Report the first problem'),
              ),
            ],
          ),
        ),
      ),
    ],
  );
}

/// One complaint in the feed, with its votes on the left.
class PostRow extends StatelessWidget {
  const PostRow(this.post, {super.key});

  final Post post;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: lineColor)),
    ),
    child: InkWell(
      onTap: () => openPost(context, post.id),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(8, 16, 24, 16),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            SizedBox(width: 56, child: _Votes(post)),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  spacing: 8,
                  children: [
                    Text(post.title, style: t16b),
                    if (post.hasPhoto) ServerPhoto('/community/posts/${post.id}/photo'),
                    Text(
                      post.text,
                      maxLines: post.hasPhoto ? 2 : 3,
                      overflow: TextOverflow.ellipsis,
                    ),
                    Text(
                      '${post.isOwn ? 'Your complaint' : ago(post.createdAt)}  ·  '
                      '${statusLabel(post.status)}',
                      style: t14,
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

class _Votes extends StatelessWidget {
  const _Votes(this.post);

  final Post post;

  @override
  Widget build(BuildContext context) {
    final score = Text(
      '${post.score}',
      textAlign: TextAlign.center,
      semanticsLabel: '${post.score} points',
      style: t20.copyWith(color: post.myVote == 0 ? ink : brand),
    );
    if (!post.canVote) {
      return Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Column(
          children: [
            score,
            const Text('votes', style: t14),
          ],
        ),
      );
    }
    return Column(children: [_arrow(context, 1), score, _arrow(context, -1)]);
  }

  Widget _arrow(BuildContext context, int value) {
    final chosen = post.myVote == value;
    return Semantics(
      selected: chosen,
      child: IconButton(
        constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
        tooltip: value == 1 ? 'Upvote' : 'Downvote',
        onPressed: () => castVote(context, post, value),
        icon: AppIcon(
          value == 1 ? Glyph.up : Glyph.downvote,
          size: 26,
          color: chosen ? brand : iron,
          filled: chosen,
        ),
      ),
    );
  }
}

/// Save a vote, or remove it when the same arrow is tapped again.
Future<void> castVote(BuildContext context, Post post, int value) async {
  final problem = await AppScope.of(context).feed.vote(post, post.myVote == value ? 0 : value);
  if (problem != null && context.mounted) showMessage(context, problem);
}
