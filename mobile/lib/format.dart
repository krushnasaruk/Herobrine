import 'package:flutter/widgets.dart';
import 'package:intl/intl.dart';

import 'language.dart';

String day(DateTime at, {String locale = 'en'}) =>
    DateFormat('d MMM yyyy', locale).format(at.toLocal());

String dayAndTime(DateTime at, {String locale = 'en'}) =>
    DateFormat('d MMM yyyy, HH:mm', locale).format(at.toLocal());

/// "Today", "Yesterday", "3 days ago", then the date.
String ago(DateTime at, {DateTime? now, String locale = 'en'}) {
  DateTime date(DateTime t) => DateTime.utc(t.year, t.month, t.day);
  final today = (now ?? DateTime.now()).toLocal();
  final days = date(today).difference(date(at.toLocal())).inDays;
  return switch (days) {
    <= 0 => translate(locale, 'Today'),
    1 => translate(locale, 'Yesterday'),
    < 7 => translate(locale, '{} days ago', days),
    _ => day(at, locale: locale),
  };
}

String coordinates(double latitude, double longitude) =>
    '${latitude.abs().toStringAsFixed(4)}° ${latitude < 0 ? 'S' : 'N'}, '
    '${longitude.abs().toStringAsFixed(4)}° ${longitude < 0 ? 'W' : 'E'}';

String count(int n, String one) => '$n ${n == 1 ? one : '${one}s'}';

String voteCount(BuildContext context, int n, String type) => context.language == 'en'
    ? count(n, type)
    : '$n ${context.t(type == 'upvote' ? 'Upvote' : 'Downvote')}';
