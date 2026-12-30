import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:share_plus/share_plus.dart';

import '../language.dart';
import '../style.dart';

/// A picture for a WhatsApp group. It never holds a photo, the complaint text, an ID or the place.
class ShareCard {
  const ShareCard({
    required this.intro,
    required this.number,
    required this.title,
    required this.area,
    required this.note,
  });

  final String intro, number, title, area, note;
}

/// Shows the card first, so nobody sends something they did not see.
Future<void> shareCard(BuildContext context, ShareCard card) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  builder: (_) => _ShareSheet(card),
);

class _ShareSheet extends StatefulWidget {
  const _ShareSheet(this.card);

  final ShareCard card;

  @override
  State<_ShareSheet> createState() => _ShareSheetState();
}

class _ShareSheetState extends State<_ShareSheet> {
  final _picture = GlobalKey();
  bool _busy = false;

  Future<void> _share() async {
    setState(() => _busy = true);
    try {
      final box = _picture.currentContext!.findRenderObject()! as RenderRepaintBoundary;
      final image = await box.toImage(pixelRatio: 3);
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      image.dispose();
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile.fromData(data!.buffer.asUint8List(), mimeType: 'image/png')],
          fileNameOverrides: const ['takrarsetu.png'],
          sharePositionOrigin: box.localToGlobal(Offset.zero) & box.size,
        ),
      );
      if (mounted) Navigator.pop(context);
    } on Exception {
      if (mounted) showMessage(context, 'Could not share. Try again.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final card = widget.card;
    final white = t16.copyWith(color: Colors.white);
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 16,
          children: [
            RepaintBoundary(
              key: _picture,
              child: Container(
                color: brand,
                padding: const EdgeInsets.all(28),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      spacing: 12,
                      children: [
                        const LogoMark(people: Colors.white),
                        Text('TakrarSetu', style: t20.copyWith(color: Colors.white)),
                      ],
                    ),
                    const SizedBox(height: 40),
                    Text(card.intro, style: white),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        card.number,
                        style: t32.copyWith(color: Colors.white, fontSize: 64, height: 1.15),
                      ),
                    ),
                    Text(card.title, style: t20.copyWith(color: Colors.white)),
                    Text(card.area, style: white),
                    const SizedBox(height: 40),
                    Text(card.note, style: t14.copyWith(color: Colors.white)),
                  ],
                ),
              ),
            ),
            BusyButton(context.t('Share'), busy: _busy, onPressed: _share),
          ],
        ),
      ),
    );
  }
}
