import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geolocator/geolocator.dart';
import 'package:url_launcher/url_launcher.dart';

import '../format.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';

/// The server refuses anything less exact, and a finished-work photo from further away.
const _maxAccuracy = 200.0, _maxCompletionAccuracy = 50.0, maxCompletionDistance = 100.0;
const _maxAge = Duration(minutes: 1);

/// Opens the camera and returns the photo the user accepted. There is no gallery.
Future<SpotPhoto?> takeSpotPhoto(BuildContext context) =>
    Navigator.push(context, MaterialPageRoute<SpotPhoto>(builder: (_) => const CameraScreen()));

/// The same camera for officers. It opens only near the place of the citizen's photo.
Future<SpotPhoto?> takeCompletionPhoto(BuildContext context, FieldCase target) => Navigator.push(
  context,
  MaterialPageRoute<SpotPhoto>(builder: (_) => CameraScreen(target: target)),
);

/// Metres from the citizen's photo, or null when the complaint has no photo place.
double? distanceTo(FieldCase target, double latitude, double longitude) => target.hasPlace
    ? Geolocator.distanceBetween(target.latitude!, target.longitude!, latitude, longitude)
    : null;

Future<void> openDirections(FieldCase target) => launchUrl(
  Uri.https('www.google.com', '/maps/dir/', {
    'api': '1',
    'destination': '${target.latitude},${target.longitude}',
  }),
  mode: LaunchMode.externalApplication,
);

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key, this.target});

  /// The case whose finished work is photographed, or null for a new complaint.
  final FieldCase? target;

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
    return place != null && !place.isMocked && place.accuracy <= _accuracyLimit && !_isFar;
  }

  double get _accuracyLimit => widget.target == null ? _maxAccuracy : _maxCompletionAccuracy;

  double? get _distance {
    final target = widget.target, place = _place;
    return target == null || place == null
        ? null
        : distanceTo(target, place.latitude, place.longitude);
  }

  bool get _isFar => (_distance ?? 0) > maxCompletionDistance;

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
        MaterialPageRoute<bool>(builder: (_) => CheckPhotoScreen(photo, target: widget.target)),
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
    if (blocked != null) {
      return _BlockedScreen(blocked, retry: _start, isStaff: widget.target != null);
    }
    final target = widget.target, isFar = _isFar && !(place?.isMocked ?? false);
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
                        context.t(
                          target == null
                              ? 'Take a photo of the problem'
                              : 'Photo of the finished work',
                        ),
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
                    if (target != null && target.hasPlace)
                      Positioned(left: 24, top: 16, child: _ReportedPhoto(target)),
                    if (isFar) ...[
                      const ColoredBox(color: Color(0x9917191d)),
                      Center(child: _FarAway(_distance!)),
                    ] else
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
                          child: Container(
                            alignment: Alignment.center,
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              color: _isReady && camera != null && !_taking
                                  ? Colors.white
                                  : Colors.white24,
                            ),
                            child: isFar ? const AppIcon(Glyph.lock, color: Colors.white) : null,
                          ),
                        ),
                      ),
                    ),
                    if (isFar)
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(
                          foregroundColor: Colors.white,
                          side: const BorderSide(color: Colors.white),
                        ),
                        onPressed: () => openDirections(target!),
                        icon: const AppIcon(Glyph.pin, color: Colors.white),
                        label: Text(context.t('Open directions')),
                      )
                    else
                      Text(
                        context.t(
                          target == null
                              ? 'Stand at the problem. No gallery photos.'
                              : 'Stand where the reported photo was taken. No gallery photos.',
                        ),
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
      Position(:final accuracy) when accuracy > _accuracyLimit => context.t(
        'Location is only within {} m. Go outside, or allow exact location in settings.',
        place.accuracy.round(),
      ),
      _ => context.t('Location found, within {} m', place.accuracy.ceil()),
    };
    final metres = _distance;
    if (_isReady && metres != null) {
      return Semantics(
        liveRegion: true,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: const BoxDecoration(color: good, borderRadius: radius),
          child: Row(
            spacing: 12,
            children: [
              const AppIcon(Glyph.check, color: Colors.white),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      context.t('You are at the place'),
                      style: t16b.copyWith(color: Colors.white),
                    ),
                    Text(
                      context.t('{} from the reported photo', distance(metres)),
                      style: t14.copyWith(color: Colors.white),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      );
    }
    return Align(
      alignment: Alignment.bottomLeft,
      child: Semantics(
        liveRegion: true,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          decoration: BoxDecoration(color: const Color(0xf217191d), borderRadius: radius),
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

/// The citizen's photo, so the officer can take the same view.
class _ReportedPhoto extends StatelessWidget {
  const _ReportedPhoto(this.target);

  final FieldCase target;

  @override
  Widget build(BuildContext context) => Container(
    width: 132,
    clipBehavior: Clip.antiAlias,
    decoration: BoxDecoration(
      color: ink,
      borderRadius: radius,
      border: Border.all(color: Colors.white, width: 2),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ServerPhoto('/staff/complaints/${target.id}/photo', showTag: false, rounded: false),
        Padding(
          padding: const EdgeInsets.all(8),
          child: Text(
            context.t('Reported photo'),
            style: t14.copyWith(color: Colors.white, fontWeight: FontWeight.bold),
          ),
        ),
      ],
    ),
  );
}

class _FarAway extends StatelessWidget {
  const _FarAway(this.metres);

  final double metres;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Container(
      margin: const EdgeInsets.fromLTRB(24, 120, 24, 24),
      padding: const EdgeInsets.all(20),
      decoration: const BoxDecoration(color: Colors.white, borderRadius: radius),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 4,
        children: [
          Text(distance(metres), style: t40.copyWith(color: danger)),
          Text(context.t('You are too far away'), style: t20),
          Text(
            context.t(
              'Go within {} m of the reported photo. The camera opens there.',
              maxCompletionDistance.round(),
            ),
            style: t16.copyWith(color: iron),
          ),
        ],
      ),
    ),
  );
}

class _BlockedScreen extends StatelessWidget {
  const _BlockedScreen(this.reason, {required this.retry, required this.isStaff});

  final bool isStaff;
  final _Blocked reason;
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: pageBar(context.t(isStaff ? 'Photo of the finished work' : 'Report a problem')),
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

/// Shows the new photo with its geotag before it is used.
class CheckPhotoScreen extends StatelessWidget {
  const CheckPhotoScreen(this.photo, {super.key, this.target});

  final SpotPhoto photo;
  final FieldCase? target;

  @override
  Widget build(BuildContext context) {
    final target = this.target;
    return PhotoPage(
      photo: PhotoWithTag(photo, place: target?.areaName),
      bottom: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.t('Use this photo')),
          ),
          OutlinedButton(
            onPressed: () => Navigator.pop(context),
            child: Text(context.t('Take it again')),
          ),
        ],
      ),
      children: [
        Text(
          context.t(target == null ? 'Is the problem clear?' : 'Is the finished work clear?'),
          style: t32,
        ),
        const SizedBox(height: 8),
        Text(
          context.t(
            target == null
                ? 'Neighbours see the photo if you share the complaint, with the village and date only. Officers also see the exact place.'
                : 'A supervisor compares it with the photo of the citizen.',
          ),
          style: t16.copyWith(color: iron),
        ),
      ],
    );
  }
}

/// A photo that is still on the phone, with the tag that the server will draw on it.
class PhotoWithTag extends StatelessWidget {
  const PhotoWithTag(this.photo, {super.key, this.place});

  final SpotPhoto photo;

  /// The village of the case. A citizen's own area is used without it.
  final String? place;

  @override
  Widget build(BuildContext context) {
    final name = place ?? AppScope.of(context).session.profile?.area?.name;
    return Stack(
      fit: StackFit.expand,
      children: [
        Image.memory(
          photo.bytes,
          fit: BoxFit.cover,
          cacheWidth: 1080,
          semanticLabel: context.t('The photo you just took'),
        ),
        Align(
          alignment: Alignment.bottomCenter,
          child: Geotag([
            ?name,
            '${coordinates(photo.latitude, photo.longitude)} (${photo.accuracy.ceil()} m)',
            dayAndTime(photo.takenAt, locale: context.language),
          ]),
        ),
      ],
    );
  }
}
