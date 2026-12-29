import 'package:flutter/material.dart';

import '../state.dart';
import '../style.dart';
import 'area.dart';

class AccountScreen extends StatelessWidget {
  const AccountScreen({super.key});

  static const _credits = [
    'CC BY-SA 4.0: Sunset Serenity on the Godavari, by Jay10092006',
    'CC BY-SA 3.0: Tamil village street, by Karthickbala',
    'CC BY-SA 4.0: Overhead water tank Raichur Karnataka rural water supply India, '
        'by Vraj Acharya, WELL Labs',
    'Public domain: Bore and water, by Bhaskaranaidu',
    'From Wikimedia Commons. Photos are cropped and show other places.',
  ];

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Scaffold(
      appBar: pageBar('Account'),
      body: ListenableBuilder(
        listenable: session,
        builder: (context, _) {
          final profile = session.profile, area = profile?.area;
          return FormPage(
            actions: [
              OutlinedButton.icon(
                onPressed: session.signOut,
                icon: const AppIcon(Glyph.out, color: brand),
                label: const Text('Sign out'),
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
                    'Phone number, only you see it',
                  ),
                  _row(
                    Glyph.pin,
                    [area?.name, if (area?.isTaluka == false) area?.parentName].nonNulls.join(', '),
                    'Your area',
                    TextButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(builder: (_) => const AreaScreen()),
                      ),
                      child: const Text('Change', semanticsLabel: 'Change area'),
                    ),
                  ),
                ],
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  const Text('About TakrarSetu', style: t20),
                  Text(
                    'A prototype for Nanded district with sample data. '
                    'It is not a government service.',
                    style: t16.copyWith(color: iron),
                  ),
                  TextButton(
                    style: TextButton.styleFrom(padding: EdgeInsets.zero),
                    onPressed: () =>
                        showLicensePage(context: context, applicationName: 'TakrarSetu'),
                    child: const Text('Open-source licences'),
                  ),
                ],
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  const Text('Photo credits', style: t20),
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
