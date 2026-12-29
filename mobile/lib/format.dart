const _months = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

String day(DateTime at) {
  final t = at.toLocal();
  return '${t.day} ${_months[t.month - 1]} ${t.year}';
}

String dayAndTime(DateTime at) {
  final t = at.toLocal();
  return '${day(at)}, ${'${t.hour}'.padLeft(2, '0')}:${'${t.minute}'.padLeft(2, '0')}';
}

/// "Today", "Yesterday", "3 days ago", then the date.
String ago(DateTime at, {DateTime? now}) {
  DateTime date(DateTime t) => DateTime.utc(t.year, t.month, t.day);
  final today = (now ?? DateTime.now()).toLocal();
  final days = date(today).difference(date(at.toLocal())).inDays;
  return switch (days) {
    <= 0 => 'Today',
    1 => 'Yesterday',
    < 7 => '$days days ago',
    _ => day(at),
  };
}

String coordinates(double latitude, double longitude) =>
    '${latitude.abs().toStringAsFixed(4)}° ${latitude < 0 ? 'S' : 'N'}, '
    '${longitude.abs().toStringAsFixed(4)}° ${longitude < 0 ? 'W' : 'E'}';

String count(int n, String one) => '$n ${n == 1 ? one : '${one}s'}';
