import 'package:flutter/material.dart';

import '../language.dart';
import '../state.dart';
import '../style.dart';
import 'home.dart';
import 'mine.dart';
import 'report.dart';
import 'top.dart';

/// The bottom bar and the page above it.
class ShellScreen extends StatelessWidget {
  const ShellScreen({super.key});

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
            raised: 2,
            onTap: (i) => i == 2 ? openReport(context) : tab.value = i,
          ),
        ),
      ),
    );
  }
}

/// The app's own bottom bar, for citizens and staff.
class BottomBar extends StatelessWidget {
  const BottomBar({
    super.key,
    required this.tabs,
    required this.current,
    required this.onTap,
    this.raised,
  });

  final List<(Glyph, String)> tabs;
  final int current;
  final ValueChanged<int> onTap;

  /// The tab drawn as a blue button.
  final int? raised;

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
                            color: i == raised ? brand : null,
                            borderRadius: radius,
                          ),
                          child: AppIcon(
                            glyph,
                            color: i == raised
                                ? Colors.white
                                : i == current
                                ? brand
                                : iron,
                          ),
                        ),
                        Text(
                          context.t(name),
                          textAlign: TextAlign.center,
                          style: i == raised
                              ? t14.copyWith(color: ink, fontWeight: FontWeight.bold)
                              : i == current
                              ? t14.copyWith(color: brand, fontWeight: FontWeight.bold)
                              : t14,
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
