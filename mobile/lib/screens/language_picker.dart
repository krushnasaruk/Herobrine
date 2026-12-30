import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../language.dart';
import '../state.dart';
import '../style.dart';

class LanguagePicker extends StatefulWidget {
  const LanguagePicker({super.key});

  @override
  State<LanguagePicker> createState() => _LanguagePickerState();
}

class _LanguagePickerState extends State<LanguagePicker> {
  bool _saving = false;

  Future<void> _choose(String code) async {
    setState(() => _saving = true);
    final app = AppScope.of(context);
    final firstRun = app.language.value == null;
    try {
      await app.language.select(code);
      if (firstRun) {
        await app.session.restore();
      } else if (mounted) {
        Navigator.pop(context);
      }
    } on PlatformException {
      if (mounted) showMessage(context, 'Could not save. Try again.');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final current = AppScope.of(context).language.value;
    return Scaffold(
      appBar: current == null ? null : pageBar(context.t('Language')),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(28),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Align(alignment: Alignment.centerLeft, child: LogoMark(size: 88)),
                const SizedBox(height: 24),
                const Text('TakrarSetu', style: t32),
                const SizedBox(height: 24),
                const Text('तुमची भाषा निवडा', style: t20),
                const Text('अपनी भाषा चुनें', style: t20),
                const Text('Choose your language', style: t20),
                const SizedBox(height: 20),
                for (final entry in languages.entries)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: OutlinedButton(
                      onPressed: _saving ? null : () => _choose(entry.key),
                      style: OutlinedButton.styleFrom(
                        backgroundColor: current == entry.key ? tint : Colors.white,
                        minimumSize: const Size.fromHeight(64),
                      ),
                      child: Row(
                        children: [
                          Expanded(child: Text(entry.value, style: t20)),
                          AppIcon(current == entry.key ? Glyph.check : Glyph.next, color: brand),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
