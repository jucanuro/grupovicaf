import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../api/lims_api.dart' show rutaMedidasSolicitud;
import '../modelos/registro.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'medidas.dart';
import 'registro.dart';
import 'sesion_ensayo.dart';

/// «Resultados de la solicitud» como escritorio (`/proyectos/resultados/solicitud/<id>/`): los 4 pasos, el avance,
/// «Medir y pesar todas primero», la sesión de ensayo de cada técnico con «Abrir sesión» y cada ensayo con su estado y
/// fotos; tocarlo abre su registro (el mismo de Programa del día y Mis ensayos). Revisión, aprobación e informe siguen
/// en PC: aquí se ven como pasos.
class SeccionResultados extends StatefulWidget {
  const SeccionResultados({super.key, required this.solicitudId, this.alCambiar});
  final int solicitudId;

  /// Tras registrar algo (para que la solicitud recargue su avance).
  final VoidCallback? alCambiar;

  @override
  State<SeccionResultados> createState() => _SeccionResultadosState();
}

class _SeccionResultadosState extends State<SeccionResultados> {
  ResultadosSolicitud? _r;
  ApiError? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_r == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    try {
      final r = await context.lims.resultadosSolicitud(widget.solicitudId);
      if (mounted) setState(() => _r = r);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _abrir(Widget pantalla, {bool dialogo = false}) async {
    await Navigator.push<Object?>(context, MaterialPageRoute(fullscreenDialog: dialogo, builder: (_) => pantalla));
    if (!mounted) return;
    await _cargar();
    widget.alCambiar?.call();
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final c = context.col;
    if (r == null) {
      return _error == null
          ? const Padding(padding: EdgeInsets.all(16), child: LinearProgressIndicator())
          : Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                _error!.mensaje,
                style: TextStyle(color: c.error, fontWeight: FontWeight.w600),
              ),
            );
    }
    final lineas = r.lineas;
    return Column(
      key: const Key('resultados-solicitud'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Pasos y avance.
        Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final p in r.pasos) _Paso(p),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Text(
                      'Avance',
                      style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700, color: c.texto),
                    ),
                    const Spacer(),
                    Text(
                      '${r.terminadas} de ${r.total}',
                      style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: c.texto),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                ClipRRect(
                  borderRadius: BorderRadius.circular(8),
                  child: LinearProgressIndicator(value: r.total == 0 ? 0 : r.terminadas / r.total, minHeight: 8),
                ),
              ],
            ),
          ),
        ),
        if (r.faltanDatosCliente.isNotEmpty)
          Container(
            margin: const EdgeInsets.only(top: 8),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: c.alerta.withValues(alpha: .10),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: c.alerta.withValues(alpha: .5)),
            ),
            child: Text(
              'Faltan datos del cliente (FOR-004: f\'c y fecha de moldeo) en ${r.faltanDatosCliente.join(', ')}. '
              'Sin ellos no se calcula la edad ni el % de f\'c: pídelos o cópialos al registrar.',
              style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, color: c.texto),
            ),
          ),
        // Sesión de ensayo de cada técnico.
        for (final s in r.sesiones)
          Card(
            key: Key('sesion-tecnico-${s.tecnicoId}'),
            margin: const EdgeInsets.only(top: 8),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 12, 12),
              child: Row(
                children: [
                  Icon(Icons.thermostat_rounded, color: s.sesion == null ? c.alerta : c.ok),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Sesión de ensayo · ${s.tecnico}${s.propia ? ' (tú)' : ''}',
                          style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: c.texto),
                        ),
                        Text(
                          s.sesion == null ? 'Sin sesión abierta: sin ella no se termina una probeta.' : s.sesion!.resumen,
                          style: TextStyle(fontSize: 13, color: s.sesion == null ? c.alerta : c.texto.withValues(alpha: .8)),
                        ),
                      ],
                    ),
                  ),
                  if (r.puedeRegistrar)
                    FilledButton.tonal(
                      key: Key('abrir-sesion-${s.tecnicoId}'),
                      onPressed: () => _abrir(PantallaSesionEnsayo(tecnico: s.propia ? null : s.tecnicoId), dialogo: true),
                      child: Text(s.sesion == null ? 'Abrir' : 'Ver'),
                    ),
                ],
              ),
            ),
          ),
        if (r.puedeRegistrar && r.hayCompresionPendiente)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: OutlinedButton.icon(
              key: const Key('medir-todas-solicitud'),
              style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
              onPressed: () => _abrir(PantallaMedidas(ruta: rutaMedidasSolicitud(widget.solicitudId))),
              icon: const Icon(Icons.straighten_rounded),
              label: const Text('Medir y pesar todas primero'),
            ),
          ),
        const SizedBox(height: 4),
        // Ensayos: en proceso, por registrar y terminados, como escritorio.
        for (final (k, l) in lineas.indexed) ...[
          if (k == 0 || lineas[k - 1].grupo != l.grupo)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 14, 6, 6),
              child: Text(
                '${l.grupoTexto} (${lineas.where((x) => x.grupo == l.grupo).length})'.toUpperCase(),
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w800,
                  letterSpacing: .6,
                  color: c.texto.withValues(alpha: .7),
                ),
              ),
            ),
          _Linea(l, alAbrir: r.puedeRegistrar ? () => _abrir(PantallaRegistro(detalleId: l.id)) : null),
        ],
        if (r.ocultas > 0)
          Padding(
            padding: const EdgeInsets.all(8),
            child: Text(
              '${r.ocultas} ensayo${r.ocultas == 1 ? '' : 's'} de otros técnicos no se muestra${r.ocultas == 1 ? '' : 'n'}.',
              style: TextStyle(fontSize: 13, color: c.texto.withValues(alpha: .7)),
            ),
          ),
      ],
    );
  }
}

class _Paso extends StatelessWidget {
  const _Paso(this.p);
  final PasoSolicitud p;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final color = p.hecho ? c.ok : (p.actual ? c.acento : c.borde);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          Container(
            width: 30,
            height: 30,
            alignment: Alignment.center,
            decoration: BoxDecoration(color: p.hecho || p.actual ? color : c.superficie2, shape: BoxShape.circle),
            child: p.hecho
                ? const Icon(Icons.check_rounded, size: 18, color: Colors.white)
                : Text(
                    '${p.n}',
                    style: TextStyle(fontWeight: FontWeight.w800, color: p.actual ? Colors.white : c.texto.withValues(alpha: .7)),
                  ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              p.titulo,
              style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: p.actual ? c.acento : c.texto),
            ),
          ),
          Text(
            p.detalle,
            style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: c.texto.withValues(alpha: .75)),
          ),
        ],
      ),
    );
  }
}

class _Linea extends StatelessWidget {
  const _Linea(this.l, {this.alAbrir});
  final LineaResultado l;
  final VoidCallback? alAbrir;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final colorEstado = switch (l.color) {
      'verde' => c.ok,
      'ambar' => c.alerta,
      'rojo' => c.error,
      'azul' => c.acento,
      _ => c.texto.withValues(alpha: .65),
    };
    final boton = l.terminado ? 'Ver' : (l.empezado ? 'Continuar' : 'Registrar');
    return Card(
      key: Key('linea-resultado-${l.id}'),
      margin: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: alAbrir,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 12, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          l.codigo,
                          style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w800, color: c.acento),
                        ),
                        if (l.detalleMuestra.isNotEmpty)
                          Text(l.detalleMuestra, style: TextStyle(fontSize: 13.5, color: c.texto.withValues(alpha: .85))),
                      ],
                    ),
                  ),
                  Chip2(l.estado, color: colorEstado),
                ],
              ),
              const SizedBox(height: 6),
              Text(
                l.ensayo,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.texto),
              ),
              Text(
                [if (l.norma.isNotEmpty) l.norma, if (l.tecnico.isNotEmpty) l.tecnico].join(' · '),
                style: TextStyle(fontSize: 13, color: c.texto.withValues(alpha: .75)),
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Icon(Icons.photo_camera_rounded, size: 18, color: c.texto.withValues(alpha: .7)),
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(
                      l.compresion ? 'Fotos ${l.fotos} de ${l.fotosTotal}' : '${l.fotos} foto${l.fotos == 1 ? '' : 's'}',
                      style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, color: c.texto),
                    ),
                  ),
                  if (alAbrir != null)
                    FilledButton.icon(
                      key: Key('registrar-${l.id}'),
                      onPressed: alAbrir,
                      icon: Icon(l.terminado ? Icons.visibility_rounded : Icons.edit_note_rounded, size: 19),
                      label: Text(boton),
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
