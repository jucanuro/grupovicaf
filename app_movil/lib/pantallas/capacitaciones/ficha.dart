import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'capacitacion_form.dart';
import 'comun.dart';
import 'ejecucion.dart';
import 'examen_editor.dart';
import 'recuperacion.dart';

/// Ficha de una capacitación para RR. HH. (como `capacitacion.html`): etapa y números, acciones (editar, hora,
/// reprogramar, cancelar, eliminar solo lo permitido, examen, reabrir, volver a dictar, descargas), seguimiento por
/// persona con filtros rápidos, fotos y evidencias, reprogramaciones y bitácora.
class PantallaFicha extends StatefulWidget {
  const PantallaFicha({super.key, required this.id});
  final int id;

  @override
  State<PantallaFicha> createState() => _PantallaFichaState();
}

class _PantallaFichaState extends State<PantallaFicha> {
  Ficha? _f;
  ApiError? _error;
  String _grupo = 'todos';
  bool _borrada = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_f == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    try {
      final f = await context.capacitaciones.ficha(widget.id);
      if (mounted) setState(() => _f = f);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _ir(Widget p) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => p));
    if (mounted) _cargar();
  }

  Future<void> _accion(Future<String> Function() f) async {
    if (await hacer(context, f)) _cargar();
  }

  Future<void> _acciones(Ficha f) async {
    final c = context.col;
    final r = await elegirOpcion<String>(
      context,
      titulo: f.tema,
      opciones: [
        if (f.puedeHacer('editar')) const Opcion('editar', 'Editar datos', Icons.edit_rounded),
        if (f.programada && f.puedeHacer('editar')) const Opcion('hora', 'Definir hora', Icons.schedule_rounded),
        if (f.puedeHacer('reprogramar'))
          const Opcion('reprogramar', 'Reprogramar', Icons.event_repeat_rounded, detalle: 'Pide el motivo'),
        if (f.programada) const Opcion('ejecucion', 'Registrar ejecución', Icons.how_to_reg_rounded),
        if (f.puedeHacer('examen')) const Opcion('examen', 'Examen', Icons.quiz_rounded, detalle: 'Revisar y publicar'),
        if (f.puedeHacer('reabrir'))
          Opcion(
            'reabrir',
            'Reabrir por ${f.diasVentana} días',
            Icons.lock_open_rounded,
            detalle: 'A quienes vencieron sin responder',
          ),
        if (f.etapa == 'Volver a dictar' && f.puedeHacer('editar'))
          const Opcion('repetir', 'Volver a dictar', Icons.replay_rounded),
        if (f.ejecutada) const Opcion('resultados', 'Resultados en Excel', Icons.table_view_rounded),
        if (f.ejecutada && f.puedeHacer('editar')) const Opcion('expediente', 'Expediente ZIP', Icons.folder_zip_rounded),
        if (f.puedeHacer('cancelar'))
          Opcion('cancelar', 'Cancelar (anular)', Icons.block_rounded, color: c.alerta, detalle: 'Se conserva todo'),
        if (f.puedeHacer('eliminar'))
          Opcion('eliminar', 'Eliminar', Icons.delete_rounded, color: c.error, detalle: 'Solo lo creado por error'),
      ],
    );
    if (r == null || !mounted) return;
    final api = context.capacitaciones;
    switch (r) {
      case 'editar':
        await _ir(PantallaFormCapacitacion(ficha: f));
      case 'repetir':
        await _ir(PantallaFormCapacitacion(origen: f));
      case 'hora':
        final h = await elegirHora(context, inicial: f.horaInicio);
        if (h != null && mounted) await _accion(() => api.definirHora(f.id, h));
      case 'reprogramar':
        await _reprogramar(f);
      case 'ejecucion':
        await _ir(PantallaEjecucion(capId: f.id));
      case 'examen':
        await _ir(PantallaEditorExamen(capId: f.id, admin: true));
      case 'reabrir':
        if (await confirmar(
          context,
          '¿Reabrir evaluaciones vencidas?',
          texto: 'Tendrán ${f.diasVentana} días desde hoy. Las notas registradas se conservan.',
          si: 'Reabrir',
        )) {
          if (mounted) await _accion(() => api.reabrirVencidas(f.id));
        }
      case 'resultados':
        await abrirEnNavegador(context, '/plan/${f.id}/resultados.xlsx');
      case 'expediente':
        await abrirEnNavegador(context, '/plan/${f.id}/expediente.zip');
      case 'cancelar':
        final m = await pedirTexto(context, 'Motivo de la cancelación', si: 'Cancelar capacitación');
        if (m != null && mounted) await _accion(() => api.cancelar(f.id, m));
      case 'eliminar':
        final m = await pedirTexto(context, '¿Por qué se elimina?', ayuda: 'Ej.: se creó dos veces', si: 'Eliminar');
        if (m == null || !mounted) return;
        if (await hacer(context, () => api.eliminar(f.id, m)) && mounted) {
          _borrada = true;
          Navigator.pop(context, true);
        }
    }
  }

  Future<void> _reprogramar(Ficha f) async {
    final op = await context.capacitaciones.opciones();
    if (!mounted) return;
    final r = await showModalBottomSheet<Map<String, Object?>>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => _Reprogramar(ficha: f, categorias: op.categoriasReprogramacion),
    );
    if (r == null || !mounted) return;
    final api = context.capacitaciones;
    await _accion(
      () => api.reprogramar(
        f.id,
        fecha: r['fecha'] as DateTime,
        hora: r['hora'] as String?,
        categoria: r['categoria'] as String,
        motivo: r['motivo'] as String,
        detalle: r['detalle'] as String,
      ),
    );
  }

  Future<void> _persona(Ficha f, SituacionCap s) async {
    final api = context.capacitaciones;
    final r = await elegirOpcion<String>(
      context,
      titulo: s.persona!.nombre,
      opciones: [
        if (s.resultado != null) const Opcion('resultado', 'Ver evaluación', Icons.grading_rounded),
        if (s.reaperturaPendienteId != null) ...[
          const Opcion('aprobar', 'Aprobar reapertura', Icons.lock_open_rounded),
          const Opcion('rechazar', 'Rechazar reapertura', Icons.block_rounded),
        ],
        if (s.resultado == null && (s.estado == 'vencida' || s.estado == 'abierta' || s.estado == 'esperando'))
          const Opcion('ampliar', 'Ampliar plazo', Icons.date_range_rounded, detalle: 'Nueva apertura desde una fecha'),
        if (s.recuperacion != null && f.puedeHacer('editar'))
          const Opcion('recuperacion', 'Recuperación', Icons.event_repeat_rounded),
        if (s.resultado != null && f.puedeHacer('editar')) const Opcion('formato', 'FOR-008 (imprimir)', Icons.print_rounded),
      ],
    );
    if (r == null || !mounted) return;
    switch (r) {
      case 'resultado':
        await _ir(PantallaResultadoCap(id: s.resultado!.id));
      case 'aprobar' || 'rechazar':
        await _accion(() => api.resolverReapertura(s.reaperturaPendienteId!, r == 'aprobar'));
      case 'ampliar':
        final d = await elegirFecha(context, primera: DateTime.now(), inicial: DateTime.now());
        if (d != null && mounted) await _accion(() => api.ampliarPlazo(s.convocatoriaId, d));
      case 'recuperacion':
        await _ir(PantallaRecuperacion(id: s.recuperacion!.id));
      case 'formato':
        await abrirEnNavegador(context, '/resultados/${s.resultado!.id}/formato/');
    }
  }

  @override
  Widget build(BuildContext context) {
    final f = _f;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Capacitación'),
        actions: [
          if (f != null && !_borrada)
            IconButton(
              key: const Key('cap-ficha-acciones'),
              tooltip: 'Acciones',
              onPressed: () => _acciones(f),
              icon: const Icon(Icons.more_vert_rounded),
            ),
        ],
      ),
      body: _error != null && f == null
          ? Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : f == null
          ? const EsqueletoBandeja(filas: 6)
          : RefreshIndicator(
              onRefresh: _cargar,
              child: ListView(
                key: const Key('cap-ficha'),
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
                children: [
                  _cabecera(f, c),
                  const SizedBox(height: 8),
                  _seguimiento(f, c),
                  const SizedBox(height: 8),
                  _fotos(f, c),
                  if (f.evidencias.isNotEmpty) ...[const SizedBox(height: 8), _evidencias(f)],
                  if (f.reprogramaciones.isNotEmpty) ...[const SizedBox(height: 8), _reprogramaciones(f, c)],
                  const SizedBox(height: 8),
                  _bitacora(f, c),
                ],
              ),
            ),
    );
  }

  Widget _cabecera(Ficha f, Colores c) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Chip2(f.etapa, color: colorEtapa(c, f.etapa), icono: Icons.flag_rounded),
          const SizedBox(height: 8),
          Text(f.tema, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
          const SizedBox(height: 4),
          Text(
            [
              f.programada
                  ? 'Programada ${f.cuando}'
                  : 'Dictada ${fechaCap(f.fechaReal)} (programada ${fechaCap(f.fechaProgramada)})',
              f.nombreCapacitador,
              f.clasificacionVisible,
              f.tipoVisible,
              '${f.duracion.toStringAsFixed(f.duracion == f.duracion.roundToDouble() ? 0 : 1)} h',
            ].where((x) => x.isNotEmpty).join(' · '),
            style: TextStyle(color: c.suave, fontSize: 13),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 18,
            runSpacing: 8,
            children: [
              _dato('Convocados', '${f.convocados}', c),
              if (!f.programada) _dato('Asistieron', '${f.asistentes}', c),
              if (f.elegibles > 0) _dato('Respondieron', '${f.respondidos} de ${f.elegibles}', c),
              if (f.promedio != null) _dato('Promedio', '${nota(f.promedio)} / 5', c),
              if (f.umbral != null && f.examen != null) _dato('Mínimo', nota(f.umbral), c),
              _dato(
                'Examen',
                f.examen != null ? 'v${f.examen!['version']} publicado' : (f.borrador != null ? 'Borrador' : 'Sin examen'),
                c,
              ),
            ],
          ),
          if (f.anulados > 0)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                '${f.anulados} respuestas de versiones anteriores ya no cuentan.',
                style: TextStyle(fontSize: 12, color: c.suave),
              ),
            ),
          if (!f.puedeHacer('eliminar') && f.motivoNoEliminable.isNotEmpty && f.puedeHacer('editar'))
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                'No se puede eliminar: ${f.motivoNoEliminable} Si ya no va, se cancela.',
                style: TextStyle(fontSize: 12, color: c.suave),
              ),
            ),
        ],
      ),
    ),
  );

  Widget _dato(String titulo, String valor, Colores c) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(titulo, style: TextStyle(fontSize: 11.5, color: c.suave)),
      Text(valor, style: const TextStyle(fontWeight: FontWeight.w800)),
    ],
  );

  Widget _seguimiento(Ficha f, Colores c) {
    final personas = f.personas.where((p) => _grupo == 'todos' || p.grupos.contains(_grupo)).toList();
    return Seccion(
      icono: Icons.fact_check_rounded,
      titulo: 'Seguimiento',
      contador: f.personas.length,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (f.examen != null)
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final g in f.grupos)
                  if (g['clave'] == 'todos' || (g['n'] as int) > 0)
                    ChoiceChip(
                      key: Key('cap-grupo-${g['clave']}'),
                      label: Text('${g['nombre']} · ${g['n']}'),
                      selected: _grupo == g['clave'],
                      onSelected: (_) => setState(() => _grupo = g['clave'] as String),
                    ),
              ],
            ),
          for (final s in personas)
            ListTile(
              key: Key('cap-persona-${s.convocatoriaId}'),
              contentPadding: EdgeInsets.zero,
              title: Text(s.persona?.nombre ?? ''),
              subtitle: Text(
                [
                  if (!s.convocado) 'Adicional',
                  if (s.asistio == false)
                    'No asistió${s.recuperacion != null ? ' · recuperación ${s.recuperacion!.estadoVisible.toLowerCase()}' : ''}',
                  if (f.examen != null || s.asistio != false) s.textoEstado,
                  if (s.reaperturaPendienteId != null) 'Pide reapertura',
                ].join(' · '),
                style: TextStyle(
                  color: s.reaperturaPendienteId != null
                      ? c.alerta
                      : colorSituacion(c, s.estado, eficaz: s.resultado?.eficaz ?? false),
                ),
              ),
              trailing: const Icon(Icons.more_horiz_rounded),
              onTap: () => _persona(f, s),
            ),
        ],
      ),
    );
  }

  Widget _fotos(Ficha f, Colores c) => Seccion(
    icono: Icons.photo_library_rounded,
    titulo: 'Fotos de la sesión',
    contador: f.fotos.length,
    accion: f.puedeHacer('fotos')
        ? TextButton.icon(
            key: const Key('cap-ficha-fotos'),
            onPressed: () async {
              final fotos = await elegirFotos(context);
              if (fotos == null || !mounted) return;
              final api = context.capacitaciones;
              await _accion(() => api.agregarFotos(f.id, fotos));
            },
            icon: const Icon(Icons.add_a_photo_rounded),
            label: const Text('Agregar'),
          )
        : null,
    child: f.fotos.isEmpty
        ? Text(f.programada ? 'Se suben al registrar la ejecución.' : 'Sin fotos.', style: TextStyle(color: c.suave))
        : Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final e in f.fotos)
                FotoEvidencia(
                  e,
                  key: Key('cap-foto-${e.id}'),
                  alQuitar: f.puedeHacer('editar') && f.fotos.length > 1
                      ? () async {
                          final api = context.capacitaciones;
                          final ok = await confirmar(
                            context,
                            '¿Quitar esta foto?',
                            texto: 'Debe quedar al menos una.',
                            si: 'Quitar',
                            peligro: true,
                          );
                          if (!ok) return;
                          await _accion(() async {
                            await api.quitarFoto(e.id);
                            return 'Foto quitada.';
                          });
                        }
                      : null,
                ),
            ],
          ),
  );

  Widget _evidencias(Ficha f) => Seccion(
    icono: Icons.folder_rounded,
    titulo: 'Evidencias',
    contador: f.evidencias.length,
    child: Column(
      children: [
        for (final e in f.evidencias)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(e.esImagen ? Icons.image_rounded : Icons.description_rounded),
            title: Text(e.tipoVisible),
            subtitle: Text(e.nombre),
            trailing: f.puedeHacer('editar') && e.tipo != 'foto_sesion'
                ? IconButton(
                    key: Key('cap-corregir-ev-${e.id}'),
                    tooltip: 'Corregir',
                    icon: const Icon(Icons.edit_document),
                    onPressed: () => _corregir(e),
                  )
                : const Icon(Icons.open_in_new_rounded),
            onTap: () => abrirEnNavegador(context, '/evidencias/${e.id}/?ver=1'),
          ),
      ],
    ),
  );

  /// Solo RR. HH. corrige una evidencia ya subida (pedido del Gerente 2026-12-23): archivo nuevo y/o tipo, con motivo.
  /// El archivo anterior queda guardado y la bitácora registra el cambio.
  Future<void> _corregir(Evidencia e) async {
    final r = await showModalBottomSheet<(String, String?, ArchivoSubir?)>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _CorregirEvidencia(e),
    );
    if (r == null || !mounted) return;
    final api = context.capacitaciones;
    await _accion(() => api.corregirEvidencia(e.id, motivo: r.$1, tipo: r.$2, archivo: r.$3));
  }

  Widget _reprogramaciones(Ficha f, Colores c) => Seccion(
    icono: Icons.event_repeat_rounded,
    titulo: 'Reprogramaciones',
    contador: f.reprogramaciones.length,
    child: Column(
      children: [
        for (final r in f.reprogramaciones)
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${r['fecha_anterior']} → ${r['fecha_nueva']}'),
            subtitle: Text(
              [r['categoria'], r['motivo'], r['detalle'], r['actor']].where((x) => x != null && '$x'.isNotEmpty).join(' · '),
            ),
          ),
      ],
    ),
  );

  Widget _bitacora(Ficha f, Colores c) => Seccion(
    icono: Icons.history_rounded,
    titulo: 'Bitácora',
    child: Column(
      children: [
        for (final e in f.eventos.map(Evento.new).take(20))
          ListTile(
            contentPadding: EdgeInsets.zero,
            dense: true,
            title: Text(e.accion),
            subtitle: Text(
              [e.actor, if (e.momento != null) fechaCap(e.momento), e.textoCambios].where((x) => x.isNotEmpty).join(' · '),
            ),
          ),
      ],
    ),
  );
}

class _Reprogramar extends StatefulWidget {
  const _Reprogramar({required this.ficha, required this.categorias});
  final Ficha ficha;
  final List<Eleccion> categorias;

  @override
  State<_Reprogramar> createState() => _ReprogramarState();
}

class _ReprogramarState extends State<_Reprogramar> {
  late DateTime _fecha = widget.ficha.fechaProgramada ?? DateTime.now();
  late String? _hora = widget.ficha.horaInicio;
  String? _categoria;
  final _motivo = TextEditingController();
  final _detalle = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    _detalle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(context).viewInsets.bottom + 16),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text('Reprogramar', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      final f = await elegirFecha(context, inicial: _fecha);
                      if (f != null) setState(() => _fecha = f);
                    },
                    icon: const Icon(Icons.event_rounded),
                    label: Text(fechaCap(_fecha)),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      final h = await elegirHora(context, inicial: _hora);
                      if (h != null) setState(() => _hora = h);
                    },
                    icon: const Icon(Icons.schedule_rounded),
                    label: Text(_hora ?? 'Sin hora'),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            DropdownButtonFormField<String>(
              initialValue: _categoria,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Categoría del motivo'),
              items: [for (final e in widget.categorias) DropdownMenuItem(value: e.valor, child: Text(e.texto))],
              onChanged: (v) => setState(() => _categoria = v),
            ),
            TextField(
              controller: _motivo,
              decoration: const InputDecoration(labelText: 'Motivo'),
              maxLength: 200,
            ),
            TextField(
              controller: _detalle,
              decoration: const InputDecoration(labelText: 'Detalle (opcional)'),
              maxLines: 3,
              minLines: 1,
            ),
            const SizedBox(height: 12),
            FilledButton(
              onPressed: _categoria == null || _motivo.text.trim().isEmpty
                  ? null
                  : () => Navigator.pop(context, {
                      'fecha': _fecha,
                      'hora': _hora,
                      'categoria': _categoria,
                      'motivo': _motivo.text.trim(),
                      'detalle': _detalle.text.trim(),
                    }),
              child: const Text('Reprogramar y avisar'),
            ),
          ],
        ),
      ),
    );
  }
}

/// Detalle de una evaluación (como `resultado.html`): reacción, respuestas y retroalimentación de RR. HH.
class PantallaResultadoCap extends StatefulWidget {
  const PantallaResultadoCap({super.key, required this.id});
  final int id;

  @override
  State<PantallaResultadoCap> createState() => _PantallaResultadoCapState();
}

class _PantallaResultadoCapState extends State<PantallaResultadoCap> {
  final _clave = GlobalKey<CargadorState<DetalleResultado>>();

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Evaluación')),
      body: Cargador<DetalleResultado>(
        key: _clave,
        cargar: (ctx) => ctx.capacitaciones.resultado(widget.id),
        construir: (context, d, recargar) {
          final r = d.resultado;
          return ListView(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(d.persona.nombre, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                      Text(d.capacitacion.tema, style: TextStyle(color: c.suave)),
                      const SizedBox(height: 8),
                      Chip2(
                        '${r.eficaz ? 'Eficaz' : 'No eficaz'} · ${nota(r.nota)} / 5 · ${r.aciertos} de 10',
                        color: r.eficaz ? c.ok : c.alerta,
                      ),
                      const SizedBox(height: 4),
                      Text('Enviado ${fechaCap(r.enviadoEn)}', style: TextStyle(fontSize: 12, color: c.suave)),
                    ],
                  ),
                ),
              ),
              Seccion(
                icono: Icons.sentiment_satisfied_rounded,
                titulo: 'Reacción (${d.pesoReaccion} %)',
                child: Column(
                  children: [
                    for (final x in d.reaccion)
                      Row(
                        children: [
                          Expanded(child: Text('${x['criterio']}')),
                          Text('${x['valor']} / 5', style: const TextStyle(fontWeight: FontWeight.w700)),
                        ],
                      ),
                  ],
                ),
              ),
              Seccion(
                icono: Icons.quiz_rounded,
                titulo: 'Respuestas',
                child: Column(
                  children: [
                    for (final x in d.respuestas)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        dense: true,
                        leading: Icon(
                          x['correcta'] == true ? Icons.check_circle_rounded : Icons.cancel_rounded,
                          color: x['correcta'] == true ? c.ok : c.error,
                        ),
                        title: Text('${x['pregunta']}'),
                        subtitle: Text('${x['valor']}'),
                      ),
                  ],
                ),
              ),
              Seccion(icono: Icons.lightbulb_rounded, titulo: 'Implementación', child: Text(d.implementacion)),
              if (r.retroalimentacion.isNotEmpty || d.puedeRetroalimentar)
                Seccion(
                  icono: Icons.forum_rounded,
                  titulo: 'Retroalimentación',
                  accion: d.puedeRetroalimentar
                      ? TextButton(
                          key: const Key('cap-retroalimentar'),
                          onPressed: () async {
                            final api = context.capacitaciones;
                            final t = await pedirTexto(context, 'Retroalimentación', ayuda: 'Qué reforzar y cómo', lineas: 4);
                            if (t == null || !context.mounted) return;
                            if (await hacer(context, () => api.retroalimentar(widget.id, t))) recargar();
                          },
                          child: Text(r.retroalimentacion.isEmpty ? 'Registrar' : 'Editar'),
                        )
                      : null,
                  child: Text(
                    r.retroalimentacion.isEmpty ? 'Pendiente.' : r.retroalimentacion,
                    style: TextStyle(color: r.retroalimentacion.isEmpty ? c.alerta : null),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}

class _CorregirEvidencia extends StatefulWidget {
  const _CorregirEvidencia(this.e);
  final Evidencia e;

  @override
  State<_CorregirEvidencia> createState() => _CorregirEvidenciaState();
}

class _CorregirEvidenciaState extends State<_CorregirEvidencia> {
  final _motivo = TextEditingController();
  late String _tipo = widget.e.tipo;
  ArchivoSubir? _archivo;

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.e;
    final c = context.col;
    final cambia = _archivo != null || _tipo != e.tipo;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Corregir ${e.tipoVisible.toLowerCase()}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
          const SizedBox(height: 4),
          Text('Actual: ${e.nombre}. El archivo anterior queda guardado en el historial.', style: TextStyle(color: c.suave)),
          if (e.tiposCorregir.isNotEmpty) ...[
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const Key('cap-ev-tipo'),
              initialValue: _tipo,
              decoration: const InputDecoration(labelText: 'Tipo'),
              items: [for (final t in e.tiposCorregir) DropdownMenuItem(value: t.valor, child: Text(t.texto))],
              onChanged: (v) => setState(() => _tipo = v!),
            ),
          ],
          const SizedBox(height: 12),
          OutlinedButton.icon(
            key: const Key('cap-ev-archivo'),
            icon: const Icon(Icons.attach_file_rounded),
            label: Text(_archivo?.nombre ?? 'Elegir archivo nuevo (opcional)', overflow: TextOverflow.ellipsis),
            onPressed: () async {
              final a = await elegirDocumento(context, 'Archivo nuevo');
              if (a != null && mounted) setState(() => _archivo = a);
            },
          ),
          const SizedBox(height: 12),
          TextField(
            key: const Key('cap-ev-motivo'),
            controller: _motivo,
            maxLength: 200,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(labelText: 'Motivo de la corrección'),
            onChanged: (_) => setState(() {}),
          ),
          FilledButton(
            key: const Key('cap-ev-guardar'),
            onPressed: cambia && _motivo.text.trim().isNotEmpty
                ? () => Navigator.pop(context, (_motivo.text.trim(), _tipo != e.tipo ? _tipo : null, _archivo))
                : null,
            child: const Text('Guardar corrección'),
          ),
        ],
      ),
    );
  }
}
