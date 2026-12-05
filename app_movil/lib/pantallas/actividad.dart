import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/agenda.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

const _clases = {
  'REUNION': 'Reunión',
  'LLAMADA': 'Llamada',
  'VISITA': 'Visita',
  'ENTREGA': 'Entrega',
  'INFORME': 'Informe',
  'SEGUIMIENTO': 'Seguimiento',
  'MANTENIMIENTO': 'Mantenimiento',
  'CAPACITACION': 'Capacitación',
  'AUDITORIA': 'Auditoría',
  'INTERNO': 'Interna',
  'OTRO': 'Otra',
};

String textoRecordatorio(int m) => m == 0
    ? 'A la hora'
    : m < 60
    ? '$m min antes'
    : m % 1440 == 0
    ? '${m ~/ 1440} ${m == 1440 ? 'día' : 'días'} antes'
    : '${m ~/ 60} h antes';

/// Detalle de una actividad en una hoja. Devuelve true si algo cambió (la agenda se recarga).
Future<bool?> mostrarActividad(BuildContext context, Actividad a, List<CalendarioAgenda> calendarios) {
  return showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _DetalleActividad(actividad: a, calendarios: calendarios),
  );
}

class _DetalleActividad extends StatefulWidget {
  const _DetalleActividad({required this.actividad, required this.calendarios});
  final Actividad actividad;
  final List<CalendarioAgenda> calendarios;

  @override
  State<_DetalleActividad> createState() => _DetalleActividadState();
}

class _DetalleActividadState extends State<_DetalleActividad> {
  bool _ocupado = false;

  Future<void> _estado(String estado) async {
    setState(() => _ocupado = true);
    try {
      await context.agenda.editar(widget.actividad.id, {'estado': estado});
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => _ocupado = false);
        avisar(context, e.mensaje, error: true);
      }
    }
  }

  Future<void> _editar() async {
    final nav = Navigator.of(context);
    final nueva = await nav.push<Actividad>(
      MaterialPageRoute(
        builder: (_) => PantallaFormActividad(
          actividad: widget.actividad,
          borrador: BorradorActividad.de(widget.actividad),
          calendarios: widget.calendarios,
        ),
      ),
    );
    if (nueva != null && mounted) nav.pop(true);
  }

  Future<void> _eliminar() async {
    final ok = await confirmar(
      context,
      '¿Eliminar la actividad?',
      texto: 'Se borra para todos los que la ven. No se puede deshacer.',
      si: 'Eliminar',
      peligro: true,
    );
    if (!ok || !mounted) return;
    setState(() => _ocupado = true);
    try {
      await context.agenda.eliminar(widget.actividad.id);
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => _ocupado = false);
        avisar(context, e.mensaje, error: true);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final a = widget.actividad;
    final color = Color(a.calendario?.argb ?? 0xFF64748B);
    final cuando = a.todoElDia
        ? (mismoDia(a.inicio, a.fin) ? '${diaLargo(a.inicio)} · todo el día' : '${diaLargo(a.inicio)} – ${diaLargo(a.fin)}')
        : mismoDia(a.inicio, a.fin)
        ? '${diaLargo(a.inicio)} · ${hora(a.inicio)} – ${hora(a.fin)}'
        : '${diaLargo(a.inicio)} ${hora(a.inicio)} – ${diaLargo(a.fin)} ${hora(a.fin)}';
    Widget fila(IconData i, String t, {VoidCallback? alPulsar}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: InkWell(
        onTap: alPulsar,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(i, size: 21, color: c.suave),
            const SizedBox(width: 14),
            Expanded(
              child: Text(t, style: TextStyle(fontSize: 15, height: 1.35, color: alPulsar == null ? c.texto : c.acento)),
            ),
          ],
        ),
      ),
    );
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * .88),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(22, 0, 22, 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    width: 14,
                    height: 14,
                    margin: const EdgeInsets.only(top: 9, right: 12),
                    decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(5)),
                  ),
                  Expanded(
                    child: Text(
                      a.titulo,
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w700,
                        letterSpacing: -.3,
                        height: 1.25,
                        color: c.texto,
                        decoration: a.completada || a.cancelada ? TextDecoration.lineThrough : null,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  Chip2(a.claseVisible, color: c.acento),
                  Chip2(a.estadoVisible, color: a.completada ? c.ok : (a.cancelada ? c.suave : c.alerta)),
                  if (a.prioridad == 'ALTA' || a.prioridad == 'URGENTE') Chip2(a.prioridadVisible, color: c.error),
                ],
              ),
              const SizedBox(height: 10),
              fila(Icons.schedule_rounded, cuando),
              if (a.ubicacion.isNotEmpty) fila(Icons.place_outlined, a.ubicacion),
              if (a.calendario != null) fila(Icons.layers_outlined, a.calendario!.nombre),
              if (a.participantes.isNotEmpty) fila(Icons.group_outlined, a.participantes.map((p) => p.nombre).join(', ')),
              if (a.recordatorios.isNotEmpty)
                fila(Icons.notifications_none_rounded, a.recordatorios.map(textoRecordatorio).join(' · ')),
              if (a.enlace.isNotEmpty) fila(Icons.link_rounded, a.enlace, alPulsar: () => launchUrl(Uri.parse(a.enlace))),
              if (a.descripcion.isNotEmpty) fila(Icons.notes_rounded, a.descripcion),
              const SizedBox(height: 14),
              if (a.puedeEditar)
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.tonalIcon(
                        onPressed: _ocupado ? null : _editar,
                        icon: const Icon(Icons.edit_outlined),
                        label: const Text('Editar'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: FilledButton.icon(
                        onPressed: _ocupado ? null : () => _estado(a.completada ? 'PROGRAMADA' : 'COMPLETADA'),
                        icon: Icon(a.completada ? Icons.replay_rounded : Icons.check_rounded),
                        label: Text(a.completada ? 'Reabrir' : 'Completar'),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Eliminar',
                      onPressed: _ocupado ? null : _eliminar,
                      icon: Icon(Icons.delete_outline_rounded, color: c.error),
                    ),
                  ],
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Crear o editar una actividad. Devuelve la actividad guardada.
class PantallaFormActividad extends StatefulWidget {
  const PantallaFormActividad({super.key, required this.borrador, required this.calendarios, this.actividad});
  final BorradorActividad borrador;
  final List<CalendarioAgenda> calendarios;

  /// null = nueva.
  final Actividad? actividad;

  @override
  State<PantallaFormActividad> createState() => _PantallaFormActividadState();
}

class _PantallaFormActividadState extends State<PantallaFormActividad> {
  late final BorradorActividad _b = widget.borrador;
  late final _titulo = TextEditingController(text: _b.titulo);
  late final _ubicacion = TextEditingController(text: _b.ubicacion);
  late final _descripcion = TextEditingController(text: _b.descripcion);
  bool _guardando = false;
  String? _errorTitulo;

  @override
  void initState() {
    super.initState();
    final posibles = widget.calendarios.where((k) => k.puedeCrear).toList();
    if (_b.calendarioId == null && posibles.isNotEmpty) _b.calendarioId = posibles.first.id;
  }

  @override
  void dispose() {
    _titulo.dispose();
    _ubicacion.dispose();
    _descripcion.dispose();
    super.dispose();
  }

  Future<void> _fecha(bool inicio) async {
    final actual = inicio ? _b.inicio : _b.fin;
    final dia = await showDatePicker(
      context: context,
      initialDate: actual,
      firstDate: DateTime.now().subtract(const Duration(days: 365)),
      lastDate: DateTime.now().add(const Duration(days: 365 * 3)),
    );
    if (dia == null || !mounted) return;
    var nuevo = DateTime(dia.year, dia.month, dia.day, actual.hour, actual.minute);
    if (!_b.todoElDia) {
      final h = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(actual));
      if (h == null || !mounted) return;
      nuevo = DateTime(dia.year, dia.month, dia.day, h.hour, h.minute);
    }
    setState(() {
      if (inicio) {
        final dur = _b.fin.difference(_b.inicio);
        _b.inicio = nuevo;
        if (_b.fin.isBefore(nuevo)) _b.fin = nuevo.add(dur.isNegative ? const Duration(hours: 1) : dur);
      } else {
        _b.fin = nuevo.isBefore(_b.inicio) ? _b.inicio : nuevo;
      }
    });
  }

  Future<void> _invitar() async {
    List<Invitado> todos;
    try {
      todos = await context.agenda.personas();
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    final yo = context.sesion.usuario?.trabajadorId;
    final elegidos = {for (final p in _b.participantes) p.trabajadorId};
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SafeArea(
          child: ConstrainedBox(
            constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .75),
            child: ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 0, 4, 8),
                  child: Text('Invitar', style: Theme.of(ctx).textTheme.titleLarge),
                ),
                for (final p in todos.where((p) => p.trabajadorId != yo))
                  CheckboxListTile(
                    contentPadding: const EdgeInsets.symmetric(horizontal: 4),
                    controlAffinity: ListTileControlAffinity.leading,
                    title: Text(p.nombre),
                    value: elegidos.contains(p.trabajadorId),
                    onChanged: (v) {
                      set(() => v == true ? elegidos.add(p.trabajadorId) : elegidos.remove(p.trabajadorId));
                      setState(
                        () => _b.participantes = [
                          for (final q in todos)
                            if (elegidos.contains(q.trabajadorId)) q,
                        ],
                      );
                    },
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _guardar() async {
    _b
      ..titulo = _titulo.text
      ..ubicacion = _ubicacion.text
      ..descripcion = _descripcion.text;
    if (_b.titulo.trim().length < 2) {
      setState(() => _errorTitulo = 'Escribe un título.');
      return;
    }
    setState(() {
      _guardando = true;
      _errorTitulo = null;
    });
    try {
      final api = context.agenda;
      final a = widget.actividad == null ? await api.crear(_b) : await api.editar(widget.actividad!.id, _b.json());
      if (mounted) Navigator.pop(context, a);
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => _guardando = false);
        avisar(context, e.mensaje, error: true);
      }
    }
  }

  Widget _titulo2(String t) => Padding(
    padding: const EdgeInsets.fromLTRB(2, 22, 0, 8),
    child: Text(
      t,
      style: TextStyle(fontWeight: FontWeight.w700, color: context.col.suave, fontSize: 12.5, letterSpacing: .4),
    ),
  );

  Widget _momento(String etiqueta, DateTime f, bool inicio) {
    final c = context.col;
    return Expanded(
      child: Material(
        color: c.superficie2,
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: () => _fecha(inicio),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  etiqueta,
                  style: TextStyle(fontSize: 12, color: c.suave, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 3),
                Text(
                  '${f.day} ${const ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic'][f.month - 1]}${_b.todoElDia ? '' : ' · ${hora(f)}'}',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: c.texto),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final posibles = widget.calendarios.where((k) => k.puedeCrear).toList();
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(icon: const Icon(Icons.close_rounded), tooltip: 'Cerrar', onPressed: () => Navigator.pop(context)),
        title: Text(widget.actividad == null ? 'Nueva actividad' : 'Editar actividad'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: FilledButton(
              onPressed: _guardando ? null : _guardar,
              style: FilledButton.styleFrom(minimumSize: const Size(0, 42), padding: const EdgeInsets.symmetric(horizontal: 20)),
              child: _guardando
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('Guardar'),
            ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 40),
        children: [
          TextField(
            controller: _titulo,
            textCapitalization: TextCapitalization.sentences,
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
            decoration: InputDecoration(hintText: 'Título', errorText: _errorTitulo),
          ),
          _titulo2('CUÁNDO'),
          Row(children: [_momento('Inicio', _b.inicio, true), const SizedBox(width: 10), _momento('Fin', _b.fin, false)]),
          SwitchListTile(
            contentPadding: const EdgeInsets.symmetric(horizontal: 4),
            title: const Text('Todo el día'),
            value: _b.todoElDia,
            onChanged: (v) => setState(() {
              _b.todoElDia = v;
              if (v) {
                _b.inicio = DateTime(_b.inicio.year, _b.inicio.month, _b.inicio.day);
                _b.fin = DateTime(_b.fin.year, _b.fin.month, _b.fin.day, 23, 59);
              }
            }),
          ),
          if (posibles.isNotEmpty) ...[
            _titulo2('CALENDARIO'),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final k in posibles)
                  ChoiceChip(
                    avatar: CircleAvatar(backgroundColor: Color(k.argb), radius: 6),
                    showCheckmark: false,
                    label: Text(k.nombre),
                    selected: _b.calendarioId == k.id,
                    onSelected: (_) => setState(() => _b.calendarioId = k.id),
                  ),
              ],
            ),
          ],
          _titulo2('TIPO'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final e in _clases.entries)
                ChoiceChip(
                  showCheckmark: false,
                  label: Text(e.value),
                  selected: _b.clase == e.key,
                  onSelected: (_) => setState(() => _b.clase = e.key),
                ),
            ],
          ),
          _titulo2('PRIORIDAD'),
          SegmentedButton<String>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: 'BAJA', label: Text('Baja')),
              ButtonSegment(value: 'MEDIA', label: Text('Media')),
              ButtonSegment(value: 'ALTA', label: Text('Alta')),
              ButtonSegment(value: 'URGENTE', label: Text('Urgente')),
            ],
            selected: {_b.prioridad},
            onSelectionChanged: (s) => setState(() => _b.prioridad = s.first),
          ),
          _titulo2('LUGAR Y DETALLE'),
          TextField(
            controller: _ubicacion,
            decoration: InputDecoration(
              hintText: 'Lugar',
              prefixIcon: Icon(Icons.place_outlined, color: c.suave),
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _descripcion,
            minLines: 3,
            maxLines: 6,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(hintText: 'Descripción'),
          ),
          _titulo2('PARTICIPANTES'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final p in _b.participantes)
                InputChip(label: Text(p.nombre), onDeleted: () => setState(() => _b.participantes.remove(p))),
              ActionChip(
                avatar: const Icon(Icons.person_add_alt_1_rounded, size: 18),
                label: const Text('Invitar'),
                onPressed: _invitar,
              ),
            ],
          ),
          if (_b.participantes.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                'Con participantes, solo ellos y tú ven la actividad.',
                style: TextStyle(fontSize: 12.5, color: c.suave),
              ),
            ),
          _titulo2('RECORDATORIO'),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final m in const [0, 10, 30, 60, 1440])
                FilterChip(
                  showCheckmark: false,
                  label: Text(textoRecordatorio(m)),
                  selected: _b.recordatorios.contains(m),
                  onSelected: (v) => setState(() => v ? _b.recordatorios.add(m) : _b.recordatorios.remove(m)),
                ),
            ],
          ),
        ],
      ),
    );
  }
}
