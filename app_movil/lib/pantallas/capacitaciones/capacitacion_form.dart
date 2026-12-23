import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';

/// Programar o editar una capacitación (como `capacitacion_form.html`). La hora no va en el plan
/// (Decisión Gerente 2026-12-22): se define después en la ficha. Una ya dictada o cancelada solo corrige sus datos;
/// la fecha se cambia con «Reprogramar». Personal del LIMS que aún no está en capacitaciones se da de alta al guardar.
class PantallaFormCapacitacion extends StatefulWidget {
  const PantallaFormCapacitacion({super.key, this.ficha, this.origen});
  final Ficha? ficha;

  /// «Volver a dictar»: copia tema, origen, capacitador y convocados.
  final Ficha? origen;

  @override
  State<PantallaFormCapacitacion> createState() => _PantallaFormCapacitacionState();
}

class _PantallaFormCapacitacionState extends State<PantallaFormCapacitacion> {
  Opciones? _op;
  ApiError? _error;
  late final _tema = TextEditingController(text: (widget.ficha ?? widget.origen)?.tema ?? '');
  late final _duracion = TextEditingController(text: _num((widget.ficha ?? widget.origen)?.duracion ?? 1));
  late final _externo = TextEditingController(text: (widget.ficha ?? widget.origen)?.capacitadorExterno ?? '');
  final _porCorreo = TextEditingController();
  late String _clasificacion = widget.ficha?.clasificacion ?? widget.origen?.clasificacion ?? '';
  late String _tipo = widget.ficha?.tipo ?? widget.origen?.tipo ?? 'interna';
  late DateTime? _fecha = widget.ficha?.fechaProgramada;
  late int? _capacitador = (widget.ficha ?? widget.origen)?.capacitador?.id;
  late final Set<int> _convocados = {...?(widget.ficha ?? widget.origen)?.convocadosIds};
  final _delLims = <int>{};
  bool _todos = false;
  bool _guardando = false;
  Map<String, List<String>> _errores = const {};

  bool get _editar => widget.ficha != null;
  bool get _soloDatos => _editar && !widget.ficha!.programada;

  static String _num(double v) => v == v.roundToDouble() ? '${v.toInt()}' : '$v';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_op == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _tema.dispose();
    _duracion.dispose();
    _externo.dispose();
    _porCorreo.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final op = await context.capacitaciones.opciones();
      if (mounted) setState(() => _op = op);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _elegirPersonas() async {
    final op = _op!;
    final r = await Navigator.push<(Set<int>, Set<int>)>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            _ElegirPersonas(personas: op.personas, delLims: op.delLims, elegidos: _convocados, elegidosLims: _delLims),
      ),
    );
    if (r != null) {
      setState(() {
        _convocados
          ..clear()
          ..addAll(r.$1);
        _delLims
          ..clear()
          ..addAll(r.$2);
      });
    }
  }

  Future<void> _guardar() async {
    if (_fecha == null) {
      avisar(context, 'Elige la fecha programada.', error: true);
      return;
    }
    setState(() {
      _guardando = true;
      _errores = const {};
    });
    final api = context.capacitaciones;
    try {
      final (id, texto) = await api.guardarCapacitacion({
        'tema': _tema.text.trim(),
        'clasificacion': _clasificacion,
        'tipo': _tipo,
        'duracion_horas': _duracion.text.trim().replaceAll(',', '.'),
        'fecha_programada': fechaIso(_fecha!),
        'capacitador': _capacitador == null ? '' : '$_capacitador',
        'capacitador_externo': _externo.text.trim(),
        if (!_soloDatos) ...{
          'convocados': _convocados.toList(),
          'del_lims': _delLims.toList(),
          'todos': _todos,
          'por_correo': _porCorreo.text.trim(),
        },
        if (widget.origen != null) 'origen': widget.origen!.id,
      }, id: widget.ficha?.id);
      if (!mounted) return;
      avisar(context, texto);
      Navigator.pop(context, id);
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => _errores = e.campos);
      avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  String? _err(String campo) => _errores[campo]?.join(' ');

  @override
  Widget build(BuildContext context) {
    final op = _op;
    final c = context.col;
    final personas = {for (final p in op?.personas ?? <PersonaCap>[]) p.id: p};
    return Scaffold(
      appBar: AppBar(
        title: Text(_editar ? 'Editar capacitación' : (widget.origen != null ? 'Volver a dictar' : 'Programar capacitación')),
      ),
      body: _error != null
          ? Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : op == null
          ? const EsqueletoBandeja(filas: 6)
          : ListView(
              key: const Key('cap-form'),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
              children: [
                if (_soloDatos)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text(
                      'Ya se dictó o se canceló: solo se corrigen sus datos. La convocatoria y la asistencia quedan como están.',
                      style: TextStyle(color: c.alerta),
                    ),
                  ),
                TextField(
                  key: const Key('cap-form-tema'),
                  controller: _tema,
                  textCapitalization: TextCapitalization.sentences,
                  decoration: InputDecoration(labelText: 'Tema', errorText: _err('tema')),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  key: const Key('cap-form-clasificacion'),
                  initialValue: _clasificacion.isEmpty ? null : _clasificacion,
                  decoration: InputDecoration(labelText: 'Gestión o técnica', errorText: _err('clasificacion')),
                  items: [for (final e in op.clasificaciones) DropdownMenuItem(value: e.valor, child: Text(e.texto))],
                  onChanged: (v) => setState(() => _clasificacion = v ?? ''),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _tipo,
                  decoration: InputDecoration(
                    labelText: 'Origen',
                    helperText: 'Interna, externa o réplica interna de una externa.',
                    errorText: _err('tipo'),
                  ),
                  items: [for (final e in op.tipos) DropdownMenuItem(value: e.valor, child: Text(e.texto))],
                  onChanged: (v) => setState(() => _tipo = v ?? 'interna'),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        key: const Key('cap-form-duracion'),
                        controller: _duracion,
                        keyboardType: const TextInputType.numberWithOptions(decimal: true),
                        decoration: InputDecoration(labelText: 'Duración (h)', errorText: _err('duracion_horas')),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: InkWell(
                        key: const Key('cap-form-fecha'),
                        onTap: _editar
                            ? () => avisar(context, 'Para cambiar la fecha usa «Reprogramar» en la ficha.')
                            : () async {
                                final f = await elegirFecha(context, inicial: _fecha);
                                if (f != null) setState(() => _fecha = f);
                              },
                        child: InputDecorator(
                          decoration: InputDecoration(labelText: 'Fecha programada', errorText: _err('fecha_programada')),
                          child: Text(_fecha == null ? 'Elegir' : fechaCap(_fecha)),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<int?>(
                  key: const Key('cap-form-capacitador'),
                  initialValue: personas.containsKey(_capacitador) ? _capacitador : null,
                  isExpanded: true,
                  decoration: InputDecoration(labelText: 'Capacitador (personal VICAF)', errorText: _err('capacitador')),
                  items: [
                    const DropdownMenuItem<int?>(value: null, child: Text('— Externo o sin elegir —')),
                    for (final p in op.personas)
                      DropdownMenuItem<int?>(
                        value: p.id,
                        child: Text(p.nombre, overflow: TextOverflow.ellipsis),
                      ),
                  ],
                  onChanged: (v) => setState(() => _capacitador = v),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _externo,
                  decoration: const InputDecoration(
                    labelText: 'Capacitador externo',
                    helperText: 'Solo si no es personal VICAF.',
                  ),
                ),
                if (!_soloDatos) ...[
                  const SizedBox(height: 20),
                  Seccion(
                    icono: Icons.groups_rounded,
                    titulo: 'Personal convocado',
                    contador: _todos ? op.personas.length : _convocados.length + _delLims.length,
                    accion: TextButton(
                      key: const Key('cap-form-elegir'),
                      onPressed: _todos ? null : _elegirPersonas,
                      child: const Text('Elegir'),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        SwitchListTile(
                          contentPadding: EdgeInsets.zero,
                          value: _todos,
                          onChanged: (v) => setState(() => _todos = v),
                          title: const Text('Convocar a todos los activos'),
                        ),
                        if (!_todos)
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: [
                              for (final id in _convocados)
                                InputChip(
                                  label: Text(personas[id]?.nombre ?? '#$id'),
                                  onDeleted: () => setState(() => _convocados.remove(id)),
                                ),
                              for (final id in _delLims)
                                InputChip(
                                  avatar: const Icon(Icons.person_add_alt_rounded, size: 16),
                                  label: Text(op.delLims.where((p) => p.id == id).firstOrNull?.nombre ?? '#$id'),
                                  onDeleted: () => setState(() => _delLims.remove(id)),
                                ),
                            ],
                          ),
                        if (_err('convocados') != null || _err('del_lims') != null)
                          Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Text(
                              '${_err('convocados') ?? ''} ${_err('del_lims') ?? ''}'.trim(),
                              style: TextStyle(color: c.error, fontSize: 12.5),
                            ),
                          ),
                        const SizedBox(height: 8),
                        TextField(
                          controller: _porCorreo,
                          minLines: 1,
                          maxLines: 3,
                          keyboardType: TextInputType.emailAddress,
                          decoration: InputDecoration(
                            labelText: 'Convocar por correo',
                            hintText: 'ana@grupovicaf.com, luis@grupovicaf.com',
                            helperText: 'Solo personal registrado y activo; las altas se hacen en Personal.',
                            helperMaxLines: 2,
                            errorText: _err('por_correo'),
                            errorMaxLines: 3,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: 20),
                BotonDegradado(
                  key: const Key('cap-form-guardar'),
                  texto: _editar ? 'Guardar cambios' : 'Guardar y avisar al personal',
                  icono: Icons.check_rounded,
                  cargando: _guardando,
                  alPulsar: _guardar,
                ),
              ],
            ),
    );
  }
}

/// Selector de convocados con buscador y contador (como el de la web): personal activo y, aparte, personal del LIMS
/// que aún no está en capacitaciones.
class _ElegirPersonas extends StatefulWidget {
  const _ElegirPersonas({required this.personas, required this.delLims, required this.elegidos, required this.elegidosLims});
  final List<PersonaCap> personas;
  final List<PersonaCap> delLims;
  final Set<int> elegidos;
  final Set<int> elegidosLims;

  @override
  State<_ElegirPersonas> createState() => _ElegirPersonasState();
}

class _ElegirPersonasState extends State<_ElegirPersonas> {
  late final _sel = {...widget.elegidos};
  late final _selLims = {...widget.elegidosLims};
  String _q = '';

  bool _coincide(PersonaCap p) => _q.isEmpty || '${p.nombre} ${p.correo} ${p.cargo}'.toLowerCase().contains(_q.toLowerCase());

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final personas = widget.personas.where(_coincide).toList();
    final lims = widget.delLims.where(_coincide).toList();
    return Scaffold(
      appBar: AppBar(
        title: Text('${_sel.length + _selLims.length} convocados'),
        actions: [
          TextButton(
            key: const Key('cap-elegir-listo'),
            onPressed: () => Navigator.pop(context, (_sel, _selLims)),
            child: const Text('Listo'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
        children: [
          TextField(
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Nombre, correo o cargo'),
            onChanged: (v) => setState(() => _q = v.trim()),
          ),
          Row(
            children: [
              TextButton(
                onPressed: () => setState(() => _sel.addAll(personas.map((p) => p.id))),
                child: const Text('Marcar visibles'),
              ),
              TextButton(
                onPressed: () => setState(() => _sel.removeAll(personas.map((p) => p.id))),
                child: const Text('Quitar visibles'),
              ),
            ],
          ),
          for (final p in personas)
            CheckboxListTile(
              key: Key('cap-elegir-${p.id}'),
              value: _sel.contains(p.id),
              onChanged: (v) => setState(() => v == true ? _sel.add(p.id) : _sel.remove(p.id)),
              title: Text(p.nombre),
              subtitle: Text(p.detalle),
            ),
          if (lims.isNotEmpty) ...[
            const TituloGrupo('Del LIMS (se agregan al personal de capacitaciones)'),
            for (final p in lims)
              CheckboxListTile(
                value: _selLims.contains(p.id),
                onChanged: (v) => setState(() => v == true ? _selLims.add(p.id) : _selLims.remove(p.id)),
                title: Text(p.nombre),
                subtitle: Text(p.correo, style: TextStyle(color: c.suave)),
              ),
          ],
        ],
      ),
    );
  }
}
