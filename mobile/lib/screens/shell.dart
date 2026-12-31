import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';
import 'home.dart';
import 'mine.dart';
import 'report.dart';
import 'top.dart';

/// The bottom bar and the page above it.
class ShellScreen extends StatefulWidget {
  const ShellScreen({super.key});

  @override
  State<ShellScreen> createState() => _ShellScreenState();
}

class _ShellScreenState extends State<ShellScreen> with WidgetsBindingObserver {
  Timer? _timer;
  bool _checking = false;

  /// Fixes already shown since the app started. A new fix of the same case has a new time.
  final _shown = <String>{};

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(minutes: 1), (_) => _tellSolved());
    WidgetsBinding.instance.addPostFrameCallback((_) => _tellSolved());
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _tellSolved();
  }

  /// Tells the citizen that a problem is solved, but never on top of another page.
  Future<void> _tellSolved() async {
    bool free() =>
        mounted &&
        (ModalRoute.of(context)?.isCurrent ?? false) &&
        WidgetsBinding.instance.lifecycleState != AppLifecycleState.paused;
    if (_checking || !free()) return;
    _checking = true;
    try {
      final answer = await AppScope.of(context).api.get('/citizen/complaints', {'limit': '100'});
      final solved = [for (final c in answer['items']) Complaint.fromJson(c)]
          .where((c) => c.status == 'resolution_proposed')
          .where((c) => !_shown.contains('${c.id} ${c.updatedAt}'))
          .firstOrNull;
      if (solved == null || !mounted || !free()) return;
      _shown.add('${solved.id} ${solved.updatedAt}');
      final open = await showModalBottomSheet<bool>(
        context: context,
        isScrollControlled: true,
        builder: (_) => _SolvedSheet(solved),
      );
      if (open == true && mounted) {
        await Navigator.push(
          context,
          MaterialPageRoute<void>(builder: (_) => ComplaintScreen(solved.id, answer: true)),
        );
      }
    } on ApiException {
      // The next check tries again.
    } finally {
      _checking = false;
    }
  }

  static const _tabs = [
    (Glyph.home, 'Home'),
    (Glyph.top, 'Top'),
    (Glyph.camera, 'Report'),
    (Glyph.mine, 'Mine'),
  ];

  @override
  Widget build(BuildContext context) {
    final tab = AppScope.of(context).tab;
    return ValueListenableBuilder(
      valueListenable: tab,
      builder: (context, current, _) => PopScope(
        canPop: current == 0,
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop) tab.value = 0;
        },
        child: Scaffold(
          body: switch (current) {
            1 => const TopScreen(),
            3 => const MineScreen(),
            _ => const HomeScreen(),
          },
          bottomNavigationBar: BottomBar(
            tabs: _tabs,
            current: current,
            action: 2,
            onTap: (i) => i == 2 ? openReport(context) : tab.value = i,
          ),
        ),
      ),
    );
  }
}

class _SolvedSheet extends StatelessWidget {
  const _SolvedSheet(this.complaint);

  final Complaint complaint;

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Text(context.t('Your problem is solved'), style: t32),
          Text('${context.t(complaint.title)}\n${complaint.id}'),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.t('See what was done and answer')),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(context.t('Not now')),
          ),
        ],
      ),
    ),
  );
}

/// The app's own bottom bar, for citizens and staff.
class BottomBar extends StatelessWidget {
  const BottomBar({
    super.key,
    required this.tabs,
    required this.current,
    required this.onTap,
    this.action,
  });

  final List<(Glyph, String)> tabs;
  final int current;
  final ValueChanged<int> onTap;

  /// Opens a page of its own, so it is outlined. Blue only ever marks the current tab.
  final int? action;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      color: Colors.white,
      border: Border(top: BorderSide(color: lineColor)),
    ),
    child: SafeArea(
      top: false,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final (i, (glyph, name)) in tabs.indexed)
            Expanded(
              child: Semantics(
                button: true,
                selected: i == current,
                child: InkWell(
                  onTap: () => onTap(i),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 8),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      spacing: 2,
                      children: [
                        Container(
                          width: 60,
                          height: 36,
                          alignment: Alignment.center,
                          decoration: BoxDecoration(
                            color: i == current ? tint : null,
                            border: i == action ? Border.all(color: border, width: 1.5) : null,
                            borderRadius: radius,
                          ),
                          child: AppIcon(
                            glyph,
                            color: i == current
                                ? brand
                                : i == action
                                ? ink
                                : iron,
                          ),
                        ),
                        Text(
                          context.t(name),
                          textAlign: TextAlign.center,
                          style: i == current
                              ? t14.copyWith(color: brand, fontWeight: FontWeight.bold)
                              : t14.copyWith(color: i == action ? ink : iron),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}

Future<void> openReport(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => const ReportScreen()));
