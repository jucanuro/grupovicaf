import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../modelos/dashboard.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

/// Colores de los gráficos: los mismos del dashboard web (validados en HU-LIMS-01), más claros en oscuro.
class _Paleta {
  const _Paleta(this.aceptadas, this.gestion, this.perdidas, this.pendiente, this.proceso, this.finalizado, this.gris);
  final Color aceptadas, gestion, perdidas, pendiente, proceso, finalizado, gris;

  static const claro = _Paleta(
    Color(0xFF1BAF7A),
    Color(0xFF2A78D6),
    Color(0xFFEB6834),
    Color(0xFF86B6EF),
    Color(0xFF2A78D6),
    Color(0xFF104281),
    Color(0xFFA9A8A1),
  );
  static const oscuro = _Paleta(
    Color(0xFF2FC993),
    Color(0xFF4D93EE),
    Color(0xFFF58552),
    Color(0xFF9CC4F4),
    Color(0xFF4D93EE),
    Color(0xFF2C63B5),
    Color(0xFF6B7280),
  );
}

/// Inicio: el dashboard del laboratorio (HU-APP-10 a 13). Mismas cifras que /dashboard/ del LIMS web.
class PantallaDashboard extends StatefulWidget {
  const PantallaDashboard({super.key});

  @override
  State<PantallaDashboard> createState() => _PantallaDashboardState();
}

class _PantallaDashboardState extends State<PantallaDashboard> {
  Dashboard? _datos;
  ApiError? _error;
  bool _cargando = false;
  DateTime? _actualizado;
  String _periodo = '6m';
  DateTimeRange? _rango;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_datos == null && _error == null && !_cargando) _cargar();
  }

  Future<void> _cargar() async {
    setState(() {
      _cargando = true;
      _error = null;
    });
    try {
      final d = await context.lims.dashboard(periodo: _periodo, desde: _rango?.start, hasta: _rango?.end);
      if (!mounted) return;
      setState(() {
        _datos = d;
        _actualizado = DateTime.now();
      });
    } on ApiError catch (e) {
      // Sin conexión se quedan las últimas cifras en pantalla, con el aviso arriba (HU-APP-13).
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _cargando = false);
    }
  }

  Future<void> _elegir(String clave) async {
    if (clave == 'rango') {
      final hoy = DateTime.now();
      final r = await showDateRangePicker(
        context: context,
        firstDate: DateTime(2020),
        lastDate: hoy,
        initialDateRange: _rango ?? DateTimeRange(start: hoy.subtract(const Duration(days: 30)), end: hoy),
        helpText: 'Rango de fechas',
      );
      if (r == null) return;
      _rango = r;
    }
    setState(() => _periodo = clave);
    _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final u = context.sesion.usuario;
    final nombre = u?.nombreCompleto.isNotEmpty == true ? u!.nombreCompleto : (u?.username ?? '');
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 8, 8),
              child: Row(
                children: [
                  Avatar(Persona(nombre: nombre, correo: u?.email ?? nombre), tamano: 40),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('Inicio', style: Theme.of(context).textTheme.headlineSmall),
                        Text(
                          'Hola, ${nombre.split(' ').first} · ${diaLargo(DateTime.now())}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: c.suave, fontSize: 13),
                        ),
                      ],
                    ),
                  ),
                  IconButton.filledTonal(
                    tooltip: 'Actualizar',
                    onPressed: _cargando ? null : _cargar,
                    icon: const Icon(Icons.refresh_rounded),
                  ),
                ],
              ),
            ),
            _chips(),
            if (_cargando && _datos != null) const LinearProgressIndicator(minHeight: 2),
            Expanded(child: _cuerpo()),
          ],
        ),
      ),
    );
  }

  Widget _chips() {
    final opciones =
        _datos?.opciones ??
        const [
          OpcionPeriodo('mes', 'Este mes'),
          OpcionPeriodo('6m', 'Últimos 6 meses'),
          OpcionPeriodo('12m', '12 meses'),
          OpcionPeriodo('rango', 'Rango'),
        ];
    return SizedBox(
      height: 48,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        children: [
          for (final o in opciones)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                label: Text(
                  o.clave == 'rango' && _periodo == 'rango' && _datos != null
                      ? '${_corta(_datos!.desde)} – ${_corta(_datos!.hasta)}'
                      : o.clave == 'rango'
                      ? 'Rango…'
                      : o.etiqueta,
                ),
                selected: _periodo == o.clave,
                showCheckmark: false,
                onSelected: _cargando ? null : (_) => _elegir(o.clave),
              ),
            ),
        ],
      ),
    );
  }

  static String _corta(DateTime d) => '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}';

  Widget _cuerpo() {
    final d = _datos;
    if (d == null) {
      if (_error != null) {
        return Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar);
      }
      return const EsqueletoBandeja(filas: 6);
    }
    final c = context.col;
    final p = context.oscuro ? _Paleta.oscuro : _Paleta.claro;
    return RefreshIndicator(
      onRefresh: _cargar,
      child: ListView(
        key: const Key('lista-dashboard'),
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
        children: [
          if (_error != null) ...[_AvisoError(texto: _error!.mensaje, alReintentar: _cargar), const SizedBox(height: 10)],
          _cifras(d, p),
          if (d.vencidasTotal > 0) ...[const SizedBox(height: 10), _vencidas(d)],
          const SizedBox(height: 10),
          _Tarjeta(
            titulo: 'Cotizaciones por mes',
            sub: d.comercialConDatos ? '${d.emitidas} emitidas · toca una barra para ver el detalle' : null,
            child: d.comercialConDatos ? _CotizacionesMes(meses: d.porMes, p: p) : const _SinDatos(),
          ),
          const SizedBox(height: 10),
          _Tarjeta(titulo: 'Embudo comercial', child: d.comercialConDatos ? _embudo(d, p) : const _SinDatos()),
          const SizedBox(height: 10),
          _Tarjeta(
            titulo: 'Solicitudes de ensayo',
            sub: d.solicitudesTotal > 0 ? '${d.solicitudesTotal} en el periodo' : null,
            child: d.solicitudesTotal > 0 ? _solicitudes(d, p) : const _SinDatos(),
          ),
          const SizedBox(height: 10),
          _Tarjeta(
            titulo: 'Ensayos terminados por semana',
            sub: 'Últimas ${d.ensayosSemana.length} semanas · ${d.ensayosSemanaTotal} ensayos',
            child: d.ensayosSemanaTotal > 0
                ? _Semanas(semanas: d.ensayosSemana, p: p)
                : const _SinDatos(texto: 'Sin ensayos terminados en estas semanas'),
          ),
          const SizedBox(height: 10),
          _Tarjeta(
            titulo: 'Proyectos por estado',
            sub: d.proyectosTotal > 0 ? 'Iniciados en el periodo · ${d.proyectosTotal}' : null,
            child: d.proyectosTotal > 0 ? _proyectos(d, p) : const _SinDatos(),
          ),
          const SizedBox(height: 14),
          if (_actualizado != null)
            Center(
              child: Text(
                'Actualizado a las ${hora(_actualizado!)} · desliza hacia abajo para refrescar',
                style: TextStyle(color: c.suave, fontSize: 12),
              ),
            ),
        ],
      ),
    );
  }

  Widget _cifras(Dashboard d, _Paleta p) {
    final tasa = d.tasaPorMes.whereType<int>().toList();
    final dif = switch (d.tendencia) {
      'sube' => '▲ ${d.diferencia} más que el periodo anterior',
      'baja' => '▼ ${d.diferencia} menos que el periodo anterior',
      _ => '= Igual que el periodo anterior',
    };
    return Column(
      children: [
        IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: _Cifra(titulo: 'Cotizaciones emitidas', valor: '${d.emitidas}', detalle: dif, fuerte: true),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: _Cifra(
                  titulo: 'Tasa de aceptación',
                  valor: d.tasaAceptacion == null ? '—' : '${d.tasaAceptacion} %',
                  detalle: d.tasaAceptacion == null ? 'Aún no hay cotizaciones decididas' : 'de las decididas',
                  serie: tasa,
                  color: p.aceptadas,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: _Cifra(
                  titulo: 'Clientes',
                  valor: '${d.clientesTotal}',
                  detalle: d.clientesNuevos > 0
                      ? '+${d.clientesNuevos} nuevos en el periodo'
                      : 'Sin clientes nuevos en el periodo',
                  detalleOk: d.clientesNuevos > 0,
                  serie: d.clientesPorMes,
                  color: p.gestion,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: _Cifra(
                  titulo: 'Informes por enviar',
                  valor: '${d.informesPorEnviar}',
                  detalle: '${d.informesEmitidos} emitidos en el periodo',
                  serie: d.informesPorMes,
                  color: p.perdidas,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _vencidas(Dashboard d) {
    final c = context.col;
    final fondo = context.oscuro ? const Color(0xFF3A2A0C) : const Color(0xFFFEF3C7);
    return Container(
      key: const Key('vencidas'),
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      decoration: BoxDecoration(
        color: fondo,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: c.alerta.withValues(alpha: .35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.warning_amber_rounded, color: c.alerta, size: 20),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  '${d.vencidasTotal} solicitud${d.vencidasTotal == 1 ? '' : 'es'} vencida${d.vencidasTotal == 1 ? '' : 's'}',
                  style: TextStyle(color: c.alerta, fontWeight: FontWeight.w700, fontSize: 15),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          for (final v in d.vencidas)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      v.codigo,
                      style: TextStyle(fontWeight: FontWeight.w600, color: c.texto),
                    ),
                  ),
                  Text(
                    '${v.diasAtraso} día${v.diasAtraso == 1 ? '' : 's'} de atraso',
                    style: TextStyle(color: c.error, fontWeight: FontWeight.w600, fontSize: 13),
                  ),
                ],
              ),
            ),
          if (d.vencidasTotal > d.vencidas.length)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text('y ${d.vencidasTotal - d.vencidas.length} más', style: TextStyle(color: c.suave, fontSize: 13)),
            ),
        ],
      ),
    );
  }

  Widget _embudo(Dashboard d, _Paleta p) {
    final c = context.col;
    Widget fila(String etiqueta, int n, Color color, String? nota) => Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(etiqueta, style: TextStyle(color: c.texto)),
              ),
              Text(
                '$n',
                style: TextStyle(fontWeight: FontWeight.w700, color: c.texto),
              ),
            ],
          ),
          const SizedBox(height: 4),
          _Barra(fraccion: d.emitidas == 0 ? 0 : n / d.emitidas, color: color, alto: 12),
          if (nota != null)
            Padding(
              padding: const EdgeInsets.only(top: 3),
              child: Text(nota, style: TextStyle(color: c.suave, fontSize: 12)),
            ),
        ],
      ),
    );
    return Column(
      children: [
        fila('Emitidas', d.emitidas, p.gestion, d.pctEnviadas == null ? null : '↓ ${d.pctEnviadas} % se envió al cliente'),
        fila(
          'Enviadas al cliente',
          d.enviadas,
          p.gestion,
          d.pctAceptadasDeEnviadas == null
              ? '↓ Aún no hay cotizaciones enviadas'
              : '↓ ${d.pctAceptadasDeEnviadas} % de las enviadas se aceptó',
        ),
        fila('Aceptadas', d.aceptadas, p.finalizado, null),
      ],
    );
  }

  Widget _solicitudes(Dashboard d, _Paleta p) {
    final colores = {'pendiente': p.pendiente, 'proceso': p.proceso, 'finalizado': p.finalizado};
    final c = context.col;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 4),
        ClipRRect(
          borderRadius: BorderRadius.circular(8),
          child: SizedBox(
            height: 26,
            child: Row(
              children: [
                for (final s in d.segmentos)
                  if (s.cantidad > 0)
                    Expanded(
                      flex: s.cantidad,
                      child: Container(
                        color: colores[s.clave] ?? p.gris,
                        alignment: Alignment.center,
                        child: s.cantidad * 100 / d.solicitudesTotal >= 8
                            ? Text(
                                '${s.cantidad}',
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                  color: s.clave == 'pendiente' ? const Color(0xFF0B0B0B) : Colors.white,
                                ),
                              )
                            : null,
                      ),
                    ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 12,
          runSpacing: 4,
          children: [
            for (final s in d.segmentos)
              _Leyenda(color: colores[s.clave] ?? p.gris, texto: '${s.etiqueta} ${s.cantidad}', suave: c.suave),
          ],
        ),
      ],
    );
  }

  Widget _proyectos(Dashboard d, _Paleta p) {
    final c = context.col;
    final maximo = d.etapas.fold<int>(0, (m, e) => e.cantidad > m ? e.cantidad : m);
    return Column(
      children: [
        for (final e in d.etapas)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Row(
              children: [
                SizedBox(
                  width: 128,
                  child: Text(
                    e.etiqueta,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 13, color: c.texto),
                  ),
                ),
                Expanded(
                  child: _Barra(
                    fraccion: maximo == 0 ? 0 : e.cantidad / maximo,
                    color: e.clave == 'CANCELADO' ? p.gris : p.gestion,
                    alto: 14,
                    fondo: false,
                  ),
                ),
                SizedBox(
                  width: 32,
                  child: Text(
                    '${e.cantidad}',
                    textAlign: TextAlign.right,
                    style: TextStyle(fontWeight: FontWeight.w700, color: c.texto),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _AvisoError extends StatelessWidget {
  const _AvisoError({required this.texto, required this.alReintentar});
  final String texto;
  final VoidCallback alReintentar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 6, 6, 6),
      decoration: BoxDecoration(color: c.error.withValues(alpha: .1), borderRadius: BorderRadius.circular(14)),
      child: Row(
        children: [
          Icon(Icons.cloud_off_rounded, color: c.error, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Text('$texto Se muestran las últimas cifras.', style: TextStyle(color: c.texto, fontSize: 13)),
          ),
          TextButton(onPressed: alReintentar, child: const Text('Reintentar')),
        ],
      ),
    );
  }
}

class _Tarjeta extends StatelessWidget {
  const _Tarjeta({required this.titulo, required this.child, this.sub});
  final String titulo;
  final String? sub;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              titulo,
              style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700, color: c.texto),
            ),
            if (sub != null)
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Text(sub!, style: TextStyle(color: c.suave, fontSize: 12)),
              ),
            const SizedBox(height: 8),
            child,
          ],
        ),
      ),
    );
  }
}

class _SinDatos extends StatelessWidget {
  const _SinDatos({this.texto = 'Sin datos en este periodo'});
  final String texto;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 14),
    child: Center(
      child: Text(texto, style: TextStyle(color: context.col.suave)),
    ),
  );
}

class _Leyenda extends StatelessWidget {
  const _Leyenda({required this.color, required this.texto, required this.suave});
  final Color color, suave;
  final String texto;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 10,
        height: 10,
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(3)),
      ),
      const SizedBox(width: 5),
      Text(texto, style: TextStyle(color: suave, fontSize: 12)),
    ],
  );
}

class _Barra extends StatelessWidget {
  const _Barra({required this.fraccion, required this.color, this.alto = 12, this.fondo = true});
  final double fraccion;
  final Color color;
  final double alto;
  final bool fondo;

  @override
  Widget build(BuildContext context) => Container(
    height: alto,
    decoration: BoxDecoration(color: fondo ? context.col.superficie2 : null, borderRadius: BorderRadius.circular(alto / 2)),
    alignment: Alignment.centerLeft,
    child: FractionallySizedBox(
      widthFactor: fraccion.clamp(0, 1).toDouble(),
      child: Container(
        decoration: BoxDecoration(
          color: color,
          borderRadius: fondo ? BorderRadius.circular(alto / 2) : BorderRadius.horizontal(right: Radius.circular(alto / 2)),
        ),
      ),
    ),
  );
}

/// Cifra principal con minigráfico opcional (REQ-LIMS-86).
class _Cifra extends StatelessWidget {
  const _Cifra({
    required this.titulo,
    required this.valor,
    required this.detalle,
    this.serie = const [],
    this.color,
    this.fuerte = false,
    this.detalleOk = false,
  });
  final String titulo, valor, detalle;
  final List<int> serie;
  final Color? color;
  final bool fuerte, detalleOk;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final claro = fuerte ? Colors.white : c.texto;
    final suave = fuerte ? const Color(0xFFE0E7FF) : (detalleOk ? c.ok : c.suave);
    return Container(
      padding: const EdgeInsets.fromLTRB(13, 12, 13, 12),
      decoration: BoxDecoration(
        gradient: fuerte ? c.degradado : null,
        color: fuerte ? null : c.superficie,
        borderRadius: BorderRadius.circular(18),
        border: fuerte ? null : Border.all(color: c.borde),
      ),
      child: Stack(
        children: [
          if (serie.length >= 2 && color != null)
            Positioned(
              top: 2,
              right: 0,
              child: CustomPaint(size: const Size(54, 22), painter: _Minigrafico(serie, color!)),
            ),
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: EdgeInsets.only(right: serie.length >= 2 ? 56 : 0),
                child: Text(
                  titulo,
                  style: TextStyle(color: fuerte ? const Color(0xFFE0E7FF) : c.suave, fontSize: 12, fontWeight: FontWeight.w600),
                ),
              ),
              const SizedBox(height: 2),
              Text(
                valor,
                style: TextStyle(color: claro, fontSize: 28, fontWeight: FontWeight.w700, letterSpacing: -.5),
              ),
              const SizedBox(height: 2),
              Text(
                detalle,
                style: TextStyle(color: suave, fontSize: 12, fontWeight: detalleOk ? FontWeight.w600 : FontWeight.w400),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _Minigrafico extends CustomPainter {
  _Minigrafico(this.valores, this.color);
  final List<int> valores;
  final Color color;

  @override
  void paint(Canvas canvas, Size s) {
    final maximo = valores.reduce((a, b) => a > b ? a : b);
    final paso = s.width / (valores.length - 1);
    final camino = Path();
    for (var i = 0; i < valores.length; i++) {
      final y = s.height - 2 - (maximo == 0 ? 0 : valores[i] / maximo) * (s.height - 4);
      i == 0 ? camino.moveTo(0, y) : camino.lineTo(i * paso, y);
    }
    canvas.drawPath(
      camino,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_Minigrafico old) => old.valores != valores || old.color != color;
}

/// Barras apiladas por mes; al tocar una se muestra su detalle debajo.
class _CotizacionesMes extends StatefulWidget {
  const _CotizacionesMes({required this.meses, required this.p});
  final List<MesCotizaciones> meses;
  final _Paleta p;

  @override
  State<_CotizacionesMes> createState() => _CotizacionesMesState();
}

class _CotizacionesMesState extends State<_CotizacionesMes> {
  int? _elegido;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final p = widget.p;
    final meses = widget.meses;
    final maximo = meses.fold<int>(0, (m, e) => e.total > m ? e.total : m);
    final elegido = _elegido == null || _elegido! >= meses.length ? null : meses[_elegido!];
    final apretado = meses.length > 8;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 12,
          children: [
            _Leyenda(color: p.aceptadas, texto: 'Aceptadas', suave: c.suave),
            _Leyenda(color: p.gestion, texto: 'En gestión', suave: c.suave),
            _Leyenda(color: p.perdidas, texto: 'Perdidas', suave: c.suave),
          ],
        ),
        const SizedBox(height: 10),
        SizedBox(
          height: 150,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (var i = 0; i < meses.length; i++)
                Expanded(
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTap: () => setState(() => _elegido = _elegido == i ? null : i),
                    child: Padding(
                      padding: EdgeInsets.symmetric(horizontal: apretado ? 2 : 5),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.end,
                        children: [
                          if (meses[i].total > 0 && !apretado)
                            Text(
                              '${meses[i].total}',
                              style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: c.texto),
                            ),
                          const SizedBox(height: 2),
                          _Apilada(
                            alto: maximo == 0 ? 0 : 108 * meses[i].total / maximo,
                            partes: [
                              (meses[i].aceptadas, p.aceptadas),
                              (meses[i].enGestion, p.gestion),
                              (meses[i].perdidas, p.perdidas),
                            ],
                            elegida: _elegido == i,
                          ),
                          const SizedBox(height: 4),
                          Text(
                            meses[i].etiqueta,
                            maxLines: 1,
                            overflow: TextOverflow.clip,
                            style: TextStyle(
                              fontSize: apretado ? 9 : 11,
                              color: _elegido == i ? c.acento : c.suave,
                              fontWeight: _elegido == i ? FontWeight.w700 : FontWeight.w400,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
        if (elegido != null)
          Container(
            key: const Key('detalle-mes'),
            margin: const EdgeInsets.only(top: 8),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(12)),
            child: Text(
              '${elegido.etiquetaLarga}: ${elegido.total} emitidas · ${elegido.aceptadas} aceptadas · '
              '${elegido.enGestion} en gestión · ${elegido.perdidas} perdidas',
              style: TextStyle(color: c.texto, fontSize: 13),
            ),
          ),
      ],
    );
  }
}

class _Apilada extends StatelessWidget {
  const _Apilada({required this.alto, required this.partes, this.elegida = false});
  final double alto;
  final List<(int, Color)> partes;
  final bool elegida;

  @override
  Widget build(BuildContext context) {
    final total = partes.fold<int>(0, (s, e) => s + e.$1);
    if (total == 0) return const SizedBox(height: 0);
    return Container(
      height: alto < 3 ? 3 : alto,
      decoration: BoxDecoration(
        borderRadius: const BorderRadius.vertical(top: Radius.circular(5)),
        border: elegida ? Border.all(color: context.col.texto, width: 1.5) : null,
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          // De arriba hacia abajo: perdidas, en gestión, aceptadas (como la web).
          for (final (n, color) in partes.reversed)
            if (n > 0)
              Expanded(
                flex: n,
                child: Container(color: color),
              ),
        ],
      ),
    );
  }
}

class _Semanas extends StatelessWidget {
  const _Semanas({required this.semanas, required this.p});
  final List<Cantidad> semanas;
  final _Paleta p;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final maximo = semanas.fold<int>(0, (m, e) => e.cantidad > m ? e.cantidad : m);
    return Column(
      children: [
        SizedBox(
          height: 90,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (var i = 0; i < semanas.length; i++)
                Expanded(
                  child: Tooltip(
                    message: '${semanas[i].etiquetaLarga}: ${semanas[i].cantidad}',
                    triggerMode: TooltipTriggerMode.tap,
                    child: Container(
                      margin: const EdgeInsets.symmetric(horizontal: 2.5),
                      height: maximo == 0
                          ? 0
                          : (86 * semanas[i].cantidad / maximo).clamp(semanas[i].cantidad > 0 ? 3 : 0, 86).toDouble(),
                      decoration: BoxDecoration(
                        color: i == semanas.length - 1 ? p.finalizado : p.gestion,
                        borderRadius: const BorderRadius.vertical(top: Radius.circular(4)),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 4),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            if (semanas.isNotEmpty) Text(semanas.first.etiqueta, style: TextStyle(fontSize: 11, color: c.suave)),
            if (semanas.isNotEmpty) Text(semanas.last.etiqueta, style: TextStyle(fontSize: 11, color: c.suave)),
          ],
        ),
      ],
    );
  }
}
