import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart';
import '../modelos/panel.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'asignar_ensayos.dart';
import 'resultados_solicitud.dart';
import 'resumen_solicitud.dart';

/// Color de cada etapa de la solicitud, como los botones de la lista de escritorio.
Color colorEtapaSolicitud(Colores c, String etapa) => switch (etapa) {
  'registrar' => c.ok,
  'proceso' => c.alerta,
  'iniciar' => c.acento,
  'terminados' => c.suave,
  _ => c.suave,
};

/// «Asignar ensayos» del proyecto y, al guardar, la solicitud. true si se guardó.
Future<bool> asignarEnsayosDe(BuildContext context, int proyectoId) async {
  final s = await Navigator.push<Solicitud>(
    context,
    MaterialPageRoute(fullscreenDialog: true, builder: (_) => PantallaAsignarEnsayos(proyectoId: proyectoId)),
  );
  if (s == null || !context.mounted) return false;
  // Como escritorio: al guardar se ve el resumen de lo asignado; «Ver» abre la solicitud.
  final ver = await mostrarResumen(context, s);
  if (ver && context.mounted) {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaSolicitud(id: s.fila.id, inicial: s),
      ),
    );
  }
  return true;
}

/// Muestra el resumen de lo guardado (si el servidor lo mandó). true si se pide ver la solicitud.
Future<bool> mostrarResumen(BuildContext context, Solicitud s) async {
  final r = s.resumen;
  if (r == null) return true;
  final ver = await Navigator.push<bool>(
    context,
    MaterialPageRoute(fullscreenDialog: true, builder: (_) => PantallaResumenSolicitud(resumen: r)),
  );
  return ver ?? false;
}

/// Solicitudes de ensayo del proyecto (HU-APP-23): las mismas etapas que la lista de escritorio — por registrar,
/// en proceso, por iniciar y terminados —, con su avance y ▶ Iniciar.
class ListaSolicitudes extends StatefulWidget {
  const ListaSolicitudes({super.key, required this.proyecto});
  final ProyectoPanel proyecto;

  @override
  State<ListaSolicitudes> createState() => _ListaSolicitudesState();
}

class _ListaSolicitudesState extends State<ListaSolicitudes> {
  SolicitudesProyecto? _d;
  ApiError? _error;
  String _etapa = '';
  int? _iniciando;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_d == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final d = await context.lims.solicitudesProyecto(widget.proyecto.id);
      if (mounted) setState(() => _d = d);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _iniciar(FilaSolicitud f) async {
    setState(() => _iniciando = f.id);
    try {
      await context.lims.iniciarSolicitud(f.id);
      if (!mounted) return;
      avisar(context, '${f.codigo} en proceso: ya se pueden registrar resultados');
      await _cargar();
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _iniciando = null);
    }
  }

  Future<void> _abrir(FilaSolicitud f) async {
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => PantallaSolicitud(id: f.id)));
    if (mounted) _cargar();
  }

  Future<void> _asignar() async {
    await asignarEnsayosDe(context, widget.proyecto.id);
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final d = _d;
    final c = context.col;
    final filas = d == null ? const <FilaSolicitud>[] : d.filas.where((f) => _etapa.isEmpty || f.etapa == _etapa).toList();
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Ensayos'),
            Text(widget.proyecto.codigo, style: TextStyle(fontSize: 12, color: c.suave)),
          ],
        ),
      ),
      floatingActionButton: d != null && d.puedeAsignar
          ? FloatingActionButton.extended(
              key: const Key('fab-asignar'),
              onPressed: _asignar,
              icon: const Icon(Icons.playlist_add_rounded),
              label: Text(d.muestrasSinEnsayo > 0 ? 'Asignar a ${d.muestrasSinEnsayo}' : 'Asignar ensayos'),
            )
          : null,
      body: _error != null && d == null
          ? Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : d == null
          ? const EsqueletoBandeja(filas: 4)
          : RefreshIndicator(
              onRefresh: _cargar,
              child: ListView(
                key: const Key('lista-solicitudes'),
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 96),
                children: [
                  if (d.muestrasSinEnsayo > 0)
                    Card(
                      color: c.alerta.withValues(alpha: context.oscuro ? .16 : .08),
                      child: ListTile(
                        leading: Icon(Icons.info_outline_rounded, color: c.alerta),
                        title: Text('${d.muestrasSinEnsayo} muestra${d.muestrasSinEnsayo == 1 ? '' : 's'} sin ensayo asignado'),
                        subtitle: Text(
                          d.puedeAsignar ? 'Toca «Asignar» para completarlas.' : 'Las asigna el jefe de laboratorio.',
                        ),
                      ),
                    ),
                  if (d.filas.isNotEmpty)
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 6),
                        child: Row(
                          children: [
                            ChoiceChip(
                              label: Text('Todas · ${d.filas.length}'),
                              selected: _etapa.isEmpty,
                              showCheckmark: false,
                              onSelected: (_) => setState(() => _etapa = ''),
                            ),
                            for (final e in d.etapas.where((e) => e.cantidad > 0))
                              Padding(
                                padding: const EdgeInsets.only(left: 6),
                                child: ChoiceChip(
                                  key: Key('etapa-${e.clave}'),
                                  label: Text('${e.etiqueta} · ${e.cantidad}'),
                                  selected: _etapa == e.clave,
                                  showCheckmark: false,
                                  onSelected: (_) => setState(() => _etapa = e.clave),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  if (d.filas.isEmpty)
                    Vacio(
                      icono: Icons.assignment_outlined,
                      titulo: 'Aún no hay solicitud de ensayo',
                      texto: d.puedeAsignar
                          ? 'Asigna los ensayos de la cotización a las muestras recibidas.'
                          : 'Todavía no te asignaron ensayos de este proyecto.',
                    ),
                  for (final f in filas)
                    TarjetaSolicitud(
                      f,
                      iniciando: _iniciando == f.id,
                      alPulsar: () => _abrir(f),
                      alIniciar: f.puedeIniciar ? () => _iniciar(f) : null,
                    ),
                ],
              ),
            ),
    );
  }
}

class TarjetaSolicitud extends StatelessWidget {
  const TarjetaSolicitud(this.f, {super.key, required this.alPulsar, this.alIniciar, this.iniciando = false});
  final FilaSolicitud f;
  final VoidCallback alPulsar;
  final VoidCallback? alIniciar;
  final bool iniciando;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final color = colorEtapaSolicitud(c, f.etapa);
    final vencida =
        f.etapa != 'terminados' && f.fechaEntrega != null && f.fechaEntrega!.isBefore(DateUtils.dateOnly(DateTime.now()));
    return Card(
      key: Key('solicitud-${f.id}'),
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      f.codigo,
                      style: TextStyle(fontWeight: FontWeight.w800, color: c.texto, fontFamily: 'monospace'),
                    ),
                  ),
                  Chip2(f.etapaVisible, color: color),
                ],
              ),
              const SizedBox(height: 2),
              Text(
                [f.cliente, f.cotizacion].where((x) => x.isNotEmpty).join(' · '),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 12.5, color: c.suave),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(99),
                      child: LinearProgressIndicator(value: f.ensayos == 0 ? 0 : f.terminados / f.ensayos, minHeight: 6),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Text('${f.terminados}/${f.ensayos}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12.5)),
                ],
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Icon(Icons.event_rounded, size: 15, color: vencida ? c.error : c.suave),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(
                      'Entrega ${fechaCorta(f.fechaEntrega)}${vencida ? ' · vencida' : ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 12,
                        color: vencida ? c.error : c.suave,
                        fontWeight: vencida ? FontWeight.w700 : null,
                      ),
                    ),
                  ),
                  if (alIniciar != null)
                    FilledButton.icon(
                      key: Key('iniciar-${f.id}'),
                      onPressed: iniciando ? null : alIniciar,
                      style: FilledButton.styleFrom(visualDensity: VisualDensity.compact),
                      icon: iniciando
                          ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
                          : const Icon(Icons.play_arrow_rounded, size: 18),
                      label: const Text('Iniciar'),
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

/// Una solicitud (HU-APP-25): cabecera, líneas agrupadas por ensayo con su técnico y estado, incidencias, PDF FOR-089.
class PantallaSolicitud extends StatefulWidget {
  const PantallaSolicitud({super.key, required this.id, this.inicial});
  final int id;
  final Solicitud? inicial;

  @override
  State<PantallaSolicitud> createState() => _PantallaSolicitudState();
}

class _PantallaSolicitudState extends State<PantallaSolicitud> {
  late Solicitud? _s = widget.inicial;
  ApiError? _error;
  bool _ocupado = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_s == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final s = await context.lims.solicitud(widget.id);
      if (mounted) setState(() => _s = s);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _hacer(Future<void> Function() accion) async {
    setState(() => _ocupado = true);
    try {
      await accion();
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    return Scaffold(
      appBar: AppBar(title: Text(s?.fila.codigo ?? 'Solicitud')),
      body: _error != null && s == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : s == null
          ? const EsqueletoBandeja(filas: 4)
          : RefreshIndicator(onRefresh: _cargar, child: _contenido(s)),
    );
  }

  Widget _contenido(Solicitud s) {
    final c = context.col;
    final f = s.fila;
    final lims = context.lims;
    return ListView(
      key: const Key('detalle-solicitud'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        f.cliente,
                        style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    Chip2(f.etapaVisible, color: colorEtapaSolicitud(c, f.etapa)),
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  [
                    f.cotizacion,
                    'Solicitada ${fechaCorta(f.fechaSolicitud)}',
                    'Entrega ${fechaCorta(f.fechaEntrega)}',
                    if (s.elaboradoPor.isNotEmpty) 'Elaboró ${s.elaboradoPor}',
                  ].join(' · '),
                  style: TextStyle(fontSize: 12.5, color: c.suave),
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    Expanded(
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(99),
                        child: LinearProgressIndicator(value: f.ensayos == 0 ? 0 : f.terminados / f.ensayos, minHeight: 6),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Text('${f.terminados} de ${f.ensayos} terminados', style: const TextStyle(fontSize: 12.5)),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    if (f.puedeIniciar)
                      FilledButton.icon(
                        key: const Key('iniciar-solicitud'),
                        onPressed: _ocupado
                            ? null
                            : () => _hacer(() async {
                                final n = await lims.iniciarSolicitud(f.id);
                                if (mounted) setState(() => _s = n);
                              }),
                        icon: const Icon(Icons.play_arrow_rounded),
                        label: const Text('Iniciar'),
                      ),
                    OutlinedButton.icon(
                      key: const Key('pdf-solicitud'),
                      onPressed: _ocupado
                          ? null
                          : () => _hacer(() async {
                              final url = await lims.enlacePdfSolicitud(f.id);
                              await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
                            }),
                      icon: const Icon(Icons.picture_as_pdf_rounded),
                      label: const Text('PDF'),
                    ),
                    if (s.puedeAsignar && s.proyectoId != null && f.estado != 'finalizado')
                      OutlinedButton.icon(
                        key: const Key('editar-asignacion'),
                        onPressed: () async {
                          final n = await Navigator.push<Solicitud>(
                            context,
                            MaterialPageRoute(
                              fullscreenDialog: true,
                              builder: (_) => PantallaAsignarEnsayos(proyectoId: s.proyectoId!),
                            ),
                          );
                          if (n != null && mounted) {
                            setState(() => _s = n);
                            await mostrarResumen(context, n);
                          }
                        },
                        icon: const Icon(Icons.edit_note_rounded),
                        label: const Text('Asignar / corregir'),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        // Iniciada: los resultados como escritorio (pasos, sesión, medir y pesar, cada ensayo abre su registro).
        if (f.estado != 'pendiente')
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: SeccionResultados(key: ValueKey('resultados-${f.id}-${f.estado}'), solicitudId: f.id, alCambiar: _cargar),
          ),
        if (f.estado == 'pendiente')
          for (final g in s.grupos)
            Seccion(
              icono: Icons.science_rounded,
              titulo: g.ensayo,
              contador: g.lineas.length,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (g.norma.isNotEmpty || g.metodo.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Text(
                        [g.norma, g.metodo].where((x) => x.isNotEmpty).join(' · '),
                        style: TextStyle(fontSize: 12, color: c.suave),
                      ),
                    ),
                  for (final l in g.lineas)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: Row(
                        children: [
                          Icon(
                            l.terminado
                                ? Icons.check_circle_rounded
                                : (l.resultado != null ? Icons.timelapse_rounded : Icons.circle_outlined),
                            size: 18,
                            color: l.terminado ? c.ok : (l.resultado != null ? c.alerta : c.suave),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  l.muestra,
                                  style: const TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w700, fontSize: 12.5),
                                ),
                                Text(
                                  [l.tecnico, 'Entrega ${fechaCorta(l.fechaEntrega)}'].where((x) => x.isNotEmpty).join(' · '),
                                  style: TextStyle(fontSize: 11.5, color: c.suave),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
        if (s.incidencias.isNotEmpty)
          Seccion(
            icono: Icons.report_problem_rounded,
            titulo: 'Incidencias',
            contador: s.incidencias.length,
            child: Column(children: [for (final i in s.incidencias) TarjetaIncidencia(i)]),
          ),
      ],
    );
  }
}
