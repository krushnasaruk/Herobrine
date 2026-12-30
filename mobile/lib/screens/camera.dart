import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geolocator/geolocator.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../style.dart';

/// The server refuses anything less exact.
const _maxAccuracy = 200.0;
const _maxAge = Duration(minutes: 1);

/// Opens the camera and returns the photo the user accepted. There is no gallery.
Future<SpotPhoto?> takeSpotPhoto(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<SpotPhoto>(builder: (_) => const CameraScreen()));

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key});

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

enum _Blocked { permission, locationOff, camera }

class _CameraScreenState extends State<CameraScreen> with WidgetsBindingObserver {
  CameraController? _camera;
  StreamSubscription<Position>? _places;
  Position? _place;
  _Blocked? _blocked;
  bool _starting = false, _taking = false, _wasPaused = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _start();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _stop();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // A permission question only makes the app inactive, so it does not restart the camera.
    if (state == AppLifecycleState.paused) {
      _wasPaused = true;
      setState(_stop);
    } else if (state == AppLifecycleState.resumed && _wasPaused) {
      _wasPaused = false;
      _start();
    }
  }

  void _stop() {
    _places?.cancel();
    _camera?.dispose();
    _places = _camera = null;
    _place = null;
  }

  void _block(_Blocked reason) {
    if (mounted) setState(() => _blocked = reason);
  }

  Future<void> _start() async {
    if (_starting) return;
    _starting = true;
    setState(() => _blocked = null);
    CameraController? camera;
    try {
      if (!await Geolocator.isLocationServiceEnabled()) return _block(_Blocked.locationOff);
      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied ||
          permission == LocationPermission.deniedForever) {
        return _block(_Blocked.permission);
      }
      final cameras = await availableCameras();
      if (cameras.isEmpty) return _block(_Blocked.camera);
      camera = CameraController(
        cameras.firstWhere(
          (c) => c.lensDirection == CameraLensDirection.back,
          orElse: () => cameras.first,
        ),
        ResolutionPreset.veryHigh,
        enableAudio: false,
      );
      await camera.initialize();
      if (!mounted || _wasPaused) return await camera.dispose();
      setState(() => _camera = camera);
      _places =
          Geolocator.getPositionStream(
            locationSettings: const LocationSettings(accuracy: LocationAccuracy.best),
          ).listen(
            (place) => setState(() => _place = place),
            onError: (_) => _block(_Blocked.locationOff),
          );
    } on CameraException catch (e) {
      await camera?.dispose();
      _block(e.code.startsWith('CameraAccess') ? _Blocked.permission : _Blocked.camera);
    } finally {
      _starting = false;
    }
  }

  bool get _isReady {
    final place = _place;
    return place != null && !place.isMocked && place.accuracy <= _maxAccuracy;
  }

  Future<void> _take() async {
    final camera = _camera, place = _place;
    if (camera == null || place == null || _taking) return;
    if (DateTime.now().difference(place.timestamp) > _maxAge) {
      // The person may have moved since then, so wait for a new point.
      setState(() => _place = null);
      return;
    }
    setState(() => _taking = true);
    try {
      final file = await camera.takePicture();
      final photo = SpotPhoto(
        await file.readAsBytes(),
        place.latitude,
        place.longitude,
        place.accuracy,
        DateTime.now().toUtc(),
      );
      await File(file.path).delete();
      if (!mounted) return;
      final accepted = await Navigator.push(
        context,
        MaterialPageRoute<bool>(builder: (_) => CheckPhotoScreen(photo)),
      );
      if (accepted == true && mounted) Navigator.pop(context, photo);
    } on CameraException {
      if (mounted) showMessage(context, context.t('The camera did not work. Try again.'));
    } finally {
      if (mounted) setState(() => _taking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final blocked = _blocked, camera = _camera, place = _place;
    if (blocked != null) return _BlockedScreen(blocked, retry: _start);
    final white = t16.copyWith(color: Colors.white);
    return AnnotatedRegion(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        backgroundColor: night,
        body: SafeArea(
          child: Column(
            children: [
              SizedBox(
                height: 64,
                child: Row(
                  spacing: 4,
                  children: [
                    const SizedBox(width: 4),
                    IconButton(
                      tooltip: context.t('Close'),
                      onPressed: () => Navigator.pop(context),
                      icon: const AppIcon(Glyph.close, color: Colors.white),
                    ),
                    Expanded(
                      child: Text(
                        context.t('Take a photo of the problem'),
                        style: t20.copyWith(color: Colors.white),
                      ),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    if (camera != null)
                      ClipRect(
                        child: FittedBox(
                          fit: BoxFit.cover,
                          child: SizedBox(
                            width: 100,
                            height: 100 * camera.value.aspectRatio,
                            child: CameraPreview(camera),
                          ),
                        ),
                      )
                    else
                      const Center(child: CircularProgressIndicator(color: Colors.white)),
                    Positioned(left: 24, right: 24, bottom: 24, child: _placeNote(place)),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  spacing: 16,
                  children: [
                    Semantics(
                      button: true,
                      enabled: _isReady && camera != null && !_taking,
                      label: context.t('Take photo'),
                      child: GestureDetector(
                        onTap: _isReady ? _take : null,
                        child: Container(
                          width: 80,
                          height: 80,
                          padding: const EdgeInsets.all(6),
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            border: Border.all(color: Colors.white, width: 4),
                          ),
                          child: DecoratedBox(
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: _isReady && camera != null && !_taking
                                  ? Colors.white
                                  : Colors.white24,
                            ),
                          ),
                        ),
                      ),
                    ),
                    Text(
                      context.t('Stand at the problem. No gallery photos.'),
                      style: white,
                      textAlign: TextAlign.center,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _placeNote(Position? place) {
    final text = switch (place) {
      null => context.t('Finding your location…'),
      Position(isMocked: true) => context.t(
        'This phone is using a fake location. Turn it off to continue.',
      ),
      Position(accuracy: > _maxAccuracy) => context.t(
        'Location is only within {} m. Go outside, or allow exact location in settings.',
        place.accuracy.round(),
      ),
      _ => context.t('Location found, within {} m', place.accuracy.ceil()),
    };
    return Align(
      alignment: Alignment.bottomLeft,
      child: Semantics(
        liveRegion: true,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(
            color: const Color(0xf21c3049),
            borderRadius: BorderRadius.circular(4),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            spacing: 8,
            children: [
              const AppIcon(Glyph.pin, color: sky, size: 20),
              Flexible(
                child: Text(text, style: t16b.copyWith(color: Colors.white)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _BlockedScreen extends StatelessWidget {
  const _BlockedScreen(this.reason, {required this.retry});

  final _Blocked reason;
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: pageBar(context.t('Report a problem')),
    body: SafeArea(
      child: Column(
        children: [
          Expanded(
            child: reason == _Blocked.camera
                ? const CenterMessage(
                    glyphs: [Glyph.camera],
                    title: 'The camera did not start',
                    text: 'Close other apps that use the camera, then try again.',
                  )
                : const CenterMessage(
                    glyphs: [Glyph.camera, Glyph.pin],
                    title: 'Turn on camera and location',
                    text: 'We need a photo taken at the problem, with its location. This helps officers find it and stops false complaints.',
                  ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 12,
              children: [
                FilledButton(
                  onPressed: switch (reason) {
                    _Blocked.permission => Geolocator.openAppSettings,
                    _Blocked.locationOff => Geolocator.openLocationSettings,
                    _Blocked.camera => retry,
                  },
                  child: Text(
                    reason == _Blocked.camera
                        ? context.t('Try again')
                        : context.t('Open phone settings'),
                  ),
                ),
                OutlinedButton(
                  onPressed: () => Navigator.pop(context),
                  child: Text(context.t('Not now')),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

/// Shows the new photo and its place before it is used.
class CheckPhotoScreen extends StatelessWidget {
  const CheckPhotoScreen(this.photo, {super.key});

  final SpotPhoto photo;

  @override
  Widget build(BuildContext context) => Scaffold(
    extendBodyBehindAppBar: true,
    appBar: AppBar(
      backgroundColor: Colors.transparent,
      systemOverlayStyle: SystemUiOverlayStyle.light,
      leading: const BackIcon(color: Colors.white),
    ),
    body: SafeArea(
      top: false,
      child: CustomScrollView(
        slivers: [
          SliverFillRemaining(
            hasScrollBody: false,
            child: Column(
              children: [
                Expanded(
                  child: Container(
                    width: double.infinity,
                    constraints: const BoxConstraints(minHeight: 240),
                    color: deep,
                    foregroundDecoration: const BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment(0, -0.4),
                        colors: [Color(0xe61c3049), Color(0x001c3049)],
                      ),
                    ),
                    child: Stack(
                      children: [
                        Positioned.fill(
                          child: Image.memory(
                            photo.bytes,
                            fit: BoxFit.cover,
                            semanticLabel: context.t('The photo you just took'),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(24, 24, 24, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(context.t('Is the problem clear?'), style: t32),
                      const SizedBox(height: 8),
                      Fact(context.t('Taken'), dayAndTime(photo.takenAt, locale: context.language)),
                      Fact(context.t('Location'), coordinates(photo.latitude, photo.longitude)),
                      Fact(
                        context.t('Accuracy'),
                        context.t('Within {} m', photo.accuracy.ceil()),
                        last: true,
                      ),
                      const SizedBox(height: 8),
                      Text(
                        context.t(
                          'Neighbours see the photo if you share the complaint. Only officers see the location.',
                        ),
                        style: t14,
                      ),
                      const SizedBox(height: 16),
                      FilledButton(
                        onPressed: () => Navigator.pop(context, true),
                        child: Text(context.t('Use this photo')),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton(
                        onPressed: () => Navigator.pop(context),
                        child: Text(context.t('Take it again')),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}
