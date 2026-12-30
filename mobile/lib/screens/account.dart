import 'package:flutter/material.dart';

import '../language.dart';
import '../samples.dart';
import '../state.dart';
import '../style.dart';
import 'area.dart';
import 'language_picker.dart';
import 'sample_row.dart';

class AccountScreen extends StatelessWidget {
  const AccountScreen({super.key});

  static const _credits = [
    'CC BY-SA 4.0: Sunset Serenity on the Godavari, by Jay10092006',
    'CC BY-SA 3.0: Tamil village street, by Karthickbala',
    'CC BY-SA 4.0: Overhead water tank Raichur Karnataka rural water supply India, by Vraj Acharya, WELL Labs',
    'Public domain: Bore and water, by Bhaskaranaidu',
    'From Wikimedia Commons. Photos are cropped and show other places.',
  ];

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Scaffold(
      appBar: pageBar(context.t('Account')),
      body: ListenableBuilder(
        listenable: session,
        builder: (context, _) {
          final profile = session.profile, area = profile?.area;
          return FormPage(
            actions: [
              OutlinedButton.icon(
                onPressed: session.signOut,
                icon: const AppIcon(Glyph.out, color: brand),
                label: Text(context.t('Sign out')),
              ),
            ],
            children: [
              Column(
                children: [
                  _row(
                    Glyph.phone,
                    (profile?.phone ?? '').replaceFirstMapped(
                      RegExp(r'^\+91(\d{5})(\d{5})$'),
                      (m) => '+91 ${m[1]} ${m[2]}',
                    ),
                    context.t('Phone number, only you see it'),
                  ),
                  _row(
                    Glyph.eye,
                    languages[context.language]!,
                    context.t('Language'),
                    TextButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(builder: (_) => const LanguagePicker()),
                      ),
                      child: Text(context.t('Change')),
                    ),
                  ),
                  _row(
                    Glyph.pin,
                    [area?.name, if (area?.isTaluka == false) area?.parentName].nonNulls.join(', '),
                    context.t('Your area'),
                    TextButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(builder: (_) => const AreaScreen()),
                      ),
                      child: Text(context.t('Change'), semanticsLabel: context.t('Change area')),
                    ),
                  ),
                ],
              ),
              if (session.samples case final threads?)
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(context.t('Sample complaints'), style: t20),
                    for (final sample in samples)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(context.t(sample.title), style: t16),
                        trailing: const AppIcon(Glyph.next, color: iron, size: 20),
                        onTap: () => openSample(context, sample, threads),
                      ),
                  ],
                ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  Text(context.t('About TakrarSetu'), style: t20),
                  Text(
                    context.t(
                      'A prototype for Nanded district with sample data. It is not a government service.',
                    ),
                    style: t16.copyWith(color: iron),
                  ),
                  TextButton(
                    style: TextButton.styleFrom(padding: EdgeInsets.zero),
                    onPressed: () =>
                        showLicensePage(context: context, applicationName: 'TakrarSetu'),
                    child: Text(context.t('Open-source licences')),
                  ),
                ],
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  Text(context.t('Photo credits'), style: t20),
                  for (final credit in _credits) Text(credit, style: t14),
                ],
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _row(Glyph glyph, String value, String note, [Widget? action]) => Container(
    padding: const EdgeInsets.symmetric(vertical: 16),
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: lineColor)),
    ),
    child: Row(
      spacing: 16,
      children: [
        AppIcon(glyph, color: brand),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(value, style: t16b),
              Text(note, style: t14),
            ],
          ),
        ),
        ?action,
      ],
    ),
  );
}
