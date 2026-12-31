import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geocoding/geocoding.dart';
import 'package:geolocator/geolocator.dart';

import '../api.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';

/// The names of the place where the phone is.
typedef PhonePlace = ({List<String> names, String district});

/// Asks the phone for its place, once. The phone looks up the names; the server gets no position.
/// Returns null without permission, position or connection.
Future<PhonePlace?> findPhonePlace() async {
  try {
    if (!await Geolocator.isLocationServiceEnabled()) return null;
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) permission = await Geolocator.requestPermission();
    if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
      return null;
    }
    final at = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(
        accuracy: LocationAccuracy.medium,
        timeLimit: Duration(seconds: 15),
      ),
    );
    // The stored names are English, whatever language the app shows.
    final found = await Geocoding(locale: const Locale('en', 'IN'))
        .placemarkFromCoordinates(at.latitude, at.longitude)
        .timeout(const Duration(seconds: 10));
    String clean(String? name) => (name ?? '').trim();
    final names = {
      for (final p in found) ...[clean(p.subLocality), clean(p.locality)],
    }..remove('');
    final district = found.map((p) => clean(p.subAdministrativeArea)).toSet().join(', ');
    return names.isEmpty || district.isEmpty
        ? null
        : (names: names.take(6).toList(), district: district);
  } on Exception {
    // No service, no connection or an unknown place: the user chooses from the list.
    return null;
  }
}

/// Finds the place where the user lives, who confirms it or chooses another one.
class AreaScreen extends StatefulWidget {
  const AreaScreen({super.key, this.findPlace = findPhonePlace});

  final Future<PhonePlace?> Function() findPlace;

  @override
  State<AreaScreen> createState() => _AreaScreenState();
}

class _AreaScreenState extends State<AreaScreen> {
  List<Unit>? _talukas, _villages;
  Unit? _taluka;
  String? _chosen;
  ApiException? _error;
  bool _busy = false, _finding = true, _choosing = false;
  Area? _found;

  @override
  void initState() {
    super.initState();
    _loadTalukas();
    _find();
  }

  Future<void> _find() async {
    setState(() => _finding = true);
    Area? found;
    try {
      final place = await widget.findPlace();
      if (place != null && mounted) {
        final answer = await AppScope.of(context).api
            .post('/citizen/detect-area', {'places': place.names, 'district': place.district});
        if (answer['area'] != null) found = Area.fromJson(answer['area']);
      }
    } on ApiException {
      // The list below shows the problem if the server cannot be reached.
    } on MissingPluginException {
      // This device has no location support.
    }
    if (!mounted) return;
    setState(() {
      _finding = false;
      _found = found;
      // A choice made in the meantime wins.
      if (found != null && _chosen == null && !_choosing) {
        _chosen = found.id;
      } else if (found == null) {
        _choosing = true;
      }
    });
  }

  Future<List<Unit>> _units(Map<String, String> query) async {
    final api = AppScope.of(context).api;
    final answer = await api.get('/hierarchy/units', query);
    return [for (final u in answer['items']) Unit.fromJson(u)]
      ..sort((a, b) => a.name.compareTo(b.name));
  }

  Future<void> _loadTalukas() async {
    setState(() => _error = null);
    try {
      // Municipal bodies sit beside the talukas. Below them are zones and wards.
      final lists = await Future.wait([
        _units({'unit_type': 'taluka'}),
        _units({'unit_type': 'urban_local_body'}),
      ]);
      if (mounted) setState(() => _talukas = [...lists[0], ...lists[1]]);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _chooseTaluka(Unit taluka) async {
    setState(() {
      _taluka = taluka;
      _villages = _chosen = _error = null;
    });
    try {
      final villages = await _units({'parent_id': taluka.id});
      if (mounted && _taluka == taluka) setState(() => _villages = villages);
    } on ApiException catch (e) {
      if (mounted && _taluka == taluka) setState(() => _error = e);
    }
  }

  Future<void> _save() async {
    setState(() => _busy = true);
    try {
      await AppScope.of(context).session.setArea(_chosen!);
      if (mounted) await Navigator.maybePop(context);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final canGoBack = Navigator.canPop(context);
    final talukas = _talukas, villages = _villages, error = _error;
    return Scaffold(
      appBar: AppBar(leading: canGoBack ? const BackIcon() : null),
      body: error != null
          ? CenterMessage.failed(
              error.message,
              offline: error.status == 0,
              retry: () => _taluka == null ? _loadTalukas() : _chooseTaluka(_taluka!),
            )
          : FormPage(
              actions: [
                BusyButton(
                  context.t('Save my area'),
                  busy: _busy,
                  onPressed: _chosen == null ? null : _save,
                ),
              ],
              children: [
                Text(context.t('Where do you live?'), style: t32),
                Text(
                  context.t(
                    'You will see and vote on complaints from this place. You can change it later.',
                  ),
                  style: t16.copyWith(color: iron),
                ),
                Semantics(liveRegion: true, child: _foundPanel()),
                if (_choosing) ...[
                  if (talukas == null)
                    const Center(child: CircularProgressIndicator())
                  else
                    Labelled(
                      context.t('Taluka or municipal body'),
                      child: DropdownButtonFormField<Unit>(
                        initialValue: _taluka,
                        isExpanded: true,
                        icon: const AppIcon(Glyph.down, color: iron),
                        hint: Text(context.t('Choose from the list')),
                        items: [
                          for (final t in talukas)
                            DropdownMenuItem(value: t, child: Text(_talukaName(t.name))),
                        ],
                        onChanged: (t) => t == null ? null : _chooseTaluka(t),
                      ),
                    ),
                  if (_taluka != null)
                    villages == null
                        ? const Center(child: CircularProgressIndicator())
                        : Labelled(
                            context.t('Village, town or ward'),
                            child: RadioGroup<String>(
                              groupValue: _chosen,
                              onChanged: (id) => setState(() => _chosen = id),
                              child: Column(
                                spacing: 10,
                                children: [
                                  for (final v in villages) _choice(v.id, v.name),
                                  _choice(
                                    _taluka!.id,
                                    _taluka!.isTaluka
                                        ? context.t('All of {} taluka', _talukaName(_taluka!.name))
                                        : context.t('All of {}', _taluka!.name),
                                    context.t('Choose this if your place is not listed'),
                                  ),
                                ],
                              ),
                            ),
                          ),
                ],
              ],
            ),
    );
  }

  Widget _foundPanel() {
    final found = _found;
    if (_finding) {
      return Panel(
        child: Row(
          spacing: 16,
          children: [
            const SizedBox.square(dimension: 24, child: CircularProgressIndicator(strokeWidth: 3)),
            Expanded(child: Text(context.t('Finding your village…'), style: t16b)),
          ],
        ),
      );
    }
    if (found == null) {
      return Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(context.t('We could not find your village'), style: t16b),
            Text(
              context.t('Choose it below. Only places in Nanded district are listed.'),
              style: t14,
            ),
            TextButton(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: _find,
              child: Text(context.t('Try again')),
            ),
          ],
        ),
      );
    }
    final chosen = _chosen == found.id;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          button: true,
          selected: chosen,
          child: InkWell(
            borderRadius: radius,
            onTap: () => setState(() {
              _chosen = found.id;
              _choosing = false;
            }),
            child: Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: chosen ? tint : Colors.white,
                borderRadius: radius,
                border: Border.all(color: chosen ? brand : border, width: chosen ? 2 : 1),
              ),
              child: Row(
                spacing: 16,
                children: [
                  const AppIcon(Glyph.pin, color: brand, size: 28),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(context.t('You seem to be in'), style: t14),
                        Text(
                          found.isTaluka
                              ? context.t('All of {} taluka', _talukaName(found.name))
                              : found.name,
                          style: t20,
                        ),
                        if (!found.isTaluka && found.parentName != null)
                          Text(found.parentName!, style: t14),
                      ],
                    ),
                  ),
                  if (chosen) const AppIcon(Glyph.check, color: brand),
                ],
              ),
            ),
          ),
        ),
        if (!_choosing)
          TextButton(
            style: TextButton.styleFrom(padding: EdgeInsets.zero),
            onPressed: () => setState(() => _choosing = true),
            child: Text(context.t('Choose another place')),
          ),
        Text(context.t('Your phone looked up the name. We do not save your position.'), style: t14),
      ],
    );
  }

  String _talukaName(String name) => name.replaceFirst(RegExp(r' Taluka$'), '');

  Widget _choice(String id, String name, [String? note]) {
    final chosen = id == _chosen;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: chosen ? tint : null,
        borderRadius: radius,
        border: Border.all(color: chosen ? brand : lineColor, width: chosen ? 2 : 1),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: RadioListTile(
          value: id,
          title: Text(name, style: chosen ? t16b : t16),
          subtitle: note == null ? null : Text(note, style: t14),
          contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
        ),
      ),
    );
  }
}
