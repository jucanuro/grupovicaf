import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'admin.dart';
import 'comun.dart';
import 'ejecucion.dart';
import 'evaluacion.dart';
import 'examen_editor.dart';
import 'ficha.dart';
import 'plan.dart';
import 'recuperacion.dart';

/// Capacitaciones del personal, como capacitaciones.grupovicaf.com: Pendientes, Mis capacitaciones, A mi cargo,
/// Resultados y, para RR. HH., la administración (plan, indicadores, inasistencias, personal, historial,
/// configuración). [Decisión Gerente 2026-12-23] paridad con escritorio.
class PantallaCapacitaciones extends StatefulWidget {
  const PantallaCapacitaciones({super.key});

  @override
  State<PantallaCapacitaciones> createState() => _PantallaCapacitacionesState();
}

class _PantallaCapacitacionesState extends State<PantallaCapacitaciones> {
  InicioCap? _inicio;
  Portal? _portal;
  ApiError? _error;
  String _vista = 'pendientes';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_portal == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    final api = context.capacitaciones;
    try {
      final r = await Future.wait([api.inicio(), api.portal()]);
      if (mounted) {
        setState(() {
          _inicio = r[0] as InicioCap;
          _portal = r[1] as Portal;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _ir(Widget pantalla) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => pantalla));
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final p = _portal;
    final i = _inicio;
    final admin = i?.esAdmin ?? false;
    final veTodo = i?.veTodo ?? false;
    final vistas = <(String, String, IconData)>[
      ('pendientes', 'Pendientes${p != null && p.nPendientes > 0 ? ' · ${p.nPendientes}' : ''}', Icons.pending_actions_rounded),
      ('mias', 'Mis capacitaciones', Icons.school_rounded),
      ('a_cargo', 'A mi cargo', Icons.co_present_rounded),
      ('resultados', 'Resultados', Icons.grading_rounded),
      if (veTodo) ('rrhh', 'RR. HH.', Icons.admin_panel_settings_rounded),
    ];
    return Scaffold(
      appBar: AppBar(
        title: const Text('Capacitaciones'),
        actions: [
          IconButton(
            key: const Key('cap-avisos'),
            tooltip: 'Avisos',
            onPressed: () => _ir(const PantallaAvisosCap()),
            icon: Badge(
              isLabelVisible: (i?.avisosSinLeer ?? 0) > 0,
              label: Text('${i?.avisosSinLeer ?? 0}'),
              child: const Icon(Icons.notifications_rounded),
            ),
          ),
        ],
      ),
      body: _error != null && p == null
          ? Vacio(
              icono: _error!.status == 403 ? Icons.lock_rounded : Icons.cloud_off_rounded,
              titulo: _error!.mensaje,
              accion: 'Reintentar',
              alPulsar: _cargar,
            )
          : p == null
          ? const EsqueletoBandeja(filas: 5)
          : Column(
              children: [
                SizedBox(
                  height: 48,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    children: [
                      for (final v in vistas)
                        Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            key: Key('cap-vista-${v.$1}'),
                            avatar: Icon(v.$3, size: 18),
                            label: Text(v.$2),
                            selected: _vista == v.$1,
                            onSelected: (_) => setState(() => _vista = v.$1),
                          ),
                        ),
                    ],
                  ),
                ),
                Expanded(
                  child: RefreshIndicator(
                    onRefresh: _cargar,
                    child: ListView(
                      key: Key('cap-lista-$_vista'),
                      padding: const EdgeInsets.fromLTRB(12, 4, 12, 28),
                      children: switch (_vista) {
                        'mias' => _mias(p),
                        'a_cargo' => _aCargo(p),
                        'resultados' => _resultados(p),
                        'rrhh' => _rrhh(admin, i!),
                        _ => _pendientes(p),
                      },
                    ),
                  ),
                ),
              ],
            ),
    );
  }

  // --- Pendientes: evaluaciones, tareas de capacitador y recuperaciones a cargo -----------------------------

  List<Widget> _pendientes(Portal p) {
    final c = context.col;
    final items = <Widget>[];
    if (p.pendientes.isNotEmpty) {
      items.add(const TituloGrupo('Evaluaciones'));
      items.addAll(p.pendientes.map(_lineaEvaluacion));
    }
    if (p.tareas.isNotEmpty) {
      items.add(const TituloGrupo('Como capacitador'));
      items.addAll(p.tareas.map(_lineaCargo));
    }
    if (p.recuperaciones.isNotEmpty) {
      items.add(const TituloGrupo('Recuperaciones a tu cargo'));
      for (final r in p.recuperaciones) {
        items.add(
          LineaCap(
            titulo: r.persona,
            detalle: [
              r.capacitacion?.tema ?? '',
              if (r.modalidadVisible.isNotEmpty) r.modalidadVisible,
              if (r.fechaPrevista != null) 'Prevista ${fechaCap(r.fechaPrevista)}',
            ].where((x) => x.isNotEmpty).join(' · '),
            etiqueta: r.estadoVisible,
            color: c.alerta,
            icono: Icons.event_repeat_rounded,
            alPulsar: () => _ir(PantallaRecuperacion(id: r.id)),
          ),
        );
      }
    }
    if (items.isEmpty) {
      return [
        const SizedBox(height: 60),
        const Vacio(
          icono: Icons.task_alt_rounded,
          titulo: 'Nada pendiente',
          texto: 'Cuando tengas una evaluación o una tarea, aparecerá aquí.',
        ),
      ];
    }
    return items;
  }

  Widget _lineaEvaluacion(SituacionCap s) {
    final c = context.col;
    final cap = s.capacitacion!;
    final color = colorSituacion(c, s.estado, eficaz: s.resultado?.eficaz ?? false);
    VoidCallback? accion;
    if (s.estado == 'abierta') {
      accion = () => _ir(PantallaEvaluacion(convocatoriaId: s.convocatoriaId));
    } else if (s.estado == 'vencida' && s.reapertura == null) {
      accion = () => _pedirReapertura(s);
    }
    return LineaCap(
      key: Key('cap-eval-${s.convocatoriaId}'),
      titulo: cap.tema,
      detalle: '${cap.nombreCapacitador} · ${fechaCap(cap.fecha)}',
      etiqueta: s.textoEstado,
      color: color,
      icono: s.estado == 'abierta' ? Icons.edit_note_rounded : Icons.schedule_rounded,
      alPulsar: accion,
      pie: s.estado == 'vencida' && s.reapertura == null
          ? Text('Toca para pedir la reapertura a RR. HH.', style: TextStyle(fontSize: 12, color: c.error))
          : null,
    );
  }

  Future<void> _pedirReapertura(SituacionCap s) async {
    final api = context.capacitaciones;
    final ok = await confirmar(
      context,
      '¿Pedir reapertura?',
      texto: 'El plazo de «${s.capacitacion!.tema}» venció. RR. HH. decide si te da un plazo nuevo.',
      si: 'Pedir reapertura',
    );
    if (!ok || !mounted) return;
    if (await hacer(context, () => api.pedirReapertura(s.convocatoriaId))) _cargar();
  }

  // --- Mis capacitaciones ------------------------------------------------------------------------------------

  List<Widget> _mias(Portal p) {
    final c = context.col;
    if (p.mias.isEmpty) {
      return [const SizedBox(height: 60), const Vacio(icono: Icons.school_rounded, titulo: 'Aún no tienes capacitaciones')];
    }
    return [
      for (final s in p.mias)
        LineaCap(
          titulo: s.capacitacion!.tema,
          detalle: [
            s.capacitacion!.programada ? 'Programada ${s.capacitacion!.cuando}' : 'Dictada ${fechaCap(s.capacitacion!.fecha)}',
            s.capacitacion!.nombreCapacitador,
            if (s.recuperacion != null) 'Recuperación: ${s.recuperacion!.estadoVisible}',
          ].join(' · '),
          etiqueta: s.capacitacion!.programada ? 'Programada' : s.textoEstado,
          color: s.capacitacion!.programada ? c.acento : colorSituacion(c, s.estado, eficaz: s.resultado?.eficaz ?? false),
          icono: Icons.school_rounded,
          alPulsar: s.estado == 'abierta' ? () => _ir(PantallaEvaluacion(convocatoriaId: s.convocatoriaId)) : null,
        ),
    ];
  }

  // --- A mi cargo (capacitador) -----------------------------------------------------------------------------

  List<Widget> _aCargo(Portal p) {
    if (p.aCargo.isEmpty) {
      return [
        const SizedBox(height: 60),
        const Vacio(icono: Icons.co_present_rounded, titulo: 'No dictas capacitaciones por ahora'),
      ];
    }
    return p.aCargo.map(_lineaCargo).toList();
  }

  Widget _lineaCargo(CapCorta cap) {
    final c = context.col;
    final (texto, color) = cap.programada
        ? ('Registrar ejecución', c.alerta)
        : cap.examenPublicado
        ? ('Examen publicado', c.ok)
        : cap.examenEntregado
        ? ('Examen entregado a RR. HH.', c.acento)
        : cap.examenBorrador
        ? ('Examen en borrador', c.alerta)
        : ('Falta el examen', c.alerta);
    return LineaCap(
      key: Key('cap-cargo-${cap.id}'),
      titulo: cap.tema,
      detalle:
          '${cap.programada ? cap.cuando : 'Dictada ${fechaCap(cap.fecha)}'}${cap.ejecutada ? ' · ${cap.nFotos} fotos' : ''}',
      etiqueta: texto,
      color: color,
      icono: Icons.co_present_rounded,
      alPulsar: () => _accionesCargo(cap),
    );
  }

  Future<void> _accionesCargo(CapCorta cap) async {
    final opciones = <Opcion<String>>[
      if (cap.programada)
        const Opcion(
          'ejecucion',
          'Registrar ejecución',
          Icons.how_to_reg_rounded,
          detalle: 'Asistencia, fotos y registro firmado',
        ),
      if (!cap.examenPublicado)
        const Opcion('examen', 'Examen en línea', Icons.quiz_rounded, detalle: '10 preguntas con su clave para RR. HH.'),
      if (!cap.examenPublicado && cap.ejecutada)
        const Opcion('archivo', 'Entregar examen en archivo', Icons.upload_file_rounded, detalle: 'PDF, Word, Excel o foto'),
      if (cap.ejecutada) const Opcion('fotos', 'Agregar fotos de la sesión', Icons.add_a_photo_rounded),
      if (_inicio?.veTodo ?? false) const Opcion('ficha', 'Ver ficha', Icons.description_rounded),
    ];
    final r = await elegirOpcion<String>(context, titulo: cap.tema, opciones: opciones);
    if (r == null || !mounted) return;
    final api = context.capacitaciones;
    switch (r) {
      case 'ejecucion':
        await _ir(PantallaEjecucion(capId: cap.id));
      case 'examen':
        await _ir(PantallaEditorExamen(capId: cap.id, admin: false));
      case 'archivo':
        final a = await elegirDocumento(context, 'Examen y clave de respuestas');
        if (a != null && mounted && await hacer(context, () => api.entregarArchivoExamen(cap.id, a))) _cargar();
      case 'fotos':
        final fotos = await elegirFotos(context);
        if (fotos != null && mounted && await hacer(context, () => api.agregarFotos(cap.id, fotos))) _cargar();
      case 'ficha':
        await _ir(PantallaFicha(id: cap.id));
    }
  }

  // --- Resultados ---------------------------------------------------------------------------------------------

  List<Widget> _resultados(Portal p) {
    final c = context.col;
    if (p.resultados.isEmpty) {
      return [const SizedBox(height: 60), const Vacio(icono: Icons.grading_rounded, titulo: 'Aún no tienes resultados')];
    }
    return [
      for (final s in p.resultados)
        LineaCap(
          titulo: s.capacitacion!.tema,
          detalle: 'Enviado ${fechaCap(s.resultado!.enviadoEn)} · ${s.resultado!.aciertos} de 10 aciertos',
          etiqueta: '${s.resultado!.eficaz ? 'Eficaz' : 'No eficaz'} · ${nota(s.resultado!.nota)} / 5',
          color: s.resultado!.eficaz ? c.ok : c.alerta,
          icono: Icons.grading_rounded,
          pie: s.resultado!.retroalimentacion.isEmpty
              ? null
              : Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(12)),
                  child: Text(
                    'Retroalimentación: ${s.resultado!.retroalimentacion}',
                    style: TextStyle(fontSize: 13, color: c.texto),
                  ),
                ),
        ),
    ];
  }

  // --- RR. HH. --------------------------------------------------------------------------------------------------

  List<Widget> _rrhh(bool admin, InicioCap i) {
    Widget item(String clave, String titulo, String detalle, IconData icono, Color color, Widget pantalla) => LineaCap(
      key: Key('cap-rrhh-$clave'),
      titulo: titulo,
      detalle: detalle,
      icono: icono,
      color: tono(context, color),
      alPulsar: () => _ir(pantalla),
    );
    return [
      item(
        'plan',
        'Plan anual',
        i.reaperturasPendientes > 0
            ? '${i.reaperturasPendientes} solicitudes de reapertura por resolver'
            : 'Programar, seguimiento y evaluaciones',
        Icons.calendar_month_rounded,
        const Color(0xFF1D4ED8),
        const PantallaPlan(),
      ),
      item(
        'indicadores',
        'Indicadores',
        'Ejecución, respuestas y eficacia',
        Icons.insights_rounded,
        const Color(0xFF0D9488),
        const PantallaIndicadores(),
      ),
      if (admin) ...[
        item(
          'inasistencias',
          'Inasistencias',
          'Faltas, justificaciones y recuperaciones',
          Icons.person_off_rounded,
          const Color(0xFFDC2626),
          const PantallaInasistencias(),
        ),
        item(
          'personal',
          'Personal',
          'Altas, datos y bajas',
          Icons.badge_rounded,
          const Color(0xFF7C3AED),
          const PantallaPersonalCap(),
        ),
        item(
          'configuracion',
          'Configuración',
          'Pesos, nota mínima, plazos y recordatorio',
          Icons.tune_rounded,
          const Color(0xFFEA580C),
          const PantallaConfiguracionCap(),
        ),
      ],
      item(
        'historial',
        'Historial',
        'Bitácora de todo lo que se hizo',
        Icons.history_rounded,
        const Color(0xFF475569),
        const PantallaHistorialCap(),
      ),
    ];
  }
}
