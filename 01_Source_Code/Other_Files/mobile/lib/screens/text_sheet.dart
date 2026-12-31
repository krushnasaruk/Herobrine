import 'package:flutter/material.dart';

import '../language.dart';
import '../style.dart';

/// Asks for a short text and returns it when it is long enough.
class TextSheet extends StatefulWidget {
  const TextSheet({
    super.key,
    required this.title,
    this.intro,
    required this.button,
    required this.minLength,
  });

  final String title, button;
  final String? intro;
  final int minLength;

  @override
  State<TextSheet> createState() => _TextSheetState();
}

class _TextSheetState extends State<TextSheet> {
  final _text = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(24, 0, 24, 16 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Text(widget.title, style: t20),
          if (widget.intro != null) Text(widget.intro!),
          TextField(
            controller: _text,
            autofocus: true,
            minLines: 3,
            maxLines: 6,
            maxLength: 2000,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              labelText: context.t('Your answer'),
              counterText: '',
              errorText: _error,
            ),
          ),
          FilledButton(
            onPressed: () {
              final text = _text.text.trim();
              if (text.length >= widget.minLength) return Navigator.pop(context, text);
              setState(() => _error = context.t('Write at least {} characters.', widget.minLength));
            },
            child: Text(widget.button),
          ),
        ],
      ),
    ),
  );
}
