import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'language.dart';
import 'models.dart';
import 'state.dart';

// The website's tokens, see 02_Documentation/Project_Docs/DESIGN-TOKENS.md.
const ink = Color(0xff17191d);
const brand = Color(0xff2457c5);
const tint = Color(0xffeaf0ff);
const page = Color(0xfff0f1f3);
const iron = Color(0xff686e78);
const lineColor = Color(0xffe5e7eb);
const border = Color(0xff8c929c);
const danger = Color(0xffb42318);
const good = Color(0xff1f7a4d);
const sky = Color(0xff8fd0ec);
const night = Color(0xff0f1114);

const radius = BorderRadius.all(Radius.circular(12));

const t40 = TextStyle(fontSize: 32, height: 40 / 32, fontWeight: FontWeight.bold, color: ink);
const t32 = TextStyle(fontSize: 28, height: 36 / 28, fontWeight: FontWeight.bold, color: ink);
const t20 = TextStyle(fontSize: 20, height: 26 / 20, fontWeight: FontWeight.bold, color: ink);
const t16 = TextStyle(fontSize: 16, height: 1.5, color: ink);
const t16b = TextStyle(fontSize: 16, height: 1.5, color: ink, fontWeight: FontWeight.bold);
const t14 = TextStyle(fontSize: 14, height: 20 / 14, color: iron);

const _rounded = RoundedRectangleBorder(borderRadius: radius);

ThemeData appTheme() => ThemeData(
  fontFamily: 'InstrumentSans',
  scaffoldBackgroundColor: Colors.white,
  colorScheme: const ColorScheme.light(
    primary: brand,
    onSurface: ink,
    error: danger,
    outline: border,
  ),
  textTheme: const TextTheme(bodyLarge: t16, bodyMedium: t16),
  appBarTheme: const AppBarTheme(
    backgroundColor: Colors.white,
    foregroundColor: ink,
    surfaceTintColor: Colors.transparent,
    toolbarHeight: 64,
    titleSpacing: 0,
    centerTitle: false,
    titleTextStyle: TextStyle(
      fontFamily: 'InstrumentSans',
      fontSize: 20,
      fontWeight: FontWeight.bold,
      color: ink,
    ),
    systemOverlayStyle: SystemUiOverlayStyle.dark,
  ),
  filledButtonTheme: FilledButtonThemeData(
    style: FilledButton.styleFrom(
      minimumSize: const Size(0, 56),
      shape: _rounded,
      disabledBackgroundColor: lineColor,
      disabledForegroundColor: iron,
      textStyle: const TextStyle(
        fontFamily: 'InstrumentSans',
        fontSize: 16,
        fontWeight: FontWeight.bold,
      ),
    ),
  ),
  outlinedButtonTheme: OutlinedButtonThemeData(
    style: OutlinedButton.styleFrom(
      minimumSize: const Size(0, 56),
      foregroundColor: brand,
      side: const BorderSide(color: brand, width: 1.5),
      shape: _rounded,
      textStyle: const TextStyle(
        fontFamily: 'InstrumentSans',
        fontSize: 16,
        fontWeight: FontWeight.bold,
      ),
    ),
  ),
  textButtonTheme: TextButtonThemeData(
    style: TextButton.styleFrom(
      minimumSize: const Size(48, 48),
      foregroundColor: brand,
      shape: _rounded,
      textStyle: const TextStyle(
        fontFamily: 'InstrumentSans',
        fontSize: 16,
        fontWeight: FontWeight.bold,
      ),
    ),
  ),
  inputDecorationTheme: const InputDecorationTheme(
    contentPadding: EdgeInsets.all(16),
    hintStyle: TextStyle(color: iron),
    prefixStyle: TextStyle(color: iron, fontSize: 16),
    errorMaxLines: 3,
    helperStyle: t14,
    border: OutlineInputBorder(borderRadius: radius),
    enabledBorder: OutlineInputBorder(
      borderRadius: radius,
      borderSide: BorderSide(color: border),
    ),
  ),
  snackBarTheme: const SnackBarThemeData(
    backgroundColor: ink,
    shape: _rounded,
    behavior: SnackBarBehavior.floating,
    contentTextStyle: TextStyle(fontFamily: 'InstrumentSans', fontSize: 16, color: Colors.white),
  ),
  bottomSheetTheme: const BottomSheetThemeData(
    backgroundColor: Colors.white,
    surfaceTintColor: Colors.transparent,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
    showDragHandle: true,
  ),
);

void showMessage(BuildContext context, String text) => ScaffoldMessenger.of(context)
  ..hideCurrentSnackBar()
  ..showSnackBar(SnackBar(content: Text(context.t(text))));

/// The app's own icons: 24 box, 2 px line, square corners.
enum Glyph {
  home('M4 11L12 4L20 11V20H15V16A3 3 0 0 0 9 16V20H4Z'),
  top('M4 20V13H9V20M9 20V5H15V20M15 20V10H20V20M2 20H22'),
  report('M4 4H20V17H10L5 21V17H4ZM12 7V14M8.5 10.5H15.5'),
  mine('M6 3H15L19 7V21H6ZM9.5 11H15.5M9.5 15.5H15.5'),
  back('M11 5L4 12L11 19M4 12H20'),
  next('M9 5L16 12L9 19'),
  down('M5 9L12 16L19 9'),
  check('M4 12.5L9.5 18L20 6.5'),
  pin('M12 21C7 15.5 5 13 5 10A7 7 0 0 1 19 10C19 13 17 15.5 12 21ZM12 8V12M10 10H14'),
  lock('M5 11H19V21H5ZM8 11V8A4 4 0 0 1 16 8V11M12 15V17.5'),
  eye('M2.5 12Q12 2.5 21.5 12Q12 21.5 2.5 12ZM12 9.5V14.5M9.5 12H14.5'),
  hide('M2.5 12Q12 2.5 21.5 12Q12 21.5 2.5 12ZM4 20L20 4'),
  user('M12 3.5A4 4 0 1 0 12 11.5A4 4 0 1 0 12 3.5ZM4 21V19A5 5 0 0 1 9 15H15A5 5 0 0 1 20 19V21'),
  offline(
    'M2.5 9.5Q12 1.5 21.5 9.5M6 13.5Q12 8.5 18 13.5M9.2 17Q12 14.8 14.8 17M12 19.5V21.5M4 21L20 3',
  ),
  phone('M7 2.5H17V21.5H7ZM11 18.5H13'),
  out('M14 4H5V20H14M10 12H21M17 8L21 12L17 16'),
  camera('M3 7H8L10 4H14L16 7H21V20H3ZM12 10A3.5 3.5 0 1 0 12 17A3.5 3.5 0 1 0 12 10Z'),
  close('M5 5L19 19M19 5L5 19'),
  share('M12 15V3M7.5 7.5L12 3L16.5 7.5M5 11V21H19V11'),
  warn('M12 3.5L22 20.5H2ZM12 10V14.5M12 17V17.5'),
  up('M12 3.5L20.5 12.5H15.5V20.5H8.5V12.5H3.5Z'),
  downvote('M12 20.5L3.5 11.5H8.5V3.5H15.5V11.5H20.5Z');

  const Glyph(this.path);

  final String path;
}

/// Reads the absolute SVG commands that the icons above use.
ui.Path parsePath(String source) {
  final path = ui.Path();
  final tokens = RegExp(r'[A-Z]|-?\d+(?:\.\d+)?').allMatches(source).map((m) => m[0]!).toList();
  var i = 0, x = 0.0, y = 0.0;
  double n() => double.parse(tokens[i++]);
  while (i < tokens.length) {
    switch (tokens[i++]) {
      case 'M':
        path.moveTo(x = n(), y = n());
      case 'L':
        path.lineTo(x = n(), y = n());
      case 'H':
        path.lineTo(x = n(), y);
      case 'V':
        path.lineTo(x, y = n());
      case 'Q':
        path.quadraticBezierTo(n(), n(), x = n(), y = n());
      case 'C':
        path.cubicTo(n(), n(), n(), n(), x = n(), y = n());
      case 'A':
        final radius = Radius.elliptical(n(), n());
        final rotation = n(), large = n() == 1, clockwise = n() == 1;
        path.arcToPoint(
          Offset(x = n(), y = n()),
          radius: radius,
          rotation: rotation,
          largeArc: large,
          clockwise: clockwise,
        );
      case 'Z':
        path.close();
      case final other:
        throw FormatException('Unknown path command', other);
    }
  }
  return path;
}

class AppIcon extends StatelessWidget {
  const AppIcon(this.glyph, {super.key, this.color = ink, this.size = 24, this.filled = false});

  final Glyph glyph;
  final Color color;
  final double size;
  final bool filled;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size.square(size), painter: _IconPainter(glyph, color, filled));
}

class _IconPainter extends CustomPainter {
  const _IconPainter(this.glyph, this.color, this.filled);

  final Glyph glyph;
  final Color color;
  final bool filled;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 24);
    final path = parsePath(glyph.path);
    final paint = Paint()..color = color;
    if (filled) canvas.drawPath(path, paint);
    canvas.drawPath(
      path,
      paint
        ..style = PaintingStyle.stroke
        ..strokeWidth = size.width > 60 ? 1.6 : 2,
    );
  }

  @override
  bool shouldRepaint(_IconPainter old) =>
      old.glyph != glyph || old.color != color || old.filled != filled;
}

/// The logo: two people joined by a bridge.
class LogoMark extends StatelessWidget {
  const LogoMark({super.key, this.size = 40, this.people = brand, this.bridge = sky});

  final double size;
  final Color people, bridge;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size(size * 78 / 79, size), painter: _LogoPainter(people, bridge));
}

class _LogoPainter extends CustomPainter {
  const _LogoPainter(this.people, this.bridge);

  final Color people, bridge;

  @override
  void paint(Canvas canvas, Size size) {
    canvas
      ..scale(size.height / 79)
      ..translate(-9, -9);
    final stroke = Paint()
      ..style = PaintingStyle.stroke
      ..color = bridge
      ..strokeWidth = 12;
    canvas.drawPath(parsePath('M20 44A28 28 0 0 0 76 44'), stroke);
    stroke
      ..color = people
      ..strokeWidth = 14
      ..strokeCap = StrokeCap.round;
    canvas
      ..drawPath(parsePath('M20 44V81M76 44V81'), stroke)
      ..drawCircle(const Offset(20, 20), 11, Paint()..color = people)
      ..drawCircle(const Offset(76, 20), 11, Paint()..color = people);
  }

  @override
  bool shouldRepaint(_LogoPainter old) => old.people != people || old.bridge != bridge;
}

/// Progress drawn as the logo's bridge: each finished stage adds a span.
class BridgeProgress extends StatelessWidget {
  const BridgeProgress(this.status, {super.key, this.showNames = false});

  final String status;
  final bool showNames;

  @override
  Widget build(BuildContext context) {
    final stage = stageOf(status);
    return Semantics(
      label: '${context.t('Stage')} ${stage + 1}/${stages.length}: ${context.t(stages[stage])}',
      excludeSemantics: true,
      child: Column(
        children: [
          CustomPaint(
            size: Size(double.infinity, showNames ? 45 : 34),
            painter: _BridgePainter(stage, showNames),
          ),
          // Large letters do not fit four times in a row, so then only the current stage is named.
          if (showNames && MediaQuery.textScalerOf(context).scale(14) > 17)
            Align(
              alignment: Alignment.centerLeft,
              child: Text(
                context.t(stages[stage]),
                style: t14.copyWith(color: brand, fontWeight: FontWeight.bold),
              ),
            )
          else if (showNames)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final (i, name) in stages.indexed)
                    Expanded(
                      flex: i == 0 || i == 3 ? 2 : 3,
                      child: Text(
                        context.t(name),
                        textAlign: [
                          TextAlign.left,
                          TextAlign.center,
                          TextAlign.center,
                          TextAlign.right,
                        ][i],
                        style: i == stage
                            ? t14.copyWith(color: brand, fontWeight: FontWeight.bold)
                            : t14,
                      ),
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _BridgePainter extends CustomPainter {
  const _BridgePainter(this.stage, this.large);

  final int stage;
  final bool large;

  @override
  void paint(Canvas canvas, Size size) {
    final r = large ? 7.0 : 5.0, sag = large ? 16.0 : 11.0;
    final step = (size.width - 2 * r - 2) / 3, neck = 2 * r + 5;
    double x(int i) => r + 1 + i * step;
    final line = Paint()..style = PaintingStyle.stroke;
    for (var i = 0; i < 3; i++) {
      canvas.drawPath(
        Path()
          ..moveTo(x(i), neck + 2)
          ..quadraticBezierTo(x(i) + step / 2, neck + 2 + sag * 1.6, x(i + 1), neck + 2),
        line
          ..color = i < stage ? brand : lineColor
          ..strokeWidth = large ? 5 : 4,
      );
    }
    line
      ..strokeWidth = large ? 7 : 5
      ..strokeCap = StrokeCap.round;
    for (var i = 0; i < 4; i++) {
      final color = i <= stage ? brand : lineColor;
      canvas
        ..drawLine(
          Offset(x(i), neck + 1),
          Offset(x(i), neck + (large ? 21 : 13)),
          line..color = color,
        )
        ..drawCircle(Offset(x(i), r + 1), r, Paint()..color = color);
    }
  }

  @override
  bool shouldRepaint(_BridgePainter old) => old.stage != stage;
}

/// A button that shows progress and cannot be pressed twice while it works.
class BusyButton extends StatelessWidget {
  const BusyButton(this.label, {super.key, required this.busy, required this.onPressed});

  final String label;
  final bool busy;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => FilledButton(
    onPressed: busy ? null : onPressed,
    child: busy
        ? Semantics(
            label: '$label, ${context.t('working')}',
            child: const SizedBox.square(
              dimension: 24,
              child: CircularProgressIndicator(strokeWidth: 3, color: brand),
            ),
          )
        : Text(label),
  );
}

class BackIcon extends StatelessWidget {
  const BackIcon({super.key, this.color = ink});

  final Color color;

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: context.t('Back'),
    onPressed: () => Navigator.maybePop(context),
    icon: AppIcon(Glyph.back, color: color),
  );
}

AppBar pageBar(String title, {List<Widget>? actions}) =>
    AppBar(leading: const BackIcon(), title: Text(title), actions: actions);

/// A label above any input.
class Labelled extends StatelessWidget {
  const Labelled(this.label, {super.key, required this.child});

  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(label, style: t16b),
      const SizedBox(height: 8),
      child,
    ],
  );
}

/// Text that gets smaller instead of breaking inside a word when the phone uses large letters.
class OneLine extends StatelessWidget {
  const OneLine(this.text, {super.key, this.style});

  final String text;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    child: Text(text, style: style),
  );
}

/// A line with a name on the left and its value on the right.
class Fact extends StatelessWidget {
  const Fact(this.name, this.value, {super.key, this.last = false});

  final String name, value;
  final bool last;

  @override
  Widget build(BuildContext context) {
    final label = Text(name, style: t16.copyWith(color: iron)), text = Text(value, style: t16b);
    // Large letters need the whole width.
    final stacked = MediaQuery.textScalerOf(context).scale(16) > 20;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(vertical: 12),
      decoration: BoxDecoration(
        border: last ? null : const Border(bottom: BorderSide(color: lineColor)),
      ),
      child: stacked
          ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [label, text])
          : Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(width: 112, child: label),
                const SizedBox(width: 16),
                Expanded(child: text),
              ],
            ),
    );
  }
}

/// Stands in for a photo that does not exist. A stock picture would look like the real place.
class NoPhoto extends StatelessWidget {
  const NoPhoto(this.title, {super.key, this.ratio = 2});

  final String title;
  final double ratio;

  @override
  Widget build(BuildContext context) => AspectRatio(
    aspectRatio: ratio,
    child: Container(
      alignment: Alignment.bottomLeft,
      padding: const EdgeInsets.all(12),
      decoration: const BoxDecoration(color: ink, borderRadius: radius),
      child: Text(
        title,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: t14.copyWith(color: Colors.white, fontWeight: FontWeight.bold),
      ),
    ),
  );
}

/// A photo from the server, which needs the sign-in token. The server draws the geotag on it.
class ServerPhoto extends StatelessWidget {
  const ServerPhoto(
    this.path, {
    super.key,
    this.ratio = 4 / 3,
    this.small = true,
    this.rounded = true,
    this.showTag = true,
    this.missing,
  });

  final String path;

  /// Null fills the top of a [PhotoPage].
  final double? ratio;
  final bool small, rounded;

  /// Thumbnails are too small to read a tag.
  final bool showTag;
  final Widget? missing;

  @override
  Widget build(BuildContext context) {
    final api = AppScope.of(context).api;
    // The server cuts the photo before it draws the tag, so the tag is always complete.
    final image = Image.network(
      api.uri(path, {
        'crop': (ratio ?? PhotoPage.ratio).toStringAsFixed(2),
        if (small) 'small': 'true',
        if (!showTag) 'tag': 'false',
      }).toString(),
      headers: api.authHeaders,
      fit: BoxFit.cover,
      width: double.infinity,
      height: double.infinity,
      cacheWidth: small ? 800 : 1080,
      semanticLabel: context.t('Photo of the problem'),
      errorBuilder: (_, _, _) =>
          missing ?? Center(child: Text(context.t('Photo not available'), style: t14)),
    );
    final framed = ClipRRect(
      borderRadius: rounded ? radius : BorderRadius.zero,
      child: ColoredBox(color: page, child: image),
    );
    return ratio == null ? framed : AspectRatio(aspectRatio: ratio!, child: framed);
  }
}

/// Darkens a photo where words stand on it.
class Fade extends StatelessWidget {
  const Fade({super.key, this.top = false, this.height = 130});

  final bool top;
  final double height;

  @override
  Widget build(BuildContext context) => Positioned(
    left: 0,
    right: 0,
    top: top ? 0 : null,
    bottom: top ? null : 0,
    height: height,
    child: IgnorePointer(
      child: DecoratedBox(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: top ? Alignment.topCenter : Alignment.bottomCenter,
            end: top ? Alignment.bottomCenter : Alignment.topCenter,
            colors: const [Color(0xd917191d), Color(0x0017191d)],
          ),
        ),
      ),
    ),
  );
}

/// A page with a photo on top and its content on a white sheet below.
class PhotoPage extends StatelessWidget {
  const PhotoPage({
    super.key,
    required this.photo,
    required this.children,
    this.title = '',
    this.action,
    this.bottom,
    this.onRefresh,
  });

  static const ratio = 1.15;

  final Widget photo;
  final List<Widget> children;
  final String title;
  final Widget? action, bottom;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    final list = ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: EdgeInsets.zero,
      children: [
        AspectRatio(
          aspectRatio: ratio,
          child: Stack(
            fit: StackFit.expand,
            children: [
              photo,
              const Fade(top: true),
              Align(
                alignment: Alignment.topCenter,
                child: SafeArea(
                  bottom: false,
                  child: SizedBox(
                    height: 64,
                    child: Row(
                      children: [
                        const SizedBox(width: 4),
                        const BackIcon(color: Colors.white),
                        Expanded(
                          child: Text(title, style: t16b.copyWith(color: Colors.white)),
                        ),
                        ?action,
                        const SizedBox(width: 12),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(24),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
        ),
      ],
    );
    return AnnotatedRegion(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        body: Column(
          children: [
            Expanded(
              child: onRefresh == null
                  ? list
                  : RefreshIndicator(onRefresh: onRefresh!, child: list),
            ),
            if (bottom != null)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.fromLTRB(24, 16, 24, 16),
                decoration: const BoxDecoration(
                  border: Border(top: BorderSide(color: lineColor)),
                ),
                child: SafeArea(top: false, child: bottom!),
              ),
          ],
        ),
      ),
    );
  }
}

/// The tag as the server will draw it, for a photo that is still on this phone.
class Geotag extends StatelessWidget {
  const Geotag(this.lines, {super.key});

  final List<String> lines;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    color: const Color(0xe017191d),
    padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 10),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final (i, line) in lines.indexed)
          Text(
            line,
            style: t14.copyWith(color: Colors.white, fontWeight: i == 0 ? FontWeight.bold : null),
          ),
      ],
    ),
  );
}

/// Quiet grey block for a note or a group of facts.
class Panel extends StatelessWidget {
  const Panel({super.key, required this.child, this.color = page});

  final Widget child;
  final Color color;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(color: color, borderRadius: radius),
    child: child,
  );
}

/// A message in the middle of an empty screen, with one way forward.
class CenterMessage extends StatelessWidget {
  const CenterMessage({
    super.key,
    required this.glyphs,
    required this.title,
    required this.text,
    this.action,
    this.onAction,
  });

  /// For a list or page that could not be loaded.
  CenterMessage.failed(
    String reason, {
    super.key,
    required VoidCallback retry,
    bool offline = false,
  }) : glyphs = [if (offline) Glyph.offline else Glyph.warn],
       title = offline ? 'Cannot reach TakrarSetu' : 'This did not work',
       text = reason,
       action = 'Try again',
       onAction = retry;

  final List<Glyph> glyphs;
  final String title, text;
  final String? action;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) => Center(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        spacing: 24,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            spacing: 24,
            children: [for (final g in glyphs) AppIcon(g, color: brand, size: 80)],
          ),
          Column(
            spacing: 8,
            children: [
              Text(context.t(title), style: t20, textAlign: TextAlign.center),
              Text(
                context.t(text),
                style: t16.copyWith(color: iron),
                textAlign: TextAlign.center,
              ),
            ],
          ),
          if (action != null) FilledButton(onPressed: onAction, child: Text(context.t(action!))),
        ],
      ),
    ),
  );
}

/// A page that scrolls when it is too small, with its buttons kept at the bottom.
class FormPage extends StatelessWidget {
  const FormPage({super.key, required this.children, required this.actions});

  final List<Widget> children, actions;

  @override
  Widget build(BuildContext context) => SafeArea(
    top: false,
    child: Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
            children: [
              for (final child in children)
                Padding(padding: const EdgeInsets.only(bottom: 20), child: child),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 8, 24, 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: actions,
          ),
        ),
      ],
    ),
  );
}
