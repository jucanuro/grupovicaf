import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';

/// Registrar la ejecución (como `ejecucion.html`): fecha en que se dictó (no futura), asistentes (los convocados
/// marcados), fotos de la sesión con la cámara o la galería y el registro de asistencia firmado.
class PantallaEjecucion extends StatefulWidget {
  const PantallaEjecucion({super.key, required this.capId});
  final int capId;

  @override
  State<PantallaEjecucion> createState() => _PantallaEjecucionState();
}

class _PantallaEjecucionState extends State<PantallaEjecucion> {
  CapCorta? _cap;
  List<PersonaCap> _personas = const [];
  ApiError? _error;
  DateTime? _fecha;
  DateTime _hoy = DateTime.now();
  final _asistentes = <int>{};
  final _fotos = <ArchivoSubir>[];
  ArchivoSubir? _registro;
  bool _guardando = false;
  String _filtro = '';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_cap == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    try {
      final d = await context.capacitaciones.datosEjecucion(widget.capId);
      final cap = CapCorta(d['capacitacion'] as Map<String, dynamic>);
      if (d['puede_registrar'] != true) {
        setState(() => _error = ApiError(409, 'La ejecución ya está registrada.'));
        return;
      }
      final personas = [for (final p in d['personas'] as List) PersonaCap(p as Map<String, dynamic>)];
      final hoy = DateTime.parse(d['hoy'] as String);
      setState(() {
        _cap = cap;
        _personas = personas;
        _hoy = hoy;
        final prog = cap.fechaProgramada;
        _fecha = prog != null && !prog.isAfter(hoy) ? prog : hoy;
        _asistentes.addAll(personas.where((p) => p.convocado).map((p) => p.id));
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _agregarFotos() async {
    final f = await elegirFotos(context);
    if (f != null && mounted) setState(() => _fotos.addAll(f));
  }

  Future<void> _elegirRegistro() async {
    final a = await elegirDocumento(context, 'Registro de asistencia firmado');
    if (a != null && mounted) setState(() => _registro = a);
  }

  Future<void> _guardar() async {
    String? falta;
    if (_asistentes.isEmpty) falta = 'Marca al menos un asistente.';
    if (_fotos.isEmpty) falta ??= 'Agrega al menos una foto de la sesión.';
    if (_registro == null) falta ??= 'Adjunta el registro de asistencia firmado (foto o PDF).';
    if (falta != null) {
      avisar(context, falta, error: true);
      return;
    }
    setState(() => _guardando = true);
    final api = context.capacitaciones;
    try {
      final texto = await api.registrarEjecucion(
        widget.capId,
        fechaReal: _fecha!,
        asistentes: _asistentes.toList(),
        fotos: _fotos,
        registro: _registro!,
      );
      if (!mounted) return;
      avisar(context, texto);
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final cap = _cap;
    final visibles =
        _personas
            .where((p) => _filtro.isEmpty || '${p.nombre} ${p.correo} ${p.cargo}'.toLowerCase().contains(_filtro.toLowerCase()))
            .toList()
          ..sort((a, b) => (b.convocado ? 1 : 0) - (a.convocado ? 1 : 0));
    return Scaffold(
      appBar: AppBar(title: const Text('Registrar ejecución')),
      body: _error != null
          ? Vacio(icono: Icons.info_rounded, titulo: _error!.mensaje)
          : cap == null
          ? const EsqueletoBandeja(filas: 6)
          : ListView(
              key: const Key('cap-ejecucion'),
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
              children: [
                Text(cap.tema, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                Text('Programada ${cap.cuando}', style: TextStyle(color: c.suave)),
                const SizedBox(height: 12),
                Card(
                  child: ListTile(
                    key: const Key('cap-fecha-real'),
                    leading: const Icon(Icons.event_available_rounded),
                    title: const Text('Fecha en que se dictó'),
                    subtitle: Text(fechaCap(_fecha)),
                    trailing: const Icon(Icons.edit_calendar_rounded),
                    onTap: () async {
                      final f = await elegirFecha(context, inicial: _fecha, ultima: _hoy);
                      if (f != null) setState(() => _fecha = f);
                    },
                  ),
                ),
                Seccion(
                  icono: Icons.how_to_reg_rounded,
                  titulo: 'Asistentes',
                  contador: _asistentes.length,
                  child: Column(
                    children: [
                      TextField(
                        decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Buscar persona'),
                        onChanged: (v) => setState(() => _filtro = v),
                      ),
                      for (final p in visibles)
                        CheckboxListTile(
                          key: Key('cap-asistente-${p.id}'),
                          contentPadding: EdgeInsets.zero,
                          dense: true,
                          value: _asistentes.contains(p.id),
                          onChanged: (v) => setState(() => v == true ? _asistentes.add(p.id) : _asistentes.remove(p.id)),
                          title: Text(p.nombre),
                          subtitle: Text(p.convocado ? 'Convocado' : 'No convocado (adicional)'),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
                Seccion(
                  icono: Icons.photo_library_rounded,
                  titulo: 'Fotos de la sesión',
                  contador: _fotos.length,
                  accion: TextButton.icon(
                    key: const Key('cap-agregar-fotos'),
                    onPressed: _agregarFotos,
                    icon: const Icon(Icons.add_a_photo_rounded),
                    label: const Text('Agregar'),
                  ),
                  child: _fotos.isEmpty
                      ? Text('Toma o elige al menos una foto. Puedes sumar más después.', style: TextStyle(color: c.suave))
                      : FotosElegidas(_fotos, alQuitar: (i) => setState(() => _fotos.removeAt(i))),
                ),
                const SizedBox(height: 8),
                Card(
                  child: ListTile(
                    key: const Key('cap-registro-firmado'),
                    leading: const Icon(Icons.draw_rounded),
                    title: const Text('Registro de asistencia firmado'),
                    subtitle: Text(_registro?.nombre ?? 'Foto o PDF del registro en papel'),
                    trailing: Icon(
                      _registro == null ? Icons.upload_file_rounded : Icons.check_circle_rounded,
                      color: _registro == null ? null : c.ok,
                    ),
                    onTap: _elegirRegistro,
                  ),
                ),
                const SizedBox(height: 16),
                BotonDegradado(
                  key: const Key('cap-guardar-ejecucion'),
                  texto: 'Registrar ejecución',
                  icono: Icons.check_rounded,
                  cargando: _guardando,
                  alPulsar: _guardar,
                ),
              ],
            ),
    );
  }
}
