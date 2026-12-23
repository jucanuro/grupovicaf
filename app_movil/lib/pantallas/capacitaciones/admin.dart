import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';
import 'evaluacion.dart';
import 'ficha.dart';
import 'recuperacion.dart';

// Pantallas de administración de capacitaciones (HU-APP-45): avisos, indicadores, inasistencias, personal,
// configuración e historial. Mismos datos que las pantallas de escritorio.

const _meses = [
  'Todo el año',
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Septiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
];

// --- Avisos (campana) ------------------------------------------------------------------------------------------

class PantallaAvisosCap extends StatefulWidget {
  const PantallaAvisosCap({super.key});

  @override
  State<PantallaAvisosCap> createState() => _PantallaAvisosCapState();
}

class _PantallaAvisosCapState extends State<PantallaAvisosCap> {
  final _clave = GlobalKey<CargadorState<(List<Aviso>, int, int)>>();
  bool _solo = false;

  Future<void> _abrir(Aviso a) async {
    final api = context.capacitaciones;
    if (!a.leido) await api.marcarAviso(a.id, true).catchError((_) {});
    if (!mounted) return;
    final id = a.destinoId;
    final Widget? destino = switch (a.pantalla) {
      'capacitacion' || 'examen' when id != null => PantallaFicha(id: id),
      'dar_examen' when id != null => PantallaEvaluacion(convocatoriaId: id),
      'recuperacion' when id != null => PantallaRecuperacion(id: id),
      _ => null,
    };
    if (destino != null) {
      await Navigator.push(context, MaterialPageRoute(builder: (_) => destino));
    } else if (a.pantalla == 'portal') {
      Navigator.pop(context);
      return;
    }
    _clave.currentState?.recargar();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Avisos'),
        actions: [
          TextButton(
            onPressed: () async {
              await context.capacitaciones.marcarTodosLeidos();
              _clave.currentState?.recargar();
            },
            child: const Text('Marcar todo leído'),
          ),
        ],
      ),
      body: Column(
        children: [
          SwitchListTile(
            title: const Text('Solo sin leer'),
            value: _solo,
            onChanged: (v) {
              setState(() => _solo = v);
              _clave.currentState?.recargar();
            },
          ),
          Expanded(
            child: Cargador<(List<Aviso>, int, int)>(
              key: _clave,
              cargar: (ctx) => ctx.capacitaciones.avisos(soloSinLeer: _solo),
              construir: (context, d, _) {
                final (avisos, _, _) = d;
                if (avisos.isEmpty) {
                  return ListView(
                    children: const [
                      SizedBox(height: 60),
                      Vacio(icono: Icons.notifications_none_rounded, titulo: 'Sin avisos'),
                    ],
                  );
                }
                return ListView(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
                  children: [
                    for (final a in avisos)
                      Card(
                        child: ListTile(
                          leading: Icon(
                            a.leido ? Icons.notifications_none_rounded : Icons.notifications_active_rounded,
                            color: a.leido ? c.suave : c.acento,
                          ),
                          title: Text(a.titulo, style: TextStyle(fontWeight: a.leido ? FontWeight.w500 : FontWeight.w800)),
                          subtitle: Text([a.texto, fechaCap(a.creado)].where((x) => x.isNotEmpty).join(' · ')),
                          onTap: () => _abrir(a),
                          trailing: IconButton(
                            tooltip: a.leido ? 'Marcar no leído' : 'Marcar leído',
                            icon: Icon(a.leido ? Icons.mark_email_unread_rounded : Icons.done_rounded),
                            onPressed: () async {
                              await context.capacitaciones.marcarAviso(a.id, !a.leido);
                              _clave.currentState?.recargar();
                            },
                          ),
                        ),
                      ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

// --- Indicadores -----------------------------------------------------------------------------------------------

class PantallaIndicadores extends StatefulWidget {
  const PantallaIndicadores({super.key});

  @override
  State<PantallaIndicadores> createState() => _PantallaIndicadoresState();
}

class _PantallaIndicadoresState extends State<PantallaIndicadores> {
  final _clave = GlobalKey<CargadorState<Indicadores>>();
  int? _anio;
  int _mes = 0;
  String _tipo = '';
  String _metrica = 'all';

  void _poner(VoidCallback f) {
    setState(f);
    _clave.currentState?.recargar();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Indicadores')),
      body: Cargador<Indicadores>(
        key: _clave,
        cargar: (ctx) => ctx.capacitaciones.indicadores(anio: _anio, mes: _mes, tipo: _tipo, metrica: _metrica),
        construir: (context, d, _) {
          final maxBarra = [for (final b in d.barras) (b['programadas'] as int)].fold<int>(1, (a, b) => a > b ? a : b);
          final asis = d.asistencia;
          return ListView(
            key: const Key('cap-indicadores'),
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
            children: [
              Wrap(
                spacing: 8,
                children: [
                  ActionChip(
                    label: Text('Año ${d.anio}'),
                    onPressed: () async {
                      final v = await elegirOpcion<int>(
                        context,
                        titulo: 'Año',
                        opciones: [for (final a in d.anios) Opcion(a, '$a', Icons.calendar_today_rounded)],
                      );
                      if (v != null) _poner(() => _anio = v);
                    },
                  ),
                  ActionChip(
                    label: Text(_meses[d.mes]),
                    onPressed: () async {
                      final v = await elegirOpcion<int>(
                        context,
                        titulo: 'Mes',
                        opciones: [for (var m = 0; m <= 12; m++) Opcion(m, _meses[m], Icons.calendar_view_month_rounded)],
                      );
                      if (v != null) _poner(() => _mes = v);
                    },
                  ),
                  ActionChip(
                    label: Text(d.tipo.isEmpty ? 'Gestión y técnica' : d.tipos.firstWhere((t) => t.valor == d.tipo).texto),
                    onPressed: () async {
                      final v = await elegirOpcion<String>(
                        context,
                        titulo: 'Tipo',
                        opciones: [
                          const Opcion('', 'Gestión y técnica', Icons.all_inclusive_rounded),
                          for (final t in d.tipos) Opcion(t.valor, t.texto, Icons.category_rounded),
                        ],
                      );
                      if (v != null) _poner(() => _tipo = v);
                    },
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  for (final a in d.anillos)
                    Expanded(
                      child: Card(
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            children: [
                              SizedBox(
                                width: 64,
                                height: 64,
                                child: Stack(
                                  alignment: Alignment.center,
                                  children: [
                                    CircularProgressIndicator(
                                      value: a['d'] == 0 ? 0 : (a['n'] as int) / (a['d'] as int),
                                      strokeWidth: 7,
                                      backgroundColor: c.superficie2,
                                      color: Color(int.parse('FF${(a['color'] as String).substring(1)}', radix: 16)),
                                      constraints: const BoxConstraints.tightFor(width: 64, height: 64),
                                    ),
                                    Text('${a['pct']} %', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13)),
                                  ],
                                ),
                              ),
                              const SizedBox(height: 6),
                              Text(
                                '${a['titulo']}',
                                textAlign: TextAlign.center,
                                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                              ),
                              Text('${a['n']} de ${a['d']}', style: TextStyle(fontSize: 11.5, color: c.suave)),
                            ],
                          ),
                        ),
                      ),
                    ),
                ],
              ),
              Seccion(
                icono: Icons.bar_chart_rounded,
                titulo: d.mes == 0 ? 'Plan por mes' : 'Plan por tipo',
                child: Column(
                  children: [
                    for (final b in d.barras)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 3),
                        child: Row(
                          children: [
                            SizedBox(width: 64, child: Text('${b['nombre']}', style: const TextStyle(fontSize: 12.5))),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  LinearProgressIndicator(
                                    value: (b['programadas'] as int) / maxBarra,
                                    minHeight: 6,
                                    color: c.acento,
                                    backgroundColor: c.superficie2,
                                  ),
                                  const SizedBox(height: 2),
                                  LinearProgressIndicator(
                                    value: (b['ejecutadas'] as int) / maxBarra,
                                    minHeight: 6,
                                    color: c.ok,
                                    backgroundColor: c.superficie2,
                                  ),
                                ],
                              ),
                            ),
                            SizedBox(
                              width: 48,
                              child: Text(
                                '${b['ejecutadas']}/${b['programadas']}',
                                textAlign: TextAlign.end,
                                style: const TextStyle(fontSize: 12),
                              ),
                            ),
                          ],
                        ),
                      ),
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Row(
                        children: [
                          Chip2('Programadas', color: c.acento),
                          const SizedBox(width: 8),
                          Chip2('Ejecutadas', color: c.ok),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              Seccion(
                icono: Icons.groups_rounded,
                titulo: 'Asistencia',
                child: Text(
                  '${asis['convocados']} convocados · ${asis['asistieron']} asistieron${asis['pct'] != null ? ' (${asis['pct']} %)' : ''} · '
                  '${asis['faltas']} faltas · ${asis['recuperadas']} recuperadas · ${asis['exoneradas']} exoneradas · ${asis['por_recuperar']} por recuperar',
                ),
              ),
              Seccion(
                icono: Icons.filter_alt_rounded,
                titulo: 'Casos',
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        for (final m in d.metricas)
                          ChoiceChip(
                            label: Text('${m['nombre']} · ${m['n']}'),
                            selected: d.metrica == m['clave'],
                            onSelected: (_) => _poner(() => _metrica = m['clave'] as String),
                          ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    if (d.casos.isEmpty) Text('Sin casos.', style: TextStyle(color: c.suave)),
                    for (final caso in d.casos)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        dense: true,
                        title: Text(CapCorta(caso['capacitacion'] as Map<String, dynamic>).tema),
                        subtitle: Text('${caso['detalle']}'),
                        trailing: const Icon(Icons.chevron_right_rounded),
                        onTap: () => Navigator.push(
                          context,
                          MaterialPageRoute(
                            builder: (_) => PantallaFicha(id: CapCorta(caso['capacitacion'] as Map<String, dynamic>).id),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              if (d.motivos.isNotEmpty)
                Seccion(
                  icono: Icons.event_repeat_rounded,
                  titulo: 'Motivos de postergación',
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${d.nPosterg} postergaciones en ${d.nAfectadas} capacitaciones',
                        style: TextStyle(color: c.suave, fontSize: 12.5),
                      ),
                      for (final m in d.motivos)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Row(
                            children: [
                              Expanded(child: Text('${m['nombre']}')),
                              Text('${m['n']} · ${m['pct']} %', style: const TextStyle(fontWeight: FontWeight.w700)),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}

// --- Inasistencias ---------------------------------------------------------------------------------------------

class PantallaInasistencias extends StatefulWidget {
  const PantallaInasistencias({super.key});

  @override
  State<PantallaInasistencias> createState() => _PantallaInasistenciasState();
}

class _PantallaInasistenciasState extends State<PantallaInasistencias> {
  final _clave = GlobalKey<CargadorState<(List<FilaInasistencia>, Map<String, dynamic>)>>();
  String _q = '';
  String _estado = '';

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Inasistencias'),
        actions: [
          IconButton(
            tooltip: 'Descargar Excel',
            icon: const Icon(Icons.download_rounded),
            onPressed: () => abrirEnNavegador(
              context,
              '/inasistencias/exportar.xlsx?${[if (_q.isNotEmpty) 'q=${Uri.encodeQueryComponent(_q)}', if (_estado.isNotEmpty) 'estado=${Uri.encodeQueryComponent(_estado)}'].join('&')}',
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
            child: TextField(
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Persona o tema'),
              onSubmitted: (v) {
                _q = v.trim();
                _clave.currentState?.recargar();
              },
            ),
          ),
          Expanded(
            child: Cargador<(List<FilaInasistencia>, Map<String, dynamic>)>(
              key: _clave,
              cargar: (ctx) => ctx.capacitaciones.inasistencias(q: _q, estado: _estado),
              construir: (context, d, recargar) {
                final (filas, datos) = d;
                final estados = [for (final e in datos['estados'] as List) '$e'];
                return ListView(
                  key: const Key('cap-inasistencias'),
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
                  children: [
                    Text(
                      '${filas.length} faltas · ${datos['recuperadas']} recuperadas · ${datos['exoneradas']} exoneradas · ${datos['por_recuperar']} por recuperar',
                      style: TextStyle(color: c.suave, fontSize: 12.5),
                    ),
                    SizedBox(
                      height: 46,
                      child: ListView(
                        scrollDirection: Axis.horizontal,
                        children: [
                          for (final e in ['', ...estados])
                            Padding(
                              padding: const EdgeInsets.only(right: 6),
                              child: ChoiceChip(
                                label: Text(e.isEmpty ? 'Todas' : e),
                                selected: _estado == e,
                                onSelected: (_) {
                                  setState(() => _estado = e);
                                  recargar();
                                },
                              ),
                            ),
                        ],
                      ),
                    ),
                    for (final f in filas)
                      LineaCap(
                        titulo: f.persona.nombre,
                        detalle:
                            '${f.capacitacion.tema} · ${fechaCap(f.capacitacion.fecha)} · ${f.justificacion}${f.detalle.isNotEmpty ? ' · ${f.detalle}' : ''}',
                        etiqueta: f.estado,
                        color: switch (f.estado) {
                          'Recuperada' || 'Exonerada' => c.ok,
                          'Atrasada' => c.error,
                          _ => c.alerta,
                        },
                        icono: Icons.person_off_rounded,
                        alPulsar: f.recuperacion == null
                            ? null
                            : () async {
                                await Navigator.push(
                                  context,
                                  MaterialPageRoute(builder: (_) => PantallaRecuperacion(id: f.recuperacion!.id)),
                                );
                                recargar();
                              },
                      ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

// --- Personal --------------------------------------------------------------------------------------------------

class PantallaPersonalCap extends StatefulWidget {
  const PantallaPersonalCap({super.key});

  @override
  State<PantallaPersonalCap> createState() => _PantallaPersonalCapState();
}

class _PantallaPersonalCapState extends State<PantallaPersonalCap> {
  final _clave = GlobalKey<CargadorState<(List<PersonaCap>, List<PersonaCap>)>>();
  String _estado = 'activos';
  String _q = '';
  List<PersonaCap> _delLims = const [];

  void _recargar() => _clave.currentState?.recargar();

  Future<void> _formulario({PersonaCap? p, required List<PersonaCap> delLims}) async {
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _FormPersona(persona: p, delLims: delLims),
    );
    if (ok == true) _recargar();
  }

  Future<void> _acciones(PersonaCap p, List<PersonaCap> delLims) async {
    final c = context.col;
    final r = await elegirOpcion<String>(
      context,
      titulo: p.nombre,
      opciones: [
        const Opcion('editar', 'Editar correo, cargo y área', Icons.edit_rounded),
        if (!p.yo)
          p.activo
              ? Opcion('baja', 'Dar de baja', Icons.person_off_rounded, color: c.error)
              : const Opcion('alta', 'Reactivar', Icons.person_add_alt_rounded),
      ],
    );
    if (r == null || !mounted) return;
    final api = context.capacitaciones;
    if (r == 'editar') {
      await _formulario(p: p, delLims: delLims);
    } else if (await confirmar(
      context,
      r == 'baja' ? '¿Dar de baja a ${p.nombre}?' : '¿Reactivar a ${p.nombre}?',
      si: r == 'baja' ? 'Dar de baja' : 'Reactivar',
      peligro: r == 'baja',
    )) {
      if (mounted && await hacer(context, () => api.estadoPersona(p.id, r == 'alta'))) _recargar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Personal')),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('cap-persona-nueva'),
        onPressed: () => _formulario(delLims: _delLims),
        icon: const Icon(Icons.person_add_alt_rounded),
        label: const Text('Agregar'),
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
            child: TextField(
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Nombre, correo, cargo o área'),
              onSubmitted: (v) {
                _q = v.trim();
                _recargar();
              },
            ),
          ),
          SegmentedButton<String>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: 'activos', label: Text('Activos')),
              ButtonSegment(value: 'bajas', label: Text('Bajas')),
              ButtonSegment(value: 'todos', label: Text('Todos')),
            ],
            selected: {_estado},
            onSelectionChanged: (s) {
              setState(() => _estado = s.first);
              _recargar();
            },
          ),
          Expanded(
            child: Cargador<(List<PersonaCap>, List<PersonaCap>)>(
              key: _clave,
              cargar: (ctx) => ctx.capacitaciones.personal(estado: _estado, q: _q),
              construir: (context, d, _) {
                final (personas, lims) = d;
                _delLims = lims;
                return ListView(
                  key: const Key('cap-personal'),
                  padding: const EdgeInsets.fromLTRB(12, 8, 12, 90),
                  children: [
                    Text('${personas.length} personas', style: TextStyle(color: c.suave, fontSize: 12.5)),
                    for (final p in personas)
                      LineaCap(
                        key: Key('cap-personal-${p.id}'),
                        titulo: p.nombre,
                        detalle: p.detalle,
                        etiqueta: p.activo ? (p.usaLims ? 'Usa el LIMS' : 'Solo capacitaciones') : 'De baja',
                        color: p.activo ? c.acento : c.suave,
                        icono: Icons.badge_rounded,
                        alPulsar: () => _acciones(p, lims),
                      ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _FormPersona extends StatefulWidget {
  const _FormPersona({this.persona, required this.delLims});
  final PersonaCap? persona;
  final List<PersonaCap> delLims;

  @override
  State<_FormPersona> createState() => _FormPersonaState();
}

class _FormPersonaState extends State<_FormPersona> {
  late final _nombre = TextEditingController();
  late final _correo = TextEditingController(text: widget.persona?.correo ?? '');
  late final _cargo = TextEditingController(text: widget.persona?.cargo ?? '');
  late final _area = TextEditingController(text: widget.persona?.area ?? '');
  int? _trabajador;
  Map<String, List<String>> _errores = const {};
  bool _guardando = false;

  @override
  void dispose() {
    for (final c in [_nombre, _correo, _cargo, _area]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _guardar() async {
    setState(() {
      _guardando = true;
      _errores = const {};
    });
    final api = context.capacitaciones;
    final datos = {
      'correo': _correo.text.trim(),
      'cargo': _cargo.text.trim(),
      'area': _area.text.trim(),
      if (widget.persona == null) ...{'nombre': _nombre.text.trim(), 'trabajador': _trabajador?.toString() ?? ''},
    };
    try {
      final t = widget.persona == null ? await api.altaPersona(datos) : await api.editarPersona(widget.persona!.id, datos);
      if (!mounted) return;
      avisar(context, t);
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) {
        setState(
          () => _errores = e.campos.isEmpty
              ? {
                  '__all__': [e.mensaje],
                }
              : e.campos,
        );
      }
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  String? _err(String k) => _errores[k]?.join(' ');

  @override
  Widget build(BuildContext context) {
    final nueva = widget.persona == null;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(context).viewInsets.bottom + 16),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              nueva ? 'Agregar al personal' : widget.persona!.nombre,
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
            ),
            if (nueva) ...[
              DropdownButtonFormField<int?>(
                initialValue: _trabajador,
                isExpanded: true,
                decoration: const InputDecoration(
                  labelText: 'Ya trabaja en el LIMS',
                  helperText: 'Si no está, déjalo vacío y escribe sus datos.',
                ),
                items: [
                  const DropdownMenuItem<int?>(value: null, child: Text('— No está en el LIMS —')),
                  for (final t in widget.delLims)
                    DropdownMenuItem<int?>(
                      value: t.id,
                      child: Text('${t.nombre} · ${t.correo}', overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: (v) => setState(() {
                  _trabajador = v;
                  final t = widget.delLims.where((x) => x.id == v).firstOrNull;
                  if (t != null) {
                    _nombre.text = t.nombre;
                    _correo.text = t.correo;
                  }
                }),
              ),
              TextField(
                controller: _nombre,
                decoration: InputDecoration(labelText: 'Nombre completo', errorText: _err('nombre')),
              ),
            ],
            TextField(
              key: const Key('cap-persona-correo'),
              controller: _correo,
              keyboardType: TextInputType.emailAddress,
              decoration: InputDecoration(labelText: 'Correo de acceso', errorText: _err('correo')),
            ),
            TextField(
              controller: _cargo,
              decoration: InputDecoration(labelText: 'Cargo', errorText: _err('cargo')),
            ),
            TextField(
              controller: _area,
              decoration: InputDecoration(labelText: 'Área', errorText: _err('area')),
            ),
            if (_err('__all__') != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(_err('__all__')!, style: TextStyle(color: context.col.error)),
              ),
            const SizedBox(height: 12),
            FilledButton(onPressed: _guardando ? null : _guardar, child: const Text('Guardar')),
          ],
        ),
      ),
    );
  }
}

// --- Configuración ---------------------------------------------------------------------------------------------

class PantallaConfiguracionCap extends StatefulWidget {
  const PantallaConfiguracionCap({super.key});

  @override
  State<PantallaConfiguracionCap> createState() => _PantallaConfiguracionCapState();
}

class _PantallaConfiguracionCapState extends State<PantallaConfiguracionCap> {
  Configuracion? _cfg;
  ApiError? _error;
  final _peso = TextEditingController();
  final _umbral = TextEditingController();
  final _meses = TextEditingController();
  final _dias = TextEditingController();
  int _recordatorio = 0;
  Map<String, List<String>> _errores = const {};
  bool _guardando = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_cfg == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    for (final c in [_peso, _umbral, _meses, _dias]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final cfg = await context.capacitaciones.configuracion();
      if (!mounted) return;
      setState(() {
        _cfg = cfg;
        _peso.text = '${cfg.pesoReaccion}';
        _umbral.text = cfg.umbral.toStringAsFixed(2);
        _meses.text = '${cfg.mesesEspera}';
        _dias.text = '${cfg.diasVentana}';
        _recordatorio = cfg.diasRecordatorio;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _guardar() async {
    setState(() {
      _guardando = true;
      _errores = const {};
    });
    final api = context.capacitaciones;
    try {
      final t = await api.guardarConfiguracion({
        'peso_reaccion': _peso.text.trim(),
        'umbral': _umbral.text.trim().replaceAll(',', '.'),
        'meses_espera': _meses.text.trim(),
        'dias_ventana': _dias.text.trim(),
        'dias_recordatorio': '$_recordatorio',
      });
      if (mounted) avisar(context, t);
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => _errores = e.campos);
        avisar(context, e.mensaje, error: true);
      }
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  String? _err(String k) => _errores[k]?.join(' ');

  @override
  Widget build(BuildContext context) {
    final cfg = _cfg;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Configuración')),
      body: _error != null
          ? Vacio(icono: Icons.lock_rounded, titulo: _error!.mensaje)
          : cfg == null
          ? const EsqueletoBandeja(filas: 4)
          : ListView(
              key: const Key('cap-configuracion'),
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
              children: [
                Text('Se aplica a los exámenes que se publiquen por primera vez.', style: TextStyle(color: c.suave)),
                const SizedBox(height: 8),
                TextField(
                  controller: _peso,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: 'Reacción (%)',
                    helperText: 'El conocimiento pesa el resto. La implementación no suma puntos.',
                    errorText: _err('peso_reaccion'),
                  ),
                ),
                TextField(
                  controller: _umbral,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: 'Nota mínima sobre 5', errorText: _err('umbral')),
                ),
                TextField(
                  controller: _meses,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: 'Meses desde la capacitación',
                    helperText: 'Con 0 meses la evaluación se habilita desde la fecha de ejecución.',
                    errorText: _err('meses_espera'),
                  ),
                ),
                TextField(
                  controller: _dias,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: 'Días calendario para responder',
                    helperText: 'La apertura cuenta como primer día.',
                    errorText: _err('dias_ventana'),
                  ),
                ),
                DropdownButtonFormField<int>(
                  initialValue: _recordatorio,
                  decoration: const InputDecoration(labelText: 'Recordatorio'),
                  items: [for (final r in cfg.recordatorios) DropdownMenuItem(value: int.parse(r.valor), child: Text(r.texto))],
                  onChanged: (v) => setState(() => _recordatorio = v ?? 0),
                ),
                const SizedBox(height: 16),
                BotonDegradado(
                  key: const Key('cap-guardar-config'),
                  texto: 'Guardar',
                  icono: Icons.save_rounded,
                  cargando: _guardando,
                  alPulsar: _guardar,
                ),
              ],
            ),
    );
  }
}

// --- Historial -------------------------------------------------------------------------------------------------

class PantallaHistorialCap extends StatefulWidget {
  const PantallaHistorialCap({super.key});

  @override
  State<PantallaHistorialCap> createState() => _PantallaHistorialCapState();
}

class _PantallaHistorialCapState extends State<PantallaHistorialCap> {
  final _clave = GlobalKey<CargadorState<(List<Evento>, int)>>();
  String _q = '';

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Historial')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
            child: TextField(
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Acción, tema o persona'),
              onSubmitted: (v) {
                _q = v.trim();
                _clave.currentState?.recargar();
              },
            ),
          ),
          Expanded(
            child: Cargador<(List<Evento>, int)>(
              key: _clave,
              cargar: (ctx) => ctx.capacitaciones.historial(q: _q),
              construir: (context, d, _) {
                final (eventos, total) = d;
                return ListView(
                  key: const Key('cap-historial'),
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
                  children: [
                    Text(
                      '$total registros${total > eventos.length ? ' · los ${eventos.length} más recientes' : ''}',
                      style: TextStyle(color: c.suave, fontSize: 12.5),
                    ),
                    for (final e in eventos)
                      Card(
                        child: ListTile(
                          title: Text(e.accion, style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Text(
                            [
                              if (e.tema != null) e.tema!,
                              e.actor,
                              if (e.momento != null) fechaCap(e.momento),
                              e.textoCambios,
                            ].where((x) => x.isNotEmpty).join(' · '),
                          ),
                          onTap: e.capacitacionId == null
                              ? null
                              : () => Navigator.push(
                                  context,
                                  MaterialPageRoute(builder: (_) => PantallaFicha(id: e.capacitacionId!)),
                                ),
                        ),
                      ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}
