import 'package:flutter/material.dart';

import '../api.dart';
import '../language.dart';
import '../models.dart';
import '../state.dart';
import '../style.dart';

/// Choose the village, town or taluka whose complaints are shown.
class AreaScreen extends StatefulWidget {
  const AreaScreen({super.key});

  @override
  State<AreaScreen> createState() => _AreaScreenState();
}

class _AreaScreenState extends State<AreaScreen> {
  List<Unit>? _talukas, _villages;
  Unit? _taluka;
  String? _chosen;
  ApiException? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _loadTalukas();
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
      final talukas = await _units({'unit_type': 'taluka'});
      if (mounted) setState(() => _talukas = talukas);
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
      final villages = await _units({'unit_type': 'village', 'parent_id': taluka.id});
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
                if (talukas == null)
                  const Center(child: CircularProgressIndicator())
                else
                  Labelled(
                    context.t('Taluka'),
                    child: DropdownButtonFormField<Unit>(
                      initialValue: _taluka,
                      isExpanded: true,
                      icon: const AppIcon(Glyph.down, color: iron),
                      hint: Text(context.t('Choose your taluka')),
                      items: [
                        for (final t in talukas)
                          DropdownMenuItem(value: t, child: Text(_talukaName(t))),
                      ],
                      onChanged: (t) => t == null ? null : _chooseTaluka(t),
                    ),
                  ),
                if (_taluka != null)
                  villages == null
                      ? const Center(child: CircularProgressIndicator())
                      : Labelled(
                          context.t('Village or town'),
                          child: RadioGroup<String>(
                            groupValue: _chosen,
                            onChanged: (id) => setState(() => _chosen = id),
                            child: Column(
                              children: [
                                for (final v in villages) _choice(v.id, v.name),
                                _choice(
                                  _taluka!.id,
                                  context.t('All of {} taluka', _talukaName(_taluka!)),
                                  context.t('Choose this if your village is not listed'),
                                ),
                              ],
                            ),
                          ),
                        ),
              ],
            ),
    );
  }

  String _talukaName(Unit taluka) => taluka.name.replaceFirst(RegExp(r' Taluka$'), '');

  Widget _choice(String id, String name, [String? note]) {
    final chosen = id == _chosen;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: chosen ? tint : null,
        borderRadius: chosen ? BorderRadius.circular(4) : null,
        border: chosen
            ? Border.all(color: brand, width: 2)
            : const Border(bottom: BorderSide(color: lineColor)),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: RadioListTile(
          value: id,
          title: Text(name, style: chosen ? t16b : t16),
          subtitle: note == null ? null : Text(note, style: t14),
          contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        ),
      ),
    );
  }
}
