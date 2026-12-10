import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart' show fechaCorta;
import '../modelos/programa.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'medidas.dart';

const _meses = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
];
const _dias = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];

/// «Martes 10 de diciembre de 2026», como el subtítulo del programa en escritorio.
String fechaLarga(DateTime d) {
  final t = '${_dias[d.weekday - 1]} ${d.day.toString().padLeft(2, '0')} de ${_meses[d.month - 1]} de ${d.year}';
  return t[0].toUpperCase() + t.substring(1);
}

String _plural(int n, String uno, [String? varios]) => n == 1 ? uno : (varios ?? '${uno}s');

/// Color del estado de la probeta, como en la hoja de escritorio (gris, azul, ámbar, verde, rojo).
Color colorEstadoProbeta(Colores c, String estado) => switch (estado) {
  'medida' => c.acento,
  'en_registro' => c.alerta,
  'terminada' => c.ok,
  'devuelta' => c.error,
  _ => c.suave,
};

/// Programa de ensayos del día (HU-APP-30): el mismo de escritorio (`/proyectos/programa/`). Una hoja por cliente con
/// todas las probetas que tocan romper ese día, sin importar su edad; hoy suma las atrasadas.
class PantallaProgramaDia extends StatefulWidget {
  const PantallaProgramaDia({super.key, this.fecha});
  final DateTime? fecha;

  @override
  State<PantallaProgramaDia> createState() => _PantallaProgramaDiaState();
}

class _PantallaProgramaDiaState extends State<PantallaProgramaDia> {
  ProgramaDia? _p;
  ApiError? _error;
  late DateTime? _fecha = widget.fecha;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_p == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final p = await context.lims.programaDia(fecha: _fecha);
      if (mounted) {
        setState(() {
          _p = p;
          _fecha = p.fecha;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _ir(DateTime d) {
    setState(() {
      _fecha = DateUtils.dateOnly(d);
      _p = null;
    });
    _cargar();
  }

  Future<void> _elegirFecha() async {
    final hoy = DateTime.now();
    final d = await showDatePicker(
      context: context,
      initialDate: _fecha ?? hoy,
      firstDate: hoy.subtract(const Duration(days: 730)),
      lastDate: hoy.add(const Duration(days: 365)),
      helpText: 'Fecha del programa',
    );
    if (d != null) _ir(d);
  }

  Future<void> _abrir(GrupoPrograma g) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaHojaCliente(fecha: _p!.fecha, clienteId: g.clienteId),
      ),
    );
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final p = _p;
    final c = context.col;
    final f = _fecha;
    return Scaffold(
      appBar: AppBar(title: const Text('Programa del día')),
      body: Column(
        children: [
          // Navegación por fecha: día anterior, la fecha, día siguiente y «Hoy».
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
            child: Row(
              children: [
                IconButton.filledTonal(
                  key: const Key('dia-anterior'),
                  tooltip: 'Día anterior',
                  onPressed: f == null ? null : () => _ir(f.subtract(const Duration(days: 1))),
                  icon: const Icon(Icons.chevron_left_rounded),
                ),
                Expanded(
                  child: TextButton.icon(
                    key: const Key('elegir-fecha'),
                    onPressed: _elegirFecha,
                    icon: const Icon(Icons.calendar_today_rounded, size: 18),
                    label: Text(f == null ? 'Hoy' : fechaCorta(f), style: const TextStyle(fontWeight: FontWeight.w700)),
                  ),
                ),
                IconButton.filledTonal(
                  key: const Key('dia-siguiente'),
                  tooltip: 'Día siguiente',
                  onPressed: f == null ? null : () => _ir(f.add(const Duration(days: 1))),
                  icon: const Icon(Icons.chevron_right_rounded),
                ),
                if (p != null && !p.esHoy) ...[
                  const SizedBox(width: 6),
                  FilledButton.tonal(key: const Key('ir-hoy'), onPressed: () => _ir(p.hoy), child: const Text('Hoy')),
                ],
              ],
            ),
          ),
          Expanded(
            child: _error != null && p == null
                ? Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
                : p == null
                ? const EsqueletoBandeja(filas: 4)
                : RefreshIndicator(
                    onRefresh: _cargar,
                    child: ListView(
                      key: const Key('programa-dia'),
                      padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
                      children: [
                        Row(
                          children: [
                            _Kpi('Probetas', p.total, clave: const Key('kpi-total')),
                            const SizedBox(width: 8),
                            _Kpi('Rotas', p.rotas, clave: const Key('kpi-rotas')),
                            const SizedBox(width: 8),
                            _Kpi('Atrasadas', p.atrasadas, alerta: p.atrasadas > 0, clave: const Key('kpi-atrasadas')),
                          ],
                        ),
                        Padding(
                          padding: const EdgeInsets.fromLTRB(4, 12, 4, 8),
                          child: Text(
                            '${fechaLarga(p.fecha)}${p.esHoy ? ' · hoy' : ''}',
                            style: TextStyle(fontWeight: FontWeight.w600, color: c.suave),
                          ),
                        ),
                        if (p.grupos.isEmpty)
                          const Vacio(
                            icono: Icons.event_available_rounded,
                            titulo: 'No hay probetas programadas para este día.',
                            texto: 'La fecha sale de la fecha de moldeo más la edad de ensayo de cada probeta (o de la fecha programada de su recepción).',
                          ),
                        for (final g in p.grupos) _TarjetaCliente(g, alPulsar: () => _abrir(g)),
                        if (p.sinFechaTotal > 0)
                          Card(
                            key: const Key('sin-fecha'),
                            child: ExpansionTile(
                              shape: const Border(),
                              leading: Icon(Icons.event_busy_rounded, color: c.alerta),
                              title: Text(
                                '${p.sinFechaTotal} ${_plural(p.sinFechaTotal, 'probeta')} ${_plural(p.sinFechaTotal, 'pendiente')} sin fecha de ensayo',
                                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14),
                              ),
                              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                              expandedCrossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Les falta la fecha de moldeo o la edad (datos FOR-004 de la probeta) y su recepción no tiene fecha programada. Complétalos para que entren al programa.',
                                  style: TextStyle(fontSize: 12.5, color: c.suave),
                                ),
                                const SizedBox(height: 6),
                                for (final s in p.sinFecha)
                                  Text(
                                    '${s.muestra} · ${s.solicitud}',
                                    style: const TextStyle(fontFamily: 'monospace', fontSize: 12.5),
                                  ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

class _Kpi extends StatelessWidget {
  const _Kpi(this.titulo, this.valor, {this.alerta = false, this.clave});
  final String titulo;
  final int valor;
  final bool alerta;
  final Key? clave;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Expanded(
      child: Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                titulo.toUpperCase(),
                style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w600, color: c.suave, letterSpacing: .4),
              ),
              Text(
                '$valor',
                key: clave,
                style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: alerta ? c.error : c.texto),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _TarjetaCliente extends StatelessWidget {
  const _TarjetaCliente(this.g, {required this.alPulsar});
  final GrupoPrograma g;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final n = g.solicitudes.length;
    return Card(
      key: Key('cliente-${g.clienteId}'),
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.all(14),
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
                        Text(g.nombre, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                        Text(
                          '$n ${_plural(n, 'solicitud', 'solicitudes')} · ${g.solicitudes.join(', ')}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 12, color: c.suave),
                        ),
                      ],
                    ),
                  ),
                  Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: '${g.rotas}',
                          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: c.texto),
                        ),
                        TextSpan(
                          text: '/${g.total}',
                          style: TextStyle(fontSize: 13, color: c.suave),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              ClipRRect(
                borderRadius: BorderRadius.circular(99),
                child: LinearProgressIndicator(value: g.porcentaje / 100, minHeight: 7, color: c.ok),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 4,
                runSpacing: 4,
                children: g.edades.isEmpty
                    ? [Chip2('Edad sin indicar', color: c.suave)]
                    : [for (final e in g.edades) Chip2('$e días', color: c.acento2)],
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${g.medidas} ${_plural(g.medidas, 'medida')} · ${g.rotas} ${_plural(g.rotas, 'rota')}',
                      style: TextStyle(fontSize: 12.5, color: c.suave),
                    ),
                  ),
                  if (g.atrasadas > 0) Chip2('${g.atrasadas} ${_plural(g.atrasadas, 'atrasada')}', color: c.error),
                ],
              ),
              const SizedBox(height: 6),
              Row(
                children: [
                  Text(
                    'Abrir hoja del día',
                    style: TextStyle(fontWeight: FontWeight.w700, color: c.acento, fontSize: 13),
                  ),
                  Icon(Icons.arrow_forward_rounded, size: 16, color: c.acento),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// La «solicitud del día» de un cliente (HU-APP-31), como `/proyectos/programa/<fecha>/cliente/<id>/`.
class PantallaHojaCliente extends StatefulWidget {
  const PantallaHojaCliente({super.key, required this.fecha, required this.clienteId});
  final DateTime fecha;
  final int clienteId;

  @override
  State<PantallaHojaCliente> createState() => _PantallaHojaClienteState();
}

class _PantallaHojaClienteState extends State<PantallaHojaCliente> {
  HojaCliente? _h;
  ApiError? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_h == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final h = await context.lims.hojaCliente(widget.fecha, widget.clienteId);
      if (mounted) setState(() => _h = h);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _medir() async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => PantallaMedidas(fecha: widget.fecha, clienteId: widget.clienteId),
      ),
    );
    if (mounted) _cargar();
  }

  void _registroEnEscritorio(LineaHoja l) {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                l.codigo,
                style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17, fontFamily: 'monospace'),
              ),
              const SizedBox(height: 4),
              Text('${l.estadoTexto} · ${l.solicitud}', style: TextStyle(color: ctx.col.suave)),
              const SizedBox(height: 12),
              const Text(
                'El registro de la probeta (sesión, fotos en prensa, carga y rotura) llega a la app en la siguiente entrega. '
                'Por ahora ábrelo en escritorio desde el programa del día.',
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final h = _h;
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Hoja del día · ${fechaCorta(widget.fecha)}'),
            if (h != null)
              Text(
                '${h.nombre} · ${h.total} ${_plural(h.total, 'probeta')}',
                style: TextStyle(fontSize: 12, color: context.col.suave),
                overflow: TextOverflow.ellipsis,
              ),
          ],
        ),
      ),
      body: _error != null && h == null
          ? Vacio(icono: Icons.event_busy_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : h == null
          ? const EsqueletoBandeja(filas: 5)
          : RefreshIndicator(onRefresh: _cargar, child: _contenido(h)),
    );
  }

  Widget _contenido(HojaCliente h) {
    final c = context.col;
    return ListView(
      key: const Key('hoja-cliente'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        // Orden de trabajo, como la cabecera de la hoja de escritorio.
        Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final (n, t, d) in const [
                  ('1 · Ubicar', 'Busca cada probeta en las pozas por su código.'),
                  ('2 · Medir y pesar', 'Datos del cliente, D, L y masa de todas.'),
                  ('3 · Romper', 'Fotos en prensa → carga → foto de la carga → probeta rota.'),
                  ('4 · Revisión', 'El supervisor revisa la trazabilidad y emite el informe.'),
                ].indexed.map((e) => (e.$1, e.$2.$1, e.$2.$2)))
                  Padding(
                    padding: EdgeInsets.only(bottom: n < 3 ? 6 : 0),
                    child: Text.rich(
                      TextSpan(
                        children: [
                          TextSpan(
                            text: '$t  ',
                            style: const TextStyle(fontWeight: FontWeight.w800),
                          ),
                          TextSpan(
                            text: d,
                            style: TextStyle(color: c.suave),
                          ),
                        ],
                      ),
                      style: const TextStyle(fontSize: 12.5),
                    ),
                  ),
              ],
            ),
          ),
        ),
        if (h.sesiones.isNotEmpty && h.puedeRegistrar && h.pendientes > 0)
          Seccion(
            icono: Icons.thermostat_rounded,
            titulo: 'Sesión de ensayo',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Temperatura, humedad, equipos y comprobación del día. Sin sesión abierta no se termina una probeta.',
                  style: TextStyle(fontSize: 12.5, color: c.suave),
                ),
                const SizedBox(height: 6),
                for (final s in h.sesiones)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      s.sesion == null ? Icons.pause_circle_outline_rounded : Icons.play_circle_fill_rounded,
                      color: s.sesion == null ? c.suave : c.ok,
                    ),
                    title: Text('${s.tecnico}${s.propia ? ' (tú)' : ''}'),
                    subtitle: Text(
                      s.sesion == null
                          ? 'Sin sesión abierta · se abre en escritorio por ahora'
                          : 'Abierta · ${fechaCorta(s.sesion!.fecha)} · ${s.sesion!.temperatura ?? '—'} °C · ${s.sesion!.humedad ?? '—'} % HR',
                    ),
                  ),
              ],
            ),
          ),
        Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text.rich(
                  TextSpan(
                    children: [
                      const TextSpan(
                        text: 'Probetas del día ',
                        style: TextStyle(fontWeight: FontWeight.w800),
                      ),
                      TextSpan(
                        text: '(${h.rotas} de ${h.total} rotas)',
                        style: TextStyle(color: c.suave),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  'De ${h.solicitudes.length} ${_plural(h.solicitudes.length, 'solicitud', 'solicitudes')}: ${h.solicitudes.join(', ')}. '
                  'Cada probeta sigue yendo al informe de su solicitud.',
                  style: TextStyle(fontSize: 12, color: c.suave),
                ),
                if (h.puedeRegistrar && h.pendientes > 0) ...[
                  const SizedBox(height: 10),
                  BotonDegradado(
                    key: const Key('medir-todas'),
                    texto: 'Medir y pesar todas primero',
                    icono: Icons.straighten_rounded,
                    compacto: true,
                    alPulsar: _medir,
                  ),
                ],
              ],
            ),
          ),
        ),
        for (final (i, l) in h.lineas.indexed)
          _TarjetaProbeta(i + 1, l, puedeRegistrar: h.puedeRegistrar, alPulsar: () => _registroEnEscritorio(l)),
        if (h.veTodos && h.revision.isNotEmpty)
          Seccion(
            icono: Icons.fact_check_rounded,
            titulo: 'Revisión e informe',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'El informe sigue siendo por solicitud. Cuando todas sus probetas estén rotas, pasa a revisión (en escritorio).',
                  style: TextStyle(fontSize: 12.5, color: c.suave),
                ),
                const SizedBox(height: 4),
                for (final r in h.revision)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text(r.codigo, style: const TextStyle(fontWeight: FontWeight.w700)),
                    trailing: Chip2(
                      r.informe != null ? 'Informe ${r.informe}' : r.estadoVisible,
                      color: r.informe != null ? c.ok : (r.estado == 'finalizado' ? c.acento : c.suave),
                    ),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}

class _TarjetaProbeta extends StatelessWidget {
  const _TarjetaProbeta(this.n, this.l, {required this.puedeRegistrar, required this.alPulsar});
  final int n;
  final LineaHoja l;
  final bool puedeRegistrar;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final color = colorEstadoProbeta(c, l.estado);
    final accion = l.estado == 'terminada' ? 'Ver' : (l.estado == 'por_medir' ? 'Registrar' : 'Romper');
    String dato(String? v) => (v == null || v.isEmpty) ? '—' : v;
    return Card(
      key: Key('probeta-${l.id}'),
      shape: l.atrasada
          ? RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(20),
              side: BorderSide(color: c.error),
            )
          : null,
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: (puedeRegistrar || l.estado == 'terminada') ? alPulsar : null,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Text(
                    '$n',
                    style: TextStyle(fontSize: 12, color: c.suave, fontFamily: 'monospace'),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      l.codigo,
                      style: const TextStyle(fontWeight: FontWeight.w800, fontFamily: 'monospace'),
                    ),
                  ),
                  Chip2(l.estadoTexto, color: color),
                ],
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 12,
                runSpacing: 2,
                children: [
                  _Dato('ID cliente', dato(l.codigoCliente)),
                  _Dato('Elemento', dato(l.elemento)),
                  _Dato("f'c", l.fcDiseno == null ? '—' : '${l.fcDiseno} kg/cm²'),
                  _Dato('Moldeo', l.moldeo == null ? '—' : fechaCorta(l.moldeo)),
                  _Dato('Edad', l.edadDias == null ? '—' : '${l.edadDias} d'),
                  _Dato('Solicitud', l.solicitud),
                  _Dato('Técnico', l.tecnico.isEmpty ? 'sin asignar' : l.tecnico),
                ],
              ),
              if (l.atrasada) ...[
                const SizedBox(height: 6),
                Chip2(
                  'Atrasada · ${l.prevista == null ? '' : '${l.prevista!.day.toString().padLeft(2, '0')}/${l.prevista!.month.toString().padLeft(2, '0')}'}',
                  color: c.error,
                ),
              ],
              if (puedeRegistrar || l.estado == 'terminada')
                Align(
                  alignment: Alignment.centerRight,
                  child: Text(
                    accion,
                    style: TextStyle(fontWeight: FontWeight.w700, color: c.acento, fontSize: 13),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Dato extends StatelessWidget {
  const _Dato(this.etiqueta, this.valor);
  final String etiqueta, valor;

  @override
  Widget build(BuildContext context) {
    return Text.rich(
      TextSpan(
        children: [
          TextSpan(
            text: '$etiqueta ',
            style: TextStyle(color: context.col.suave),
          ),
          TextSpan(
            text: valor,
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
        ],
      ),
      style: const TextStyle(fontSize: 12),
    );
  }
}
