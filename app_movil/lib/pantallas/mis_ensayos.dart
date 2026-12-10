import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/ensayos.dart' show fechaCorta;
import '../modelos/programa.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';

const _diasCortos = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom'];

/// Color de la etiqueta de cada fila, como «Resultados de ensayo» en escritorio.
Color colorEstadoMiEnsayo(Colores c, String estado) => switch (estado) {
  'por_revisar' => c.acento2,
  'aprobado' || 'terminado' => c.ok,
  'devuelta' || 'atrasado' => c.error,
  'en_curso' => c.alerta,
  _ => c.suave,
};

/// Mis ensayos (HU-APP-30), como «Resultados de ensayo» (`/proyectos/resultados/`): pestañas Pendientes / Terminados
/// con su conteo, pendientes agrupados por fecha de entrega y terminados por el día en que se terminaron.
class PantallaMisEnsayos extends StatefulWidget {
  const PantallaMisEnsayos({super.key});

  @override
  State<PantallaMisEnsayos> createState() => _PantallaMisEnsayosState();
}

class _PantallaMisEnsayosState extends State<PantallaMisEnsayos> {
  MisEnsayos? _m;
  ApiError? _error;
  String _vista = 'pendientes';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_m == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final m = await context.lims.misEnsayos(vista: _vista);
      if (mounted) setState(() => _m = m);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _ver(String vista) {
    if (vista == _vista) return;
    setState(() {
      _vista = vista;
      _m = null;
    });
    _cargar();
  }

  void _abrir(FilaMiEnsayo f) {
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
                f.codigo,
                style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17, fontFamily: 'monospace'),
              ),
              const SizedBox(height: 4),
              Text('${f.ensayo} · ${f.solicitud}', style: TextStyle(color: ctx.col.suave)),
              const SizedBox(height: 12),
              const Text(
                'El registro del ensayo (fotos, formulario y rotura) y la revisión llegan a la app en la siguiente entrega. '
                'Por ahora ábrelo en escritorio, en «Resultados de ensayo».',
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final m = _m;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Mis ensayos')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
            child: SegmentedButton<String>(
              showSelectedIcon: false,
              segments: [
                ButtonSegment(
                  value: 'pendientes',
                  icon: const Icon(Icons.schedule_rounded, size: 18),
                  label: Text('Pendientes${m != null ? ' · ${m.nPendientes}' : ''}', key: const Key('vista-pendientes')),
                ),
                ButtonSegment(
                  value: 'terminados',
                  icon: const Icon(Icons.check_circle_outline_rounded, size: 18),
                  label: Text('Terminados${m != null ? ' · ${m.nTerminados}' : ''}', key: const Key('vista-terminados')),
                ),
              ],
              selected: {_vista},
              onSelectionChanged: (s) => _ver(s.first),
            ),
          ),
          Expanded(
            child: _error != null && m == null
                ? Vacio(icono: Icons.cloud_off_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
                : m == null
                ? const EsqueletoBandeja(filas: 5)
                : RefreshIndicator(onRefresh: _cargar, child: _lista(m, c)),
          ),
        ],
      ),
    );
  }

  Widget _lista(MisEnsayos m, Colores c) {
    final grupos = <DateTime?, List<FilaMiEnsayo>>{};
    for (final f in m.filas) {
      grupos.putIfAbsent(f.grupo, () => []).add(f);
    }
    final s = m.sesion;
    return ListView(
      key: const Key('lista-mis-ensayos'),
      padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
      children: [
        Text(
          m.vista == 'terminados'
              ? (m.nTerminados > 0 ? 'Más recientes primero' : 'Aún ninguno')
              : (m.nPendientes > 0
                    ? '${m.nEnCurso > 0 ? '${m.nEnCurso} en curso · ' : ''}faltan ${m.nPendientes}'
                    : 'Todo al día'),
          style: TextStyle(fontSize: 12.5, color: c.suave),
        ),
        const SizedBox(height: 6),
        Card(
          key: const Key('sesion-mis-ensayos'),
          shape: s != null
              ? RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(20),
                  side: BorderSide(color: c.ok),
                )
              : null,
          child: ListTile(
            leading: Icon(
              s == null ? Icons.pause_circle_outline_rounded : Icons.play_circle_fill_rounded,
              color: s == null ? c.suave : c.ok,
            ),
            title: Text(s == null ? 'Sin sesión abierta' : 'Sesión abierta · ${fechaCorta(s.fecha)}'),
            subtitle: Text(
              s == null
                  ? 'Las probetas de compresión se terminan con una sesión abierta (temperatura, humedad y equipos). Por ahora se abre en escritorio.'
                  : 'Inicio ${s.temperatura ?? '—'} °C · ${s.humedad ?? '—'} % HR · ${s.terminadas} terminada${s.terminadas == 1 ? '' : 's'}'
                        '${s.equipos.isEmpty ? '' : '\n${s.equipos.join(' · ')}'}',
            ),
          ),
        ),
        if (m.vista != 'terminados' && m.nEnCurso > 0)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Text.rich(
              TextSpan(
                children: [
                  const TextSpan(text: 'Tienes '),
                  TextSpan(
                    text: '${m.nEnCurso}',
                    style: const TextStyle(fontWeight: FontWeight.w800),
                  ),
                  TextSpan(text: ' ensayo${m.nEnCurso == 1 ? '' : 's'} en curso: sigue donde lo dejaste.'),
                ],
              ),
              style: TextStyle(color: c.alerta, fontSize: 13),
            ),
          ),
        if (m.filas.isEmpty)
          Vacio(
            icono: Icons.task_alt_rounded,
            titulo: m.vista == 'terminados' ? 'Aún no hay ensayos terminados.' : 'No tienes ensayos pendientes.',
          ),
        for (final e in grupos.entries) ...[
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 12, 4, 6),
            child: Row(
              children: [
                Icon(
                  m.vista == 'terminados' ? Icons.check_circle_outline_rounded : Icons.event_rounded,
                  size: 16,
                  color: c.suave,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    _titulo(e.key, m),
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: _atrasado(e.key, m) ? c.error : c.texto),
                  ),
                ),
                Chip2('${e.value.length}', color: c.suave),
              ],
            ),
          ),
          for (final f in e.value) _FilaMiEnsayo(f, alPulsar: () => _abrir(f)),
        ],
      ],
    );
  }

  bool _atrasado(DateTime? d, MisEnsayos m) => m.vista != 'terminados' && d != null && d.isBefore(m.hoy);

  String _titulo(DateTime? d, MisEnsayos m) {
    if (d == null) return 'Sin fecha';
    final prefijo = DateUtils.isSameDay(d, m.hoy) ? 'Hoy · ' : (_atrasado(d, m) ? 'Atrasado · ' : '');
    return '$prefijo${_diasCortos[d.weekday - 1]} ${fechaCorta(d)}';
  }
}

class _FilaMiEnsayo extends StatelessWidget {
  const _FilaMiEnsayo(this.f, {required this.alPulsar});
  final FilaMiEnsayo f;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final avance = f.fotosTotal == 0 ? 0.0 : (f.fotos / f.fotosTotal).clamp(0, 1).toDouble();
    return Card(
      key: Key('mi-ensayo-${f.id}'),
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alPulsar,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 10, 12),
          child: Row(
            children: [
              IconoTonal(f.plantilla == 'compresion' ? Icons.hardware_rounded : Icons.science_rounded, tamano: 36),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      f.codigo,
                      style: const TextStyle(fontWeight: FontWeight.w800, fontFamily: 'monospace'),
                    ),
                    Text(f.ensayo, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12.5)),
                    Text(
                      [f.solicitud, f.norma, 'Entrega ${fechaCorta(f.entrega)}'].where((x) => x.isNotEmpty).join(' · '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 11.5, color: c.suave),
                    ),
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        SizedBox(
                          width: 70,
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(99),
                            child: LinearProgressIndicator(value: avance, minHeight: 5),
                          ),
                        ),
                        const SizedBox(width: 6),
                        Text('${f.fotos}/${f.fotosTotal} fotos', style: TextStyle(fontSize: 11.5, color: c.suave)),
                        const SizedBox(width: 8),
                        Flexible(child: Chip2(f.estadoTexto, color: colorEstadoMiEnsayo(c, f.estado))),
                      ],
                    ),
                  ],
                ),
              ),
              Icon(Icons.chevron_right_rounded, color: c.suave),
            ],
          ),
        ),
      ),
    );
  }
}
