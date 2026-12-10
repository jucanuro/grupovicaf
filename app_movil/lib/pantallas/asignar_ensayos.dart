import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// «Asignar ensayos» como la pantalla de escritorio (HU-LIMS-32, `solicitud_ensayo.js`): una tarjeta por ensayo pendiente
/// de la cotización con sus muestras (varias a la vez), técnico y entrega; «Para todos»; «Añadir ensayo» del catálogo;
/// corrección de lo ya asignado e incidencias. Al guardar el servidor arma una línea por muestra (proyectos/solicitudes.py).
/// Devuelve la solicitud guardada.
class PantallaAsignarEnsayos extends StatefulWidget {
  const PantallaAsignarEnsayos({super.key, required this.proyectoId});
  final int proyectoId;

  @override
  State<PantallaAsignarEnsayos> createState() => _PantallaAsignarEnsayosState();
}

class _PantallaAsignarEnsayosState extends State<PantallaAsignarEnsayos> {
  final _clave = const Uuid().v4();
  final _plazo = TextEditingController();
  EstadoAsignacion? _e;
  ApiError? _error;
  bool _guardando = false;

  DateTime _fechaSolicitud = DateTime.now();
  DateTime? _entrega;
  int? _tecTodos;
  DateTime? _fechaTodos;
  final _filas = <FilaAsignar>[];
  final _grupos = <GrupoAsignado>[];
  final _incidencias = <NuevaIncidencia>[];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_e == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _plazo.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final e = await context.lims.asignacion(widget.proyectoId);
      if (!mounted) return;
      setState(() {
        _e = e;
        _fechaSolicitud = e.fechaSolicitud ?? DateTime.now();
        _entrega = e.fechaEntrega;
        _plazoDesdeEntrega();
        _filas
          ..clear()
          ..addAll([
            for (final p in e.pendientes)
              FilaAsignar(clave: p.id, nombre: p.nombre, norma: p.norma, metodo: p.metodo)
                ..entrega = e.fechaEntrega
                // Como escritorio: con una sola muestra ya viene elegida.
                ..muestras.addAll(e.muestras.length == 1 ? [e.muestras.first.id] : const <int>[]),
          ]);
        final porServicio = <int, GrupoAsignado>{};
        for (final a in e.asignados) {
          porServicio.putIfAbsent(a.servicioId, () => GrupoAsignado(a.servicioId, a.nombre, a.norma, [])).lineas.add(a);
        }
        _grupos
          ..clear()
          ..addAll(porServicio.values);
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  // ---------------------------------------------------------------- fechas

  void _plazoDesdeEntrega() {
    final e = _entrega;
    _plazo.text = e == null ? '' : '${DateUtils.dateOnly(e).difference(DateUtils.dateOnly(_fechaSolicitud)).inDays}';
  }

  void _entregaDesdePlazo(String texto) {
    final dias = int.tryParse(texto.trim());
    if (dias == null || dias < 0) return;
    setState(() {
      _entrega = DateUtils.dateOnly(_fechaSolicitud).add(Duration(days: dias));
      _fechaPorDefecto();
    });
  }

  /// La fecha de cada ensayo arranca en la entrega programada si aún está vacía (como escritorio).
  void _fechaPorDefecto() {
    for (final f in _filas) {
      f.entrega ??= _entrega;
    }
  }

  Future<DateTime?> _dia(DateTime? inicial, String titulo) {
    final hoy = DateTime.now();
    return showDatePicker(
      context: context,
      initialDate: inicial ?? hoy,
      firstDate: hoy.subtract(const Duration(days: 365)),
      lastDate: hoy.add(const Duration(days: 365 * 2)),
      helpText: titulo,
    );
  }

  Future<int?> _tecnico(int? actual) async {
    final e = _e!;
    final t = await elegirOpcion<int>(
      context,
      titulo: 'Técnico',
      opciones: [for (final t in e.tecnicos) Opcion(t.id, t.nombre, Icons.person_rounded)],
      actual: actual,
    );
    return t;
  }

  String _nombreTecnico(int? id) =>
      id == null ? 'Técnico' : (_e!.tecnicos.where((t) => t.id == id).map((t) => t.nombre).firstOrNull ?? 'Técnico');

  // ---------------------------------------------------------------- muestras

  Future<void> _elegirMuestras(FilaAsignar f) async {
    final e = _e!;
    final sel = {...f.muestras};
    final tipos = {for (final m in e.muestras) m.tipo.isEmpty ? 'Sin tipo' : m.tipo}.toList();
    final listo = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SizedBox(
          height: MediaQuery.sizeOf(ctx).height * .85,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(18, 0, 18, 6),
                child: Text(f.nombre, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14),
                child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    ActionChip(
                      key: const Key('muestras-todas'),
                      label: Text('Todas (${e.muestras.length})'),
                      onPressed: () => set(() => sel.addAll(e.muestras.map((m) => m.id))),
                    ),
                    ActionChip(label: const Text('Ninguna'), onPressed: () => set(sel.clear)),
                    if (tipos.length > 1)
                      for (final t in tipos)
                        ActionChip(
                          label: Text('Solo $t'),
                          onPressed: () => set(() {
                            sel
                              ..clear()
                              ..addAll(e.muestras.where((m) => (m.tipo.isEmpty ? 'Sin tipo' : m.tipo) == t).map((m) => m.id));
                          }),
                        ),
                  ],
                ),
              ),
              const Divider(height: 18),
              Expanded(
                child: ListView(
                  children: [
                    for (final m in e.muestras)
                      CheckboxListTile(
                        key: Key('muestra-${m.id}'),
                        value: sel.contains(m.id),
                        onChanged: (v) => set(() => v == true ? sel.add(m.id) : sel.remove(m.id)),
                        title: Text(
                          m.codigo,
                          style: const TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w700),
                        ),
                        subtitle: Text(
                          [
                            m.tipo,
                            if (m.codigoCliente.isNotEmpty) 'ID cliente ${m.codigoCliente}',
                            m.elemento,
                            m.descripcion,
                          ].where((x) => x.isNotEmpty).join(' · '),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                ),
              ),
              SafeArea(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(16, 6, 16, 10),
                  child: FilledButton(
                    key: const Key('muestras-listo'),
                    onPressed: () => Navigator.pop(ctx, true),
                    child: Text('Listo · ${sel.length} muestra${sel.length == 1 ? '' : 's'}'),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
    if (listo == true && mounted) {
      setState(() {
        f.muestras
          ..clear()
          ..addAll(sel);
      });
    }
  }

  String _textoMuestras(FilaAsignar f) {
    final total = _e!.muestras.length;
    if (f.muestras.isEmpty) return 'Elegir muestras';
    if (f.muestras.length == total) return 'Todas ($total)';
    return '${f.muestras.length} muestra${f.muestras.length == 1 ? '' : 's'}';
  }

  // ---------------------------------------------------------------- adicionales e incidencias

  Future<void> _anadirEnsayo() async {
    final s = await showModalBottomSheet<ServicioCatalogo>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const _BuscarServicio(),
    );
    if (s == null || !mounted) return;
    setState(() {
      _filas.add(
        FilaAsignar(clave: null, servicioPk: s.id, nombre: s.nombre, norma: s.norma, metodo: s.metodo)
          ..entrega = _entrega
          ..muestras.addAll(_e!.muestras.length == 1 ? [_e!.muestras.first.id] : const <int>[]),
      );
      // Como escritorio: queda constancia en las incidencias de la solicitud.
      _incidencias.add(
        NuevaIncidencia(detalle: 'Ensayo adicional agregado: ${s.nombre}${s.norma.isEmpty ? '' : ' (${s.norma})'}.'),
      );
    });
  }

  Future<void> _incidencia({NuevaIncidencia? editar}) async {
    final i = await showDialog<NuevaIncidencia>(
      context: context,
      builder: (_) => _DialogoIncidencia(tecnicos: _e!.tecnicos, inicial: editar),
    );
    if (i == null || !mounted) return;
    setState(() {
      if (editar == null) {
        _incidencias.add(i);
      } else {
        _incidencias[_incidencias.indexOf(editar)] = i;
      }
    });
  }

  // ---------------------------------------------------------------- guardar

  Future<void> _guardar() async {
    final entrega = _entrega;
    if (entrega == null) {
      avisar(context, 'Indica la entrega programada (o el plazo en días).', error: true);
      return;
    }
    final incompletos = _filas.where((f) => f.parcial).toList();
    if (incompletos.isNotEmpty) {
      avisar(context, 'Completa o vacía: ${incompletos.map((f) => f.nombre).join(' · ')}', error: true);
      return;
    }
    setState(() => _guardando = true);
    try {
      final s = await context.lims.asignar(
        widget.proyectoId,
        fechaSolicitud: _fechaSolicitud,
        fechaEntrega: entrega,
        filas: _filas,
        grupos: _grupos,
        incidencias: _incidencias.where((i) => i.detalle.trim().isNotEmpty).toList(),
        clave: _clave,
      );
      if (!mounted) return;
      if (s.bloqueadas > 0) avisar(context, '${s.bloqueadas} línea(s) ya tienen resultado y no se modificaron.');
      if (s.omitidas > 0) avisar(context, 'Se guardó el avance. ${s.omitidas} fila(s) incompletas no se registraron.');
      Navigator.pop(context, s);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  int get _lineasPorGuardar => _filas.where((f) => f.completa).fold(0, (n, f) => n + f.muestras.length);

  @override
  Widget build(BuildContext context) {
    final e = _e;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        leading: const CloseButton(),
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Asignar ensayos'),
            if (e != null)
              Text(
                '${e.proyectoCodigo} · ${e.cotizacion} · ${e.muestras.length} muestra${e.muestras.length == 1 ? '' : 's'}',
                style: TextStyle(fontSize: 12, color: c.suave),
                overflow: TextOverflow.ellipsis,
              ),
          ],
        ),
      ),
      body: _error != null && e == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : e == null
          ? const EsqueletoBandeja(filas: 4)
          : _cuerpo(e),
      bottomNavigationBar: e == null
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Text(
                        _resumen(),
                        key: const Key('resumen-asignar'),
                        textAlign: TextAlign.center,
                        style: TextStyle(fontSize: 12.5, color: _filas.any((f) => f.parcial) ? c.error : c.suave),
                      ),
                    ),
                    BotonDegradado(
                      key: const Key('guardar-solicitud'),
                      texto: _guardando ? 'Guardando…' : 'Guardar solicitud',
                      icono: Icons.save_rounded,
                      cargando: _guardando,
                      alPulsar: _guardando ? null : _guardar,
                    ),
                  ],
                ),
              ),
            ),
    );
  }

  String _resumen() {
    final partes = <String>[];
    final lineas = _lineasPorGuardar;
    if (lineas > 0) partes.add('$lineas línea${lineas == 1 ? '' : 's'} de ensayo por guardar');
    final parciales = _filas.where((f) => f.parcial).length;
    if (parciales > 0) partes.add('$parciales ensayo${parciales == 1 ? '' : 's'} incompleto${parciales == 1 ? '' : 's'}');
    final cambios = _grupos.where((g) => g.cambiado).length;
    if (cambios > 0) partes.add('$cambios asignado${cambios == 1 ? '' : 's'} con cambios');
    final inc = _incidencias.where((i) => i.detalle.trim().isNotEmpty).length;
    if (inc > 0) partes.add('$inc incidencia${inc == 1 ? '' : 's'}');
    if (partes.isEmpty) {
      return _filas.isEmpty && _grupos.isNotEmpty
          ? 'Todos los ensayos están asignados. Puedes corregir técnico o entrega.'
          : 'Elige muestras, técnico y entrega en cada ensayo.';
    }
    return partes.join(' · ');
  }

  Widget _cuerpo(EstadoAsignacion e) {
    final c = context.col;
    return ListView(
      key: const Key('lista-asignar'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        // Cabecera de la solicitud (fecha, plazo y entrega programada).
        Seccion(
          icono: Icons.assignment_rounded,
          titulo: e.solicitudCodigo ?? 'Nueva solicitud',
          child: Column(
            children: [
              if (e.solicitudCodigo == null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text('El código SOL-… se asigna al guardar.', style: TextStyle(fontSize: 12.5, color: c.suave)),
                ),
              Row(
                children: [
                  Expanded(
                    child: _Campo(
                      clave: const Key('fecha-solicitud'),
                      etiqueta: 'Fecha de solicitud',
                      valor: fechaCorta(_fechaSolicitud),
                      alPulsar: () async {
                        final d = await _dia(_fechaSolicitud, 'Fecha de solicitud');
                        if (d != null) {
                          setState(() {
                            _fechaSolicitud = d;
                            _plazoDesdeEntrega();
                          });
                        }
                      },
                    ),
                  ),
                  const SizedBox(width: 8),
                  SizedBox(
                    width: 96,
                    child: TextField(
                      key: const Key('campo-plazo'),
                      controller: _plazo,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: 'Plazo (días)'),
                      onChanged: _entregaDesdePlazo,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              _Campo(
                clave: const Key('entrega-programada'),
                etiqueta: 'Entrega programada *',
                valor: _entrega == null ? 'Elegir fecha' : fechaCorta(_entrega),
                vacio: _entrega == null,
                alPulsar: () async {
                  final d = await _dia(_entrega, 'Entrega programada');
                  if (d != null) {
                    setState(() {
                      _entrega = d;
                      _plazoDesdeEntrega();
                      _fechaPorDefecto();
                    });
                  }
                },
              ),
            ],
          ),
        ),
        if (_filas.isNotEmpty) ...[
          const SizedBox(height: 8),
          Seccion(
            icono: Icons.group_work_rounded,
            titulo: 'Para todos',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: _Campo(
                        clave: const Key('tecnico-todos'),
                        etiqueta: 'Técnico para todos',
                        valor: _tecTodos == null ? 'Elegir' : _nombreTecnico(_tecTodos),
                        vacio: _tecTodos == null,
                        alPulsar: () async {
                          final t = await _tecnico(_tecTodos);
                          if (t != null) setState(() => _tecTodos = t);
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: _Campo(
                        clave: const Key('fecha-todos'),
                        etiqueta: 'Entrega para todos',
                        valor: fechaCorta(_fechaTodos ?? _entrega),
                        vacio: _fechaTodos == null && _entrega == null,
                        alPulsar: () async {
                          final d = await _dia(_fechaTodos ?? _entrega, 'Entrega para todos');
                          if (d != null) setState(() => _fechaTodos = d);
                        },
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    FilledButton.tonalIcon(
                      key: const Key('aplicar-todos'),
                      onPressed: () => setState(() {
                        final d = _fechaTodos ?? _entrega;
                        for (final f in _filas) {
                          if (_tecTodos != null) f.tecnicoId = _tecTodos;
                          if (d != null) f.entrega = d;
                        }
                      }),
                      icon: const Icon(Icons.done_all_rounded, size: 18),
                      label: const Text('Aplicar a todos'),
                    ),
                    OutlinedButton.icon(
                      key: const Key('todas-muestras-todos'),
                      onPressed: () => setState(() {
                        for (final f in _filas) {
                          f.muestras.addAll(e.muestras.map((m) => m.id));
                        }
                      }),
                      icon: const Icon(Icons.select_all_rounded, size: 18),
                      label: const Text('Todas las muestras'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
        const SizedBox(height: 8),
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 8, 8, 6),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  'ENSAYOS POR ASIGNAR (${_filas.length})',
                  style: TextStyle(fontSize: 11, letterSpacing: 1, color: c.suave, fontWeight: FontWeight.w700),
                ),
              ),
              if (e.puedeEditar)
                TextButton.icon(
                  key: const Key('anadir-ensayo'),
                  onPressed: _anadirEnsayo,
                  icon: const Icon(Icons.add_rounded, size: 18),
                  label: const Text('Añadir ensayo'),
                ),
            ],
          ),
        ),
        if (_filas.isEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
            child: Text(
              e.asignados.isEmpty ? 'La cotización no tiene ensayos.' : 'Todos los ensayos de la cotización ya están asignados.',
              style: TextStyle(color: c.suave),
            ),
          ),
        for (final (i, f) in _filas.indexed) _tarjetaFila(i, f),
        if (_grupos.isNotEmpty) ...[
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 14, 8, 6),
            child: Text(
              'YA ASIGNADOS (${_grupos.length})',
              style: TextStyle(fontSize: 11, letterSpacing: 1, color: c.suave, fontWeight: FontWeight.w700),
            ),
          ),
          for (final g in _grupos) _tarjetaGrupo(g, e.puedeEditar),
        ],
        const SizedBox(height: 8),
        Seccion(
          icono: Icons.report_problem_rounded,
          titulo: 'Incidencias',
          contador: e.incidencias.length + _incidencias.length,
          accion: TextButton.icon(
            key: const Key('agregar-incidencia'),
            onPressed: () => _incidencia(),
            icon: const Icon(Icons.add_rounded, size: 18),
            label: const Text('Agregar'),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (e.incidencias.isEmpty && _incidencias.isEmpty) Text('Sin incidencias.', style: TextStyle(color: c.suave)),
              for (final i in e.incidencias) TarjetaIncidencia(i),
              for (final i in _incidencias)
                TarjetaIncidencia(
                  Incidencia(
                    detalle: i.detalle,
                    cliente: i.cliente,
                    responsable: i.responsableId == null ? '' : _nombreTecnico(i.responsableId),
                    autorizada: i.autorizada,
                    fecha: i.fecha,
                  ),
                  nueva: true,
                  alEditar: () => _incidencia(editar: i),
                  alQuitar: () => setState(() => _incidencias.remove(i)),
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _tarjetaFila(int i, FilaAsignar f) {
    final c = context.col;
    final estado = f.completa
        ? Chip2('Listo', color: c.ok, icono: Icons.check_rounded)
        : f.parcial
        ? Chip2('Incompleto', color: c.error)
        : null;
    return Card(
      key: Key('fila-ensayo-$i'),
      shape: f.parcial
          ? RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
              side: BorderSide(color: c.error),
            )
          : null,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(f.nombre, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5)),
                      if (f.norma.isNotEmpty || f.metodo.isNotEmpty)
                        Text(
                          [f.norma, f.metodo].where((x) => x.isNotEmpty).join(' · '),
                          style: TextStyle(fontSize: 12, color: c.suave),
                        ),
                    ],
                  ),
                ),
                if (f.extra)
                  Padding(
                    padding: const EdgeInsets.only(left: 6),
                    child: Chip2('Adicional', color: c.alerta),
                  ),
                if (estado != null) Padding(padding: const EdgeInsets.only(left: 6), child: estado),
                if (f.extra)
                  IconButton(
                    tooltip: 'Quitar',
                    visualDensity: VisualDensity.compact,
                    icon: Icon(Icons.close_rounded, size: 19, color: c.error),
                    onPressed: () => setState(() => _filas.remove(f)),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                _Boton(
                  clave: Key('muestras-fila-$i'),
                  icono: Icons.science_rounded,
                  texto: _textoMuestras(f),
                  vacio: f.muestras.isEmpty,
                  alPulsar: () => _elegirMuestras(f),
                ),
                _Boton(
                  clave: Key('tecnico-fila-$i'),
                  icono: Icons.person_rounded,
                  texto: _nombreTecnico(f.tecnicoId),
                  vacio: f.tecnicoId == null,
                  alPulsar: () async {
                    final t = await _tecnico(f.tecnicoId);
                    if (t != null) setState(() => f.tecnicoId = t);
                  },
                ),
                _Boton(
                  clave: Key('entrega-fila-$i'),
                  icono: Icons.event_rounded,
                  texto: f.entrega == null ? 'Entrega' : fechaCorta(f.entrega),
                  vacio: f.entrega == null,
                  alPulsar: () async {
                    final d = await _dia(f.entrega ?? _entrega, 'Entrega de ${f.nombre}');
                    if (d != null) setState(() => f.entrega = d);
                  },
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _tarjetaGrupo(GrupoAsignado g, bool puedeEditar) {
    final c = context.col;
    final tecnicos = {for (final l in g.lineas) l.tecnico}.toList();
    final fechas = {for (final l in g.lineas) fechaCorta(l.fechaEntrega)}.toList();
    final editable = puedeEditar && g.bloqueadas < g.lineas.length;
    return Card(
      key: Key('grupo-${g.servicioId}'),
      child: Opacity(
        opacity: g.quitar ? .55 : 1,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 8, 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      g.nombre,
                      style: TextStyle(fontWeight: FontWeight.w700, decoration: g.quitar ? TextDecoration.lineThrough : null),
                    ),
                  ),
                  Chip2('${g.lineas.length} muestra${g.lineas.length == 1 ? '' : 's'}', color: c.acento),
                ],
              ),
              const SizedBox(height: 4),
              Text(
                [
                  g.tecnicoId != null ? _nombreTecnico(g.tecnicoId) : (tecnicos.length == 1 ? tecnicos.first : 'Varios técnicos'),
                  'Entrega ${g.entrega != null ? fechaCorta(g.entrega) : (fechas.length == 1 ? fechas.first : 'varias')}',
                ].join(' · '),
                style: TextStyle(fontSize: 12.5, color: g.cambiado && !g.quitar ? c.acento : c.suave),
              ),
              Text(
                g.lineas.map((l) => l.muestra).join(', '),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 11.5, color: c.suave, fontFamily: 'monospace'),
              ),
              if (g.bloqueadas > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Chip2(
                    '${g.bloqueadas} con resultado: no se cambian',
                    color: c.alerta,
                    icono: Icons.lock_outline_rounded,
                  ),
                ),
              if (editable)
                Wrap(
                  spacing: 2,
                  children: [
                    TextButton(
                      onPressed: g.quitar
                          ? null
                          : () async {
                              final t = await _tecnico(g.tecnicoId);
                              if (t != null) setState(() => g.tecnicoId = t);
                            },
                      child: const Text('Técnico'),
                    ),
                    TextButton(
                      onPressed: g.quitar
                          ? null
                          : () async {
                              final d = await _dia(g.entrega ?? g.lineas.first.fechaEntrega, 'Entrega de ${g.nombre}');
                              if (d != null) setState(() => g.entrega = d);
                            },
                      child: const Text('Entrega'),
                    ),
                    TextButton(
                      key: Key('quitar-grupo-${g.servicioId}'),
                      style: TextButton.styleFrom(foregroundColor: g.quitar ? c.acento : c.error),
                      onPressed: () => setState(() => g.quitar = !g.quitar),
                      child: Text(g.quitar ? 'Deshacer' : 'Quitar'),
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

/// Campo que se toca para elegir (fecha, técnico).
class _Campo extends StatelessWidget {
  const _Campo({required this.clave, required this.etiqueta, required this.valor, required this.alPulsar, this.vacio = false});
  final Key clave;
  final String etiqueta, valor;
  final VoidCallback alPulsar;
  final bool vacio;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return InkWell(
      key: clave,
      onTap: alPulsar,
      borderRadius: BorderRadius.circular(12),
      child: InputDecorator(
        decoration: InputDecoration(labelText: etiqueta),
        child: Text(
          valor,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontWeight: FontWeight.w700, color: vacio ? c.suave : c.acento),
        ),
      ),
    );
  }
}

class _Boton extends StatelessWidget {
  const _Boton({required this.clave, required this.icono, required this.texto, required this.alPulsar, this.vacio = false});
  final Key clave;
  final IconData icono;
  final String texto;
  final VoidCallback alPulsar;
  final bool vacio;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return OutlinedButton.icon(
      key: clave,
      onPressed: alPulsar,
      style: OutlinedButton.styleFrom(
        foregroundColor: vacio ? c.suave : c.texto,
        side: BorderSide(color: vacio ? c.borde : c.acento),
        visualDensity: VisualDensity.compact,
      ),
      icon: Icon(icono, size: 17, color: vacio ? c.suave : c.acento),
      label: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 180),
        child: Text(texto, maxLines: 1, overflow: TextOverflow.ellipsis),
      ),
    );
  }
}

/// Una incidencia (previa: solo lectura; nueva: se edita o se quita).
class TarjetaIncidencia extends StatelessWidget {
  const TarjetaIncidencia(this.i, {super.key, this.nueva = false, this.alEditar, this.alQuitar});
  final Incidencia i;
  final bool nueva;
  final VoidCallback? alEditar, alQuitar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.fromLTRB(10, 8, 4, 8),
      decoration: BoxDecoration(
        color: nueva ? c.acento.withValues(alpha: .05) : c.superficie2,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: nueva ? c.acento.withValues(alpha: .4) : c.borde),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(i.detalle, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
                const SizedBox(height: 2),
                Text(
                  [
                    if (i.fecha != null)
                      '${fechaCorta(i.fecha)} ${i.fecha!.hour.toString().padLeft(2, '0')}:${i.fecha!.minute.toString().padLeft(2, '0')}',
                    if (i.cliente.isNotEmpty) 'Cliente: ${i.cliente}',
                    if (i.responsable.isNotEmpty) 'Lab: ${i.responsable}',
                    i.autorizada ? 'Autorizada' : 'Sin autorizar',
                  ].join(' · '),
                  style: TextStyle(fontSize: 11.5, color: c.suave),
                ),
              ],
            ),
          ),
          if (alEditar != null)
            IconButton(
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.edit_outlined, size: 18),
              onPressed: alEditar,
            ),
          if (alQuitar != null)
            IconButton(
              visualDensity: VisualDensity.compact,
              icon: Icon(Icons.delete_outline_rounded, size: 18, color: c.error),
              onPressed: alQuitar,
            ),
        ],
      ),
    );
  }
}

class _DialogoIncidencia extends StatefulWidget {
  const _DialogoIncidencia({required this.tecnicos, this.inicial});
  final List<Tecnico> tecnicos;
  final NuevaIncidencia? inicial;

  @override
  State<_DialogoIncidencia> createState() => _DialogoIncidenciaState();
}

class _DialogoIncidenciaState extends State<_DialogoIncidencia> {
  late final _detalle = TextEditingController(text: widget.inicial?.detalle ?? '');
  late final _cliente = TextEditingController(text: widget.inicial?.cliente ?? '');
  late int? _responsable = widget.inicial?.responsableId;
  late bool _autorizada = widget.inicial?.autorizada ?? false;

  @override
  void dispose() {
    _detalle.dispose();
    _cliente.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.inicial == null ? 'Nueva incidencia' : 'Incidencia'),
      scrollable: true,
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            key: const Key('incidencia-detalle'),
            controller: _detalle,
            autofocus: true,
            minLines: 2,
            maxLines: 5,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(labelText: 'Detalle de la incidencia'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _cliente,
            textCapitalization: TextCapitalization.words,
            decoration: const InputDecoration(labelText: 'Representante del cliente'),
          ),
          const SizedBox(height: 10),
          InkWell(
            onTap: () async {
              final t = await elegirOpcion<int>(
                context,
                titulo: 'Responsable del laboratorio',
                opciones: [for (final t in widget.tecnicos) Opcion(t.id, t.nombre, Icons.person_rounded)],
                actual: _responsable,
              );
              if (t != null) setState(() => _responsable = t);
            },
            child: InputDecorator(
              decoration: const InputDecoration(labelText: 'Responsable del laboratorio'),
              child: Text(
                _responsable == null
                    ? 'Elegir'
                    : widget.tecnicos.where((t) => t.id == _responsable).map((t) => t.nombre).firstOrNull ?? 'Elegir',
              ),
            ),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Autorizada'),
            value: _autorizada,
            onChanged: (v) => setState(() => _autorizada = v),
          ),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancelar')),
        FilledButton(
          key: const Key('incidencia-guardar'),
          onPressed: () {
            if (_detalle.text.trim().isEmpty) return;
            Navigator.pop(
              context,
              NuevaIncidencia(
                detalle: _detalle.text.trim(),
                cliente: _cliente.text.trim(),
                responsableId: _responsable,
                autorizada: _autorizada,
                fecha: widget.inicial?.fecha,
              ),
            );
          },
          child: const Text('Listo'),
        ),
      ],
    );
  }
}

/// Buscador del catálogo para «Añadir ensayo» (como `api_buscar_servicios` en la web).
class _BuscarServicio extends StatefulWidget {
  const _BuscarServicio();

  @override
  State<_BuscarServicio> createState() => _BuscarServicioState();
}

class _BuscarServicioState extends State<_BuscarServicio> {
  List<ServicioCatalogo>? _lista;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_lista == null && _error == null) _buscar('');
  }

  Future<void> _buscar(String q) async {
    try {
      final l = await context.lims.catalogoServicios(q: q);
      if (mounted) setState(() => _lista = l);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final l = _lista;
    return SizedBox(
      height: MediaQuery.sizeOf(context).height * .85,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 4),
            child: SearchBar(
              key: const Key('buscar-servicio'),
              hintText: 'Ensayo, código o norma',
              leading: const Icon(Icons.search_rounded),
              elevation: const WidgetStatePropertyAll(0),
              onChanged: _buscar,
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 4, 20, 4),
            child: Text(
              'Si no estaba cotizado, entra a la cotización con precio 0 para ponerle precio después.',
              style: TextStyle(fontSize: 12, color: c.suave),
            ),
          ),
          Expanded(
            child: _error != null
                ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!)
                : l == null
                ? const Center(child: CircularProgressIndicator())
                : l.isEmpty
                ? const Vacio(icono: Icons.search_off_rounded, titulo: 'Sin resultados')
                : ListView.builder(
                    itemCount: l.length,
                    itemBuilder: (_, i) {
                      final s = l[i];
                      return ListTile(
                        title: Text(s.nombre),
                        subtitle: Text([s.codigo, s.norma, s.metodo].where((x) => x.isNotEmpty).join(' · ')),
                        onTap: () => Navigator.pop(context, s),
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}
