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
    (Glyph.report, 'Report'),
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
          bottomNavigationBar: DecoratedBox(
            decoration: const BoxDecoration(
              color: Colors.white,
              border: Border(top: BorderSide(color: lineColor)),
            ),
            child: SafeArea(
              top: false,
              child: Row(
                children: [
                  for (final (i, (glyph, name)) in _tabs.indexed)
                    Expanded(
                      child: Semantics(
                        button: true,
                        selected: i == current,
                        child: InkWell(
                          onTap: () => i == 2 ? openReport(context) : tab.value = i,
                          child: Padding(
                            padding: const EdgeInsets.symmetric(vertical: 10),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              spacing: 4,
                              children: [
                                AppIcon(glyph, color: i == current ? brand : iron),
                                Text(
                                  context.t(name),
                                  style: i == current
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
          ),
        ),
      ),
    );
  }
}

Future<void> openReport(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<void>(builder: (_) => const ReportScreen()));
