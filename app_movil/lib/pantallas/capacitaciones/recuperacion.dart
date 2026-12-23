import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';

/// Recuperación de una inasistencia (como `recuperacion.html`): RR. HH. edita todo (estado, justificación,
/// modalidad, responsable, fechas, material, observación y evidencia); el responsable solo confirma que se cumplió.
class PantallaRecuperacion extends StatefulWidget {
  const PantallaRecuperacion({super.key, required this.id});
  final int id;

  @override
  State<PantallaRecuperacion> createState() => _PantallaRecuperacionState();
}

class _PantallaRecuperacionState extends State<PantallaRecuperacion> {
  RecuperacionCap? _r;
  List<PersonaCap> _personas = const [];
  ApiError? _error;
  String _estado = '';
  String _justificacion = '';
  String _modalidad = '';
  int? _responsable;
  DateTime? _prevista;
  DateTime? _efectiva;
  final _url = TextEditingController();
  final _obs = TextEditingController();
  ArchivoSubir? _archivo;
  bool _guardando = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_r == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _url.dispose();
    _obs.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    final api = context.capacitaciones;
    try {
      final r = await api.recuperacion(widget.id);
      final personas = r.admin ? (await api.opciones()).personas : const <PersonaCap>[];
      if (!mounted) return;
      setState(() {
        _r = r;
        _personas = personas;
        _estado = r.estado;
        _justificacion = r.justificacion;
        _modalidad = r.modalidad;
        _responsable = r.responsable?.id;
        _prevista = r.fechaPrevista;
        _efectiva = r.fechaEfectiva;
        _url.text = r.recursoUrl;
        _obs.text = r.observacion;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _guardar() async {
    final r = _r!;
    if (!r.admin && _efectiva == null) {
      avisar(context, 'Indica la fecha en que se recuperó.', error: true);
      return;
    }
    setState(() => _guardando = true);
    final api = context.capacitaciones;
    final campos = r.admin
        ? <String, Object?>{
            'estado': _estado,
            'justificacion': _justificacion,
            'modalidad': _modalidad,
            'responsable': _responsable?.toString() ?? '',
            'fecha_prevista': _prevista == null ? '' : fechaIso(_prevista!),
            'fecha_efectiva': _efectiva == null ? '' : fechaIso(_efectiva!),
            'recurso_url': _url.text.trim(),
            'observacion': _obs.text.trim(),
          }
        : <String, Object?>{'fecha_efectiva': fechaIso(_efectiva!), 'recurso_url': _url.text.trim()};
    try {
      final texto = await api.guardarRecuperacion(widget.id, campos, archivo: _archivo);
      if (!mounted) return;
      avisar(context, texto);
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  List<DropdownMenuItem<String>> _items(String clave) => [
    for (final e in Eleccion.lista(_r!.opciones[clave])) DropdownMenuItem(value: e.valor, child: Text(e.texto)),
  ];

  Widget _fecha(String titulo, DateTime? v, void Function(DateTime) poner) => ListTile(
    contentPadding: EdgeInsets.zero,
    leading: const Icon(Icons.event_rounded),
    title: Text(titulo),
    subtitle: Text(fechaCap(v)),
    onTap: () async {
      final f = await elegirFecha(context, inicial: v);
      if (f != null) setState(() => poner(f));
    },
  );

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Recuperación')),
      body: _error != null
          ? Vacio(icono: Icons.lock_rounded, titulo: _error!.mensaje)
          : r == null
          ? const EsqueletoBandeja(filas: 5)
          : ListView(
              key: const Key('cap-recuperacion'),
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
              children: [
                Text(r.persona, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                Text('${r.capacitacion?.tema ?? ''} · ${fechaCap(r.capacitacion?.fecha)}', style: TextStyle(color: c.suave)),
                const SizedBox(height: 8),
                Chip2(r.estadoVisible, color: c.alerta),
                const SizedBox(height: 12),
                if (r.admin) ...[
                  DropdownButtonFormField<String>(
                    initialValue: _estado,
                    decoration: const InputDecoration(labelText: 'Estado'),
                    items: _items('estados'),
                    onChanged: (v) => setState(() => _estado = v ?? _estado),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: _justificacion,
                    decoration: const InputDecoration(labelText: 'Justificación'),
                    items: _items('justificaciones'),
                    onChanged: (v) => setState(() => _justificacion = v ?? ''),
                  ),
                  DropdownButtonFormField<String>(
                    initialValue: _modalidad.isEmpty ? null : _modalidad,
                    decoration: const InputDecoration(labelText: 'Modalidad'),
                    items: _items('modalidades'),
                    onChanged: (v) => setState(() => _modalidad = v ?? ''),
                  ),
                  DropdownButtonFormField<int?>(
                    initialValue: _personas.any((p) => p.id == _responsable) ? _responsable : null,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Responsable'),
                    items: [
                      const DropdownMenuItem<int?>(value: null, child: Text('—')),
                      for (final p in _personas)
                        DropdownMenuItem<int?>(
                          value: p.id,
                          child: Text(p.nombre, overflow: TextOverflow.ellipsis),
                        ),
                    ],
                    onChanged: (v) => setState(() => _responsable = v),
                  ),
                  _fecha('Fecha prevista', _prevista, (f) => _prevista = f),
                ],
                _fecha('Fecha en que se recuperó', _efectiva, (f) => _efectiva = f),
                TextField(
                  controller: _url,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(labelText: 'Material o enlace'),
                ),
                if (r.admin)
                  TextField(
                    controller: _obs,
                    maxLength: 300,
                    decoration: const InputDecoration(labelText: 'Observación (sin datos médicos)'),
                  ),
                const SizedBox(height: 8),
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.attach_file_rounded),
                    title: const Text('Evidencia de cumplimiento'),
                    subtitle: Text(
                      _archivo?.nombre ??
                          (r.j['evidencia'] != null ? 'Ya tiene una; elige otra para cambiarla' : 'Foto o archivo'),
                    ),
                    onTap: () async {
                      final a = await elegirDocumento(context, 'Evidencia de cumplimiento');
                      if (a != null) setState(() => _archivo = a);
                    },
                  ),
                ),
                const SizedBox(height: 16),
                BotonDegradado(
                  key: const Key('cap-guardar-recuperacion'),
                  texto: r.admin ? 'Guardar' : 'Confirmar que se cumplió',
                  icono: Icons.check_rounded,
                  cargando: _guardando,
                  alPulsar: _guardar,
                ),
              ],
            ),
    );
  }
}
