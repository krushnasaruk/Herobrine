import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../samples.dart';
import '../state.dart';
import '../style.dart';
import 'area.dart';
import 'fixed.dart';
import 'post.dart';
import 'sample_row.dart';
import 'share.dart';
import 'shell.dart';
import 'votes.dart';

/// The area: its biggest problem, its numbers, what was fixed and what still waits.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late final app = AppScope.of(context);
  final _waiting = GlobalKey();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => app.feed.refreshHome());
  }

  void _showWaiting() {
    final target = _waiting.currentContext;
    if (target != null) {
      Scrollable.ensureVisible(target, duration: const Duration(milliseconds: 300));
    }
  }

  @override
  Widget build(BuildContext context) => AnnotatedRegion(
    value: SystemUiOverlayStyle.light,
    child: ListenableBuilder(
      listenable: Listenable.merge([app.feed, app.session]),
      builder: (context, _) {
        final feed = app.feed, page = feed.page(FeedSort.waiting);
        final area = app.session.profile?.area;
        // The area is gone for one moment while the user signs out.
        if (area == null) return const SizedBox();
        // The list is empty again after the area changed.
        if (!page.loaded && !page.loading && page.error == null) {
          WidgetsBinding.instance.addPostFrameCallback((_) => feed.refreshHome());
        }
        final waiting = [for (final id in page.ids) feed.posts[id]!];
        final top = [for (final id in feed.page(FeedSort.top).ids) feed.posts[id]!];
        final fixed = [for (final id in feed.page(FeedSort.fixed).ids) feed.posts[id]!];
        final threads = app.session.samples;
        final shown = threads == null ? const <SampleComplaint>[] : samples;
        if (page.loaded && waiting.isEmpty && fixed.isEmpty && shown.isEmpty) return _Empty(area);
        final hero = [...top, ...waiting].where((p) => p.hasPhoto && !isPast(p.status)).firstOrNull;
        final summary = feed.summary;
        return RefreshIndicator(
          onRefresh: feed.refreshHome,
          child: CustomScrollView(
            key: const PageStorageKey('home'),
            physics: const AlwaysScrollableScrollPhysics(),
            slivers: [
              SliverToBoxAdapter(child: _Hero(area, hero)),
              if (page.error != null)
                SliverFillRemaining(
                  hasScrollBody: false,
                  child: CenterMessage.failed(
                    page.error!.message,
                    offline: page.error!.status == 0,
                    retry: feed.refreshHome,
                  ),
                )
              else if (!page.loaded)
                const SliverFillRemaining(
                  hasScrollBody: false,
                  child: Center(child: CircularProgressIndicator()),
                )
              else ...[
                if (summary != null)
                  SliverToBoxAdapter(child: _Numbers(summary, onWaiting: _showWaiting)),
                if (fixed.isNotEmpty) SliverToBoxAdapter(child: _FixedStrip(fixed)),
                if (summary != null) SliverToBoxAdapter(child: _Week(area, summary)),
                SliverPadding(
                  key: _waiting,
                  padding: const EdgeInsets.fromLTRB(24, 32, 24, 0),
                  sliver: SliverToBoxAdapter(child: _heading(context.t('Still waiting'))),
                ),
                if (waiting.isEmpty)
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(
                        context.t('Nothing is waiting here now.'),
                        style: t16.copyWith(color: iron),
                      ),
                    ),
                  ),
                SliverList.builder(
                  itemCount: waiting.length,
                  itemBuilder: (_, i) => PostCard(waiting[i]),
                ),
                if (page.hasMore)
                  SliverToBoxAdapter(
                    child: TextButton(
                      onPressed: page.loading ? null : () => feed.loadMore(FeedSort.waiting),
                      child: Text(context.t('Show more')),
                    ),
                  ),
                if (threads != null)
                  SliverList.builder(
                    itemCount: shown.length,
                    itemBuilder: (_, i) => SampleRow(shown[i], threads),
                  ),
                const SliverToBoxAdapter(child: SizedBox(height: 24)),
              ],
            ],
          ),
        );
      },
    ),
  );
}

Widget _heading(String text) => Semantics(header: true, child: Text(text, style: t20));

class _Hero extends StatelessWidget {
  const _Hero(this.area, this.post);

  final Area area;
  final Post? post;

  @override
  Widget build(BuildContext context) {
    final post = this.post;
    final header = _AreaName(area);
    if (post == null) return ColoredBox(color: ink, child: header);
    return Semantics(
      button: true,
      child: InkWell(
        onTap: () => openPost(context, post.id),
        child: AspectRatio(
          aspectRatio: 1.08,
          child: Stack(
            fit: StackFit.expand,
            children: [
              ServerPhoto(
                '/community/posts/${post.id}/photo',
                ratio: null,
                rounded: false,
                showTag: false,
              ),
              const Fade(top: true, height: 160),
              const Fade(height: 180),
              Align(alignment: Alignment.topCenter, child: header),
              Positioned(
                left: 24,
                right: 24,
                bottom: 16,
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  spacing: 16,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          if (post.score > 0)
                            Text(
                              context.t('Most supported'),
                              style: t14.copyWith(color: Colors.white),
                            ),
                          Text(
                            context.t(post.title),
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: t20.copyWith(color: Colors.white, fontSize: 24, height: 1.25),
                          ),
                        ],
                      ),
                    ),
                    Score(post.score, style: t32),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AreaName extends StatelessWidget {
  const _AreaName(this.area);

  final Area area;

  @override
  Widget build(BuildContext context) => SafeArea(
    bottom: false,
    child: Padding(
      padding: const EdgeInsets.fromLTRB(24, 12, 24, 20),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(area.name, style: t32.copyWith(color: Colors.white)),
                Text(
                  area.isTaluka ? context.t('All villages and towns') : area.parentName ?? '',
                  style: t16.copyWith(color: Colors.white),
                ),
              ],
            ),
          ),
          const _ChangeArea(),
        ],
      ),
    ),
  );
}

class _ChangeArea extends StatelessWidget {
  const _ChangeArea();

  @override
  Widget build(BuildContext context) => OutlinedButton(
    style: OutlinedButton.styleFrom(
      minimumSize: const Size(0, 48),
      backgroundColor: const Color(0x6617191d),
      foregroundColor: Colors.white,
      side: const BorderSide(color: Colors.white),
    ),
    onPressed: () =>
        Navigator.push(context, MaterialPageRoute<void>(builder: (_) => const AreaScreen())),
    child: Text(context.t('Change'), semanticsLabel: context.t('Change area')),
  );
}

/// Three numbers. Each opens the complaints behind it.
class _Numbers extends StatelessWidget {
  const _Numbers(this.summary, {required this.onWaiting});

  final AreaSummary summary;
  final VoidCallback onWaiting;

  @override
  Widget build(BuildContext context) {
    final usual = summary.usualDays;
    void showFixed() => openFixed(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 20, 12, 0),
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _number(context, '${summary.fixedThisMonth}', 'Fixed this month', showFixed),
            const VerticalDivider(width: 1, color: lineColor, indent: 6, endIndent: 6),
            _number(
              context,
              usual == null ? '–' : days(context, usual),
              usual == null ? 'Usual time: not enough data' : 'Usual time to fix',
              showFixed,
            ),
            const VerticalDivider(width: 1, color: lineColor, indent: 6, endIndent: 6),
            _number(context, '${summary.waiting}', 'Still waiting', onWaiting),
          ],
        ),
      ),
    );
  }

  Widget _number(BuildContext context, String value, String label, VoidCallback onTap) => Expanded(
    child: Semantics(
      button: true,
      child: InkWell(
        borderRadius: radius,
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              OneLine(value, style: t40),
              Text(context.t(label), style: t14),
            ],
          ),
        ),
      ),
    ),
  );
}

class _FixedStrip extends StatelessWidget {
  const _FixedStrip(this.posts);

  final List<Post> posts;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 28),
    child: Column(
      children: [
        Padding(
          padding: const EdgeInsets.only(left: 24, right: 12),
          child: Row(
            children: [
              Expanded(child: _heading(context.t('Fixed near you'))),
              TextButton(onPressed: () => openFixed(context), child: Text(context.t('See all'))),
            ],
          ),
        ),
        const SizedBox(height: 4),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              for (final post in posts.take(8))
                SizedBox(
                  width: 176,
                  child: Semantics(
                    button: true,
                    child: InkWell(
                      borderRadius: radius,
                      onTap: () => openPost(context, post.id),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        spacing: 4,
                        children: [
                          if (post.hasPhoto)
                            ServerPhoto('/community/posts/${post.id}/photo', showTag: false)
                          else
                            NoPhoto(context.t('No photo'), ratio: 4 / 3),
                          const SizedBox(height: 2),
                          Text(context.t(post.title), style: t16b.copyWith(height: 1.3)),
                          Text(
                            fixedIn(context, post),
                            style: t14.copyWith(color: good, fontWeight: FontWeight.bold),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    ),
  );
}

/// The week in one sentence. It stays in the app: the phone numbers are not verified.
class _Week extends StatelessWidget {
  const _Week(this.area, this.summary);

  final Area area;
  final AreaSummary summary;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(24, 28, 24, 0),
    child: Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(child: _heading(context.t('This week'))),
              TextButton.icon(
                onPressed: () => shareCard(
                  context,
                  ShareCard(
                    intro: context.t('This week'),
                    number: context.t('{} fixed', summary.fixedThisWeek),
                    title: context.t('{} still waiting', summary.waiting),
                    area: area.name,
                    note: context.t('Prototype with sample data. Not a government service.'),
                  ),
                ),
                icon: const AppIcon(Glyph.share, color: brand, size: 20),
                label: Text(context.t('Share')),
              ),
            ],
          ),
          Text(
            '${context.t('{} new', summary.newThisWeek)}, '
            '${context.t('{} fixed', summary.fixedThisWeek)}, '
            '${context.t('{} still waiting', summary.waiting)}.',
          ),
        ],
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
      SliverToBoxAdapter(
        child: SizedBox(
          height: 320,
          child: Stack(
            fit: StackFit.expand,
            children: [
              const Image(
                image: AssetImage('assets/photos/tank.jpg'),
                fit: BoxFit.cover,
                excludeFromSemantics: true,
              ),
              const Fade(top: true, height: 220),
              Align(alignment: Alignment.topCenter, child: _AreaName(area)),
            ],
          ),
        ),
      ),
      SliverFillRemaining(
        hasScrollBody: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 32, 24, 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(context.t('No public complaints here yet'), style: t20),
              const SizedBox(height: 12),
              Text(
                context.t(
                  'When someone in {} shares a problem, it appears here and you can vote on it.',
                  area.name,
                ),
                style: t16.copyWith(color: iron),
              ),
              const SizedBox(height: 8),
              Text(context.t('The photo shows another place.'), style: t14),
              const Spacer(),
              const SizedBox(height: 24),
              FilledButton(
                onPressed: () => openReport(context),
                child: Text(context.t('Report the first problem')),
              ),
            ],
          ),
        ),
      ),
    ],
  );
}

/// One shared complaint in a list.
class PostCard extends StatelessWidget {
  const PostCard(this.post, {super.key});

  final Post post;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        InkWell(
          borderRadius: radius,
          onTap: () => openPost(context, post.id),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 4,
            children: [
              if (post.hasPhoto)
                ServerPhoto('/community/posts/${post.id}/photo')
              else
                NoPhoto(context.t('No photo'), ratio: 3),
              const SizedBox(height: 4),
              Text(context.t(post.title), style: t20),
              Text(post.text, maxLines: 2, overflow: TextOverflow.ellipsis),
              Text(
                '${post.isOwn ? context.t('Your complaint') : ago(post.createdAt, locale: context.language)}  ·  '
                '${context.t(statusLabel(post.status))}',
                style: t14,
              ),
            ],
          ),
        ),
        VoteButtons(post),
      ],
    ),
  );
}
