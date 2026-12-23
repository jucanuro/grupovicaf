import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';

/// Responder la evaluación (como `examen.html`): reacción (5 criterios de 1 a 5), las 10 preguntas y cómo lo
/// implementará. La nota la calcula el servidor; un solo envío por persona y versión.
class PantallaEvaluacion extends StatefulWidget {
  const PantallaEvaluacion({super.key, required this.convocatoriaId});
  final int convocatoriaId;

  @override
  State<PantallaEvaluacion> createState() => _PantallaEvaluacionState();
}

class _PantallaEvaluacionState extends State<PantallaEvaluacion> {
  Evaluacion? _e;
  ApiError? _error;
  final _reaccion = <int, int>{};
  final _respuestas = <int, String>{};
  final _cortas = <int, TextEditingController>{};
  final _implementacion = TextEditingController();
  bool _enviando = false;
  ResultadoCap? _resultado;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_e == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    for (final c in _cortas.values) {
      c.dispose();
    }
    _implementacion.dispose();
    super.dispose();
  }

  Future<void> _cargar() async {
    try {
      final e = await context.capacitaciones.evaluacion(widget.convocatoriaId);
      if (mounted) setState(() => _e = e);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  String? _falta(Evaluacion e) {
    for (var i = 0; i < e.criterios.length; i++) {
      if (_reaccion[i] == null) return 'Valora «${e.criterios[i].texto}».';
    }
    for (final p in e.preguntas) {
      final v = p.tipo == 'corta' ? _cortas[p.id]?.text.trim() ?? '' : _respuestas[p.id] ?? '';
      if (v.isEmpty) return 'Falta responder la pregunta ${p.orden}.';
    }
    if (_implementacion.text.trim().isEmpty) return 'Cuéntanos cómo lo aplicarás en tu trabajo.';
    return null;
  }

  Future<void> _enviar(Evaluacion e) async {
    final falta = _falta(e);
    if (falta != null) {
      avisar(context, falta, error: true);
      return;
    }
    final ok = await confirmar(context, '¿Enviar la evaluación?', texto: 'Solo se envía una vez.', si: 'Enviar');
    if (!ok || !mounted) return;
    setState(() => _enviando = true);
    try {
      final r = await context.capacitaciones.responder(
        widget.convocatoriaId,
        version: e.version,
        reaccion: [for (var i = 0; i < e.criterios.length; i++) _reaccion[i]!],
        respuestas: {for (final p in e.preguntas) '${p.id}': p.tipo == 'corta' ? _cortas[p.id]!.text.trim() : _respuestas[p.id]!},
        implementacion: _implementacion.text.trim(),
      );
      if (mounted) setState(() => _resultado = r);
    } on ApiError catch (err) {
      if (mounted) avisar(context, err.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final e = _e;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(title: const Text('Evaluación')),
      body: _resultado != null
          ? _terminado(c)
          : _error != null
          ? Vacio(icono: Icons.lock_clock_rounded, titulo: _error!.mensaje)
          : e == null
          ? const EsqueletoBandeja(filas: 6)
          : ListView(
              key: const Key('cap-evaluacion'),
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(e.capacitacion.tema, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                        const SizedBox(height: 4),
                        Text(
                          '${e.capacitacion.nombreCapacitador} · ${fechaCap(e.capacitacion.fecha)} · responde hasta el ${fechaCap(e.situacion.fin)}',
                          style: TextStyle(color: c.suave, fontSize: 13),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'La nota es ${e.pesoReaccion} % reacción + ${e.pesoConocimiento} % conocimiento, sobre 5.',
                          style: TextStyle(color: c.suave, fontSize: 12.5),
                        ),
                      ],
                    ),
                  ),
                ),
                const TituloGrupo('1. ¿Qué te pareció?'),
                for (var i = 0; i < e.criterios.length; i++) _criterio(e, i, c),
                const TituloGrupo('2. Conocimiento'),
                for (final p in e.preguntas) _pregunta(p, c),
                const TituloGrupo('3. Implementación'),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: TextField(
                      key: const Key('cap-implementacion'),
                      controller: _implementacion,
                      minLines: 3,
                      maxLines: 6,
                      textCapitalization: TextCapitalization.sentences,
                      decoration: const InputDecoration(
                        labelText: '¿Cómo vas a aplicar lo aprendido en tu trabajo?',
                        alignLabelWithHint: true,
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                BotonDegradado(
                  key: const Key('cap-enviar-evaluacion'),
                  texto: 'Enviar evaluación',
                  icono: Icons.send_rounded,
                  cargando: _enviando,
                  alPulsar: () => _enviar(e),
                ),
              ],
            ),
    );
  }

  Widget _criterio(Evaluacion e, int i, Colores c) => Card(
    child: Padding(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(e.criterios[i].texto, style: const TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final v in e.escala)
                ChoiceChip(
                  key: Key('cap-reaccion-$i-${v.valor}'),
                  label: Text(v.valor),
                  tooltip: v.texto,
                  selected: _reaccion[i] == int.parse(v.valor),
                  onSelected: (_) => setState(() => _reaccion[i] = int.parse(v.valor)),
                ),
            ],
          ),
          if (_reaccion[i] != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                e.escala.firstWhere((x) => x.valor == '${_reaccion[i]}').texto,
                style: TextStyle(fontSize: 12, color: c.suave),
              ),
            ),
        ],
      ),
    ),
  );

  Widget _pregunta(PreguntaExamen p, Colores c) {
    final corta = p.tipo == 'corta';
    if (corta) _cortas.putIfAbsent(p.id, TextEditingController.new);
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${p.orden}. ${p.texto}', style: const TextStyle(fontWeight: FontWeight.w700)),
            const SizedBox(height: 6),
            if (corta)
              TextField(
                key: Key('cap-corta-${p.id}'),
                controller: _cortas[p.id],
                decoration: const InputDecoration(hintText: 'Tu respuesta'),
                onChanged: (_) => setState(() {}),
              )
            else
              RadioGroup<String>(
                groupValue: _respuestas[p.id],
                onChanged: (v) => setState(() => _respuestas[p.id] = v!),
                child: Column(
                  children: [
                    for (final o in p.opciones)
                      RadioListTile<String>(
                        key: Key('cap-opcion-${o.id}'),
                        contentPadding: EdgeInsets.zero,
                        dense: true,
                        value: '${o.id}',
                        title: Text(o.texto),
                      ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _terminado(Colores c) {
    final r = _resultado!;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            IconoTonal(r.eficaz ? Icons.verified_rounded : Icons.info_rounded, tamano: 72, color: r.eficaz ? c.ok : c.alerta),
            const SizedBox(height: 16),
            const Text('Evaluación enviada. ¡Gracias!', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
            const SizedBox(height: 8),
            Text(
              '${r.eficaz ? 'Eficaz' : 'No eficaz'} · nota ${nota(r.nota)} de 5 · ${r.aciertos} de 10 aciertos',
              key: const Key('cap-nota'),
              textAlign: TextAlign.center,
              style: TextStyle(color: c.suave),
            ),
            const SizedBox(height: 20),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Volver')),
          ],
        ),
      ),
    );
  }
}
