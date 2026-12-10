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
            // Una fila por unidad cotizada, llena en orden con las muestras y la entrega programada.
            for (final p in e.pendientes)
              FilaAsignar(clave: p.id, nombre: p.nombre, norma: p.norma, metodo: p.metodo, cantidad: p.cantidad)
                ..llenarEnOrden(p.cantidad, [for (final m in e.muestras) m.id], e.fechaEntrega),
          ]);
        final porServicio = <int, List<LineaAsignada>>{};
        for (final a in e.asignados) {
          porServicio.putIfAbsent(a.servicioId, () => []).add(a);
        }
        _grupos
          ..clear()
          ..addAll([
            for (final l in porServicio.values)
              GrupoAsignado(l.first.servicioId, l.first.nombre, l.first.norma, l)..abierto = false,
          ]);
        for (final g in _grupos) {
          g.abierto = !g.uniforme;
        }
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
      for (final l in f.lineas) {
        l.entrega ??= _entrega;
      }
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

  Future<int?> _elegirMuestra(int? actual) async {
    final e = _e!;
    final m = await elegirOpcion<int>(
      context,
      titulo: 'Muestra',
      opciones: [
        const Opcion(-1, '— Sin muestra —', Icons.block_rounded),
        for (final m in e.muestras)
          Opcion(
            m.id,
            [m.codigo, m.tipo, if (m.codigoCliente.isNotEmpty) 'ID ${m.codigoCliente}'].join(' · '),
            Icons.science_rounded,
          ),
      ],
      actual: actual ?? -1,
    );
    return m;
  }

  String _codigoMuestra(int? id) =>
      id == null ? 'Sin muestra' : (_e!.muestras.where((m) => m.id == id).map((m) => m.codigo).firstOrNull ?? 'Muestra');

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
          ..llenarEnOrden(1, _e!.muestras.length == 1 ? [_e!.muestras.first.id] : const <int>[], _entrega)
          ..abierto = true,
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

  int get _lineasPorGuardar => _filas.where((f) => f.completa).fold(0, (n, f) => n + f.listas.length);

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
    final pendientes = _filas.fold(0, (n, f) => n + f.pendientes);
    if (pendientes > 0) {
      partes.add('$pendientes fila${pendientes == 1 ? '' : 's'} sin técnico (no se guarda${pendientes == 1 ? '' : 'n'})');
    }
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
                          for (final l in f.lineas) {
                            if (_tecTodos != null) l.tecnicoId = _tecTodos;
                            if (d != null) l.entrega = d;
                          }
                        }
                      }),
                      icon: const Icon(Icons.done_all_rounded, size: 18),
                      label: const Text('Aplicar a todos'),
                    ),
                    OutlinedButton.icon(
                      key: const Key('todas-muestras-todos'),
                      onPressed: () => setState(() {
                        // Las filas sin muestra se llenan en orden con las que aún no tiene ese ensayo.
                        for (final f in _filas) {
                          final usadas = {for (final l in f.lineas) l.muestra};
                          final libres = [
                            for (final m in e.muestras)
                              if (!usadas.contains(m.id)) m.id,
                          ];
                          for (final l in f.lineas) {
                            if (l.muestra == null && libres.isNotEmpty) l.muestra = libres.removeAt(0);
                          }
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
    final con = f.lineas.where((l) => l.muestra != null).toList();
    final u = f.uniforme;
    final primera = con.isEmpty ? (f.lineas.isEmpty ? null : f.lineas.first) : con.first;
    final abierto = f.abierto || !u;
    return Card(
      key: Key('fila-ensayo-$i'),
      shape: f.parcial
          ? RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
              side: BorderSide(color: c.error),
            )
          : null,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 8, 10),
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
                      Text(
                        [
                          if (f.norma.isNotEmpty || f.metodo.isNotEmpty)
                            [f.norma, f.metodo].where((x) => x.isNotEmpty).join(' · '),
                          if (!f.extra) '${f.cantidad} en la cotización',
                        ].join(' · '),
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
            // «Técnico / Entrega para este ensayo»: llenan todas sus filas.
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                _Boton(
                  clave: Key('tecnico-fila-$i'),
                  icono: Icons.person_rounded,
                  texto: u && primera?.tecnicoId != null
                      ? _nombreTecnico(primera!.tecnicoId)
                      : (u ? 'Técnico para este ensayo' : 'Varios técnicos'),
                  vacio: !(u && primera?.tecnicoId != null),
                  alPulsar: () async {
                    final t = await _tecnico(u ? primera?.tecnicoId : null);
                    if (t != null) {
                      setState(() {
                        for (final l in f.lineas) {
                          l.tecnicoId = t;
                        }
                      });
                    }
                  },
                ),
                _Boton(
                  clave: Key('entrega-fila-$i'),
                  icono: Icons.event_rounded,
                  texto: u && primera?.entrega != null ? fechaCorta(primera!.entrega) : (u ? 'Entrega' : 'Varias entregas'),
                  vacio: !(u && primera?.entrega != null),
                  alPulsar: () async {
                    final d = await _dia(primera?.entrega ?? _entrega, 'Entrega de ${f.nombre}');
                    if (d != null) {
                      setState(() {
                        for (final l in f.lineas) {
                          l.entrega = d;
                        }
                      });
                    }
                  },
                ),
              ],
            ),
            TextButton.icon(
              key: Key('ver-filas-$i'),
              onPressed: u ? () => setState(() => f.abierto = !f.abierto) : null,
              icon: Icon(abierto ? Icons.expand_less_rounded : Icons.expand_more_rounded, size: 18),
              label: Text(
                '${abierto ? 'Ocultar' : 'Ver'} ${f.lineas.length} fila${f.lineas.length == 1 ? '' : 's'}'
                '${con.length < f.lineas.length ? ' · ${f.lineas.length - con.length} sin muestra' : ''}',
              ),
            ),
            if (abierto) ...[
              for (final (k, l) in f.lineas.indexed) _filaLinea(i, k, f, l),
              TextButton.icon(
                key: Key('mas-fila-$i'),
                onPressed: () => setState(() {
                  final usadas = {for (final l in f.lineas) l.muestra};
                  final libre = _e!.muestras.where((m) => !usadas.contains(m.id)).map((m) => m.id).firstOrNull;
                  final ultima = f.lineas.isEmpty ? null : f.lineas.last;
                  f.lineas.add(LineaFila(muestra: libre, tecnicoId: ultima?.tecnicoId, entrega: ultima?.entrega ?? _entrega));
                }),
                icon: const Icon(Icons.add_rounded, size: 18),
                label: const Text('Fila'),
              ),
            ],
          ],
        ),
      ),
    );
  }

  /// Una fila: «k de N · muestra · técnico · entrega», cada una editable por separado.
  Widget _filaLinea(int i, int k, FilaAsignar f, LineaFila l) {
    final c = context.col;
    return Container(
      key: Key('linea-$i-$k'),
      margin: const EdgeInsets.only(bottom: 6, right: 6),
      padding: const EdgeInsets.fromLTRB(10, 6, 4, 6),
      decoration: BoxDecoration(
        color: l.parcial ? c.alerta.withValues(alpha: .08) : c.superficie2,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: l.parcial ? c.alerta : c.borde),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(
                '${k + 1} de ${f.lineas.length}',
                style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: c.suave),
              ),
              const Spacer(),
              IconButton(
                key: Key('quitar-linea-$i-$k'),
                tooltip: 'Quitar esta fila',
                visualDensity: VisualDensity.compact,
                icon: Icon(Icons.close_rounded, size: 17, color: c.suave),
                onPressed: () => setState(() => f.lineas.removeAt(k)),
              ),
            ],
          ),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              _Boton(
                clave: Key('muestra-$i-$k'),
                icono: Icons.science_rounded,
                texto: _codigoMuestra(l.muestra),
                vacio: l.muestra == null,
                alPulsar: () async {
                  final m = await _elegirMuestra(l.muestra);
                  if (m != null) setState(() => l.muestra = m < 0 ? null : m);
                },
              ),
              _Boton(
                clave: Key('tecnico-$i-$k'),
                icono: Icons.person_rounded,
                texto: _nombreTecnico(l.tecnicoId),
                vacio: l.tecnicoId == null,
                alPulsar: () async {
                  final t = await _tecnico(l.tecnicoId);
                  if (t != null) setState(() => l.tecnicoId = t);
                },
              ),
              _Boton(
                clave: Key('entrega-$i-$k'),
                icono: Icons.event_rounded,
                texto: l.entrega == null ? 'Entrega' : fechaCorta(l.entrega),
                vacio: l.entrega == null,
                alPulsar: () async {
                  final d = await _dia(l.entrega ?? _entrega, 'Entrega');
                  if (d != null) setState(() => l.entrega = d);
                },
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _tarjetaGrupo(GrupoAsignado g, bool puedeEditar) {
    final c = context.col;
    final editables = g.lineas.where((l) => !l.base.bloqueado).toList();
    final todasQuitar = editables.isNotEmpty && editables.every((l) => l.quitar);
    final u = g.uniforme;
    final primera = g.lineas.first;
    final abierto = g.abierto || !u;
    final editable = puedeEditar && editables.isNotEmpty;
    return Card(
      key: Key('grupo-${g.servicioId}'),
      child: Opacity(
        opacity: todasQuitar ? .55 : 1,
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
                      style: TextStyle(fontWeight: FontWeight.w700, decoration: todasQuitar ? TextDecoration.lineThrough : null),
                    ),
                  ),
                  Chip2('${g.lineas.length} fila${g.lineas.length == 1 ? '' : 's'}', color: c.acento),
                ],
              ),
              const SizedBox(height: 4),
              Text(
                [
                  u ? _nombreTecnico(primera.tecnicoId) : 'Varios técnicos',
                  'Entrega ${u ? fechaCorta(primera.entrega) : 'varias'}',
                ].join(' · '),
                style: TextStyle(fontSize: 12.5, color: g.cambiado ? c.acento : c.suave),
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
              Wrap(
                spacing: 2,
                children: [
                  if (editable && !todasQuitar) ...[
                    TextButton(
                      onPressed: () async {
                        final t = await _tecnico(u ? primera.tecnicoId : null);
                        if (t != null) {
                          setState(() {
                            for (final l in editables) {
                              l.tecnicoId = t;
                            }
                          });
                        }
                      },
                      child: const Text('Técnico'),
                    ),
                    TextButton(
                      onPressed: () async {
                        final d = await _dia(primera.entrega, 'Entrega de ${g.nombre}');
                        if (d != null) {
                          setState(() {
                            for (final l in editables) {
                              l.entrega = d;
                            }
                          });
                        }
                      },
                      child: const Text('Entrega'),
                    ),
                  ],
                  if (editable)
                    TextButton(
                      key: Key('quitar-grupo-${g.servicioId}'),
                      style: TextButton.styleFrom(foregroundColor: todasQuitar ? c.acento : c.error),
                      onPressed: () => setState(() {
                        for (final l in editables) {
                          l.quitar = !todasQuitar;
                        }
                      }),
                      child: Text(todasQuitar ? 'Deshacer' : 'Quitar'),
                    ),
                  TextButton(
                    key: Key('ver-asignado-${g.servicioId}'),
                    onPressed: u ? () => setState(() => g.abierto = !g.abierto) : null,
                    child: Text('${abierto ? 'Ocultar' : 'Ver'} filas'),
                  ),
                ],
              ),
              if (abierto)
                for (final (k, l) in g.lineas.indexed)
                  Container(
                    margin: const EdgeInsets.only(bottom: 6, right: 6),
                    padding: const EdgeInsets.fromLTRB(10, 6, 4, 6),
                    decoration: BoxDecoration(
                      color: c.superficie2,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: c.borde),
                    ),
                    child: Opacity(
                      opacity: l.quitar ? .5 : 1,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  '${k + 1} de ${g.lineas.length} · ${l.base.muestra}${l.base.bloqueado ? ' · con resultado' : ''}',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    fontFamily: 'monospace',
                                    decoration: l.quitar ? TextDecoration.lineThrough : null,
                                  ),
                                ),
                              ),
                              if (editable && !l.base.bloqueado)
                                IconButton(
                                  tooltip: l.quitar ? 'Deshacer' : 'Quitar esta línea',
                                  visualDensity: VisualDensity.compact,
                                  icon: Icon(
                                    l.quitar ? Icons.undo_rounded : Icons.delete_outline_rounded,
                                    size: 17,
                                    color: c.error,
                                  ),
                                  onPressed: () => setState(() => l.quitar = !l.quitar),
                                ),
                            ],
                          ),
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: [
                              _Boton(
                                clave: Key('asig-tecnico-${l.base.detalleId}'),
                                icono: Icons.person_rounded,
                                texto: _nombreTecnico(l.tecnicoId),
                                vacio: l.tecnicoId == null,
                                alPulsar: !editable || l.base.bloqueado || l.quitar
                                    ? () {}
                                    : () async {
                                        final t = await _tecnico(l.tecnicoId);
                                        if (t != null) setState(() => l.tecnicoId = t);
                                      },
                              ),
                              _Boton(
                                clave: Key('asig-entrega-${l.base.detalleId}'),
                                icono: Icons.event_rounded,
                                texto: l.entrega == null ? 'Entrega' : fechaCorta(l.entrega),
                                vacio: l.entrega == null,
                                alPulsar: !editable || l.base.bloqueado || l.quitar
                                    ? () {}
                                    : () async {
                                        final d = await _dia(l.entrega, 'Entrega');
                                        if (d != null) setState(() => l.entrega = d);
                                      },
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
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
