import 'package:material_ui/material_ui.dart';

import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'capacitacion_form.dart';
import 'comun.dart';
import 'ficha.dart';

/// Plan anual de RR. HH. (como `plan.html` en vista de lista): año, mes, etapa y búsqueda; «Programar»;
/// descargas (CSV/Excel) y expedientes por lote.
class PantallaPlan extends StatefulWidget {
  const PantallaPlan({super.key});

  @override
  State<PantallaPlan> createState() => _PantallaPlanState();
}

const _nombresMes = [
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

/// Etapas del plan como el piloto (mismo orden que la web).
const etapasPlan = [
  'Programada',
  'Por registrar',
  'Preparar examen',
  'Revisión de RR. HH.',
  'En espera',
  'En evaluación',
  'Vencida',
  'Volver a dictar',
  'Eficaz',
  'Cancelada',
];

class _PantallaPlanState extends State<PantallaPlan> {
  final _clave = GlobalKey<CargadorState<Plan>>();
  bool? _admin;
  int _anio = DateTime.now().year;
  int _mes = 0;
  String _q = '';
  String _etapa = '';

  void _recargar() => _clave.currentState?.recargar();

  Future<void> _ir(Widget p) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => p));
    if (mounted) _recargar();
  }

  Future<void> _menu(bool admin) async {
    final consulta =
        'anio=$_anio${_mes > 0 ? '&mes=$_mes' : ''}${_etapa.isNotEmpty ? '&estado=${Uri.encodeQueryComponent(_etapa)}' : ''}';
    final r = await elegirOpcion<String>(
      context,
      titulo: 'Plan $_anio',
      opciones: [
        const Opcion('xlsx', 'Descargar en Excel', Icons.table_view_rounded),
        const Opcion('csv', 'Descargar en CSV', Icons.description_rounded),
        if (admin)
          const Opcion(
            'lote',
            'Expedientes ZIP de lo filtrado',
            Icons.folder_zip_rounded,
            detalle: 'Llega un aviso con el enlace',
          ),
      ],
    );
    if (r == null || !mounted) return;
    if (r == 'lote') {
      final api = context.capacitaciones;
      await hacer(context, () => api.expedientesLote(anio: _anio, mes: _mes));
    } else {
      await abrirEnNavegador(context, '/plan/exportar.$r?$consulta');
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_admin == null) {
      context.capacitaciones.inicio().then((i) {
        if (mounted) setState(() => _admin = i.esAdmin);
      }, onError: (_) {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final anioActual = DateTime.now().year;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Plan anual'),
        actions: [
          IconButton(tooltip: 'Descargas', onPressed: () => _menu(_admin ?? false), icon: const Icon(Icons.download_rounded)),
        ],
      ),
      floatingActionButton: _admin == true
          ? FloatingActionButton.extended(
              key: const Key('cap-programar'),
              onPressed: () => _ir(const PantallaFormCapacitacion()),
              icon: const Icon(Icons.add_rounded),
              label: const Text('Programar'),
            )
          : null,
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
            child: TextField(
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Tema o capacitador'),
              textInputAction: TextInputAction.search,
              onSubmitted: (v) {
                _q = v.trim();
                _recargar();
              },
            ),
          ),
          SizedBox(
            height: 46,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              children: [
                _filtro<int>('Año $_anio', _anio, [
                  for (var a = anioActual - 2; a <= anioActual + 1; a++) Opcion(a, '$a', Icons.calendar_today_rounded),
                ], (v) => _anio = v),
                _filtro<int>(_nombresMes[_mes], _mes, [
                  for (var m = 0; m <= 12; m++) Opcion(m, _nombresMes[m], Icons.calendar_view_month_rounded),
                ], (v) => _mes = v),
                _filtro<String>(_etapa.isEmpty ? 'Todas las etapas' : _etapa, _etapa, [
                  const Opcion('', 'Todas las etapas', Icons.all_inclusive_rounded),
                  for (final e in etapasPlan) Opcion(e, e, Icons.flag_rounded, color: colorEtapa(context.col, e)),
                ], (v) => _etapa = v),
              ],
            ),
          ),
          Expanded(
            child: Cargador<Plan>(
              key: _clave,
              cargar: (ctx) => ctx.capacitaciones.plan(anio: _anio, mes: _mes, q: _q, estado: _etapa),
              construir: (context, plan, _) => _cuerpo(plan),
            ),
          ),
        ],
      ),
    );
  }

  Widget _filtro<T>(String texto, T actual, List<Opcion<T>> opciones, void Function(T) poner) => Padding(
    padding: const EdgeInsets.only(right: 8),
    child: ActionChip(
      label: Text(texto),
      avatar: const Icon(Icons.arrow_drop_down_rounded),
      onPressed: () async {
        final v = await elegirOpcion<T>(context, titulo: 'Filtrar', opciones: opciones, actual: actual);
        if (v == null) return;
        setState(() => poner(v));
        _recargar();
      },
    ),
  );

  Widget _cuerpo(Plan plan) {
    final c = context.col;
    final grupos = <String, List<FilaPlan>>{};
    for (final f in plan.filas) {
      final fecha = f.fecha;
      final clave = fecha == null ? '' : '${_nombresMes[fecha.month]} ${fecha.year}';
      grupos.putIfAbsent(clave, () => []).add(f);
    }
    return ListView(
      key: const Key('cap-plan'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 90),
      children: [
        if (plan.reaperturasPendientes > 0)
          Card(
            color: c.alerta.withValues(alpha: .12),
            child: ListTile(
              leading: Icon(Icons.lock_open_rounded, color: c.alerta),
              title: Text('${plan.reaperturasPendientes} solicitudes de reapertura por resolver'),
              subtitle: const Text('Están en la ficha de cada capacitación, en Seguimiento.'),
            ),
          ),
        Text('${plan.filas.length} capacitaciones', style: TextStyle(color: c.suave, fontSize: 12.5)),
        if (plan.filas.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 40),
            child: Vacio(icono: Icons.event_busy_rounded, titulo: 'No hay capacitaciones con estos filtros'),
          ),
        for (final g in grupos.entries) ...[
          TituloGrupo(g.key),
          for (final f in g.value)
            LineaCap(
              key: Key('cap-plan-${f.id}'),
              titulo: f.tema,
              detalle: [
                f.programada ? f.cuando : 'Dictada ${fechaCap(f.fecha)}',
                f.nombreCapacitador,
                '${f.convocados} convocados',
                if (f.ejecutada) '${f.asistentes} asistieron',
                if (f.respondidos > 0) '${f.respondidos} respondieron',
                if (f.promedio != null) 'Promedio ${nota(f.promedio)}',
                if (f.reprogramada) 'Reprogramada',
              ].join(' · '),
              etiqueta: f.etapa,
              color: colorEtapa(c, f.etapa),
              icono: Icons.event_note_rounded,
              alPulsar: () => _ir(PantallaFicha(id: f.id)),
            ),
        ],
      ],
    );
  }
}
