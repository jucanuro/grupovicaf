import 'package:material_ui/material_ui.dart';

import '../../api/cliente.dart';
import '../../modelos/capacitaciones.dart';
import '../../servicios.dart';
import '../../tema.dart';
import '../../widgets/comunes.dart';
import 'comun.dart';

/// Editor de las 10 preguntas con su clave (`_preguntas_editor.html`, compartido como en la web):
/// - capacitador ([admin] = false): «Guardar borrador» y «Entregar a RR. HH.» (exige las 10 completas);
/// - RR. HH.: «Guardar borrador» y «Publicar» (con la confirmación de la web si ya hay respuestas o el plazo venció).
class PantallaEditorExamen extends StatefulWidget {
  const PantallaEditorExamen({super.key, required this.capId, required this.admin});
  final int capId;
  final bool admin;

  @override
  State<PantallaEditorExamen> createState() => _PantallaEditorExamenState();
}

class _PantallaEditorExamenState extends State<PantallaEditorExamen> {
  EditorExamen? _ed;
  List<PreguntaEditor> _preguntas = [];
  ApiError? _error;
  bool _guardando = false;
  bool _cambios = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_ed == null && _error == null) _cargar();
  }

  Future<void> _cargar() async {
    final api = context.capacitaciones;
    try {
      final ed = widget.admin ? await api.examenAdmin(widget.capId) : await api.examenCapacitador(widget.capId);
      if (mounted) {
        setState(() {
          _ed = ed;
          _preguntas = ed.preguntas;
          _cambios = false;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _guardar(String accion, {bool confirmar = false}) async {
    final api = context.capacitaciones;
    if ((accion == 'entregar' || accion == 'publicar') && _preguntas.any((p) => !p.completa)) {
      final n = _preguntas.indexWhere((p) => !p.completa) + 1;
      avisar(context, 'Completa la pregunta $n con su respuesta correcta.', error: true);
      return;
    }
    setState(() => _guardando = true);
    try {
      final texto = widget.admin
          ? await api.guardarExamenAdmin(widget.capId, accion, _preguntas, confirmar: confirmar)
          : await api.guardarExamenCapacitador(widget.capId, accion, _preguntas);
      if (!mounted) return;
      avisar(context, texto);
      if (accion == 'borrador' || accion == 'guardar') {
        setState(() => _cambios = false);
      } else {
        Navigator.pop(context, true);
      }
    } on ApiError catch (e) {
      if (!mounted) return;
      if (e.status == 409 && widget.admin && !confirmar) {
        final ok = await this.confirmar(e.mensaje);
        if (ok && mounted) {
          setState(() => _guardando = false);
          return _guardar(accion, confirmar: true);
        }
      } else {
        avisar(context, e.mensaje, error: true);
      }
    } finally {
      if (mounted) setState(() => _guardando = false);
    }
  }

  Future<bool> confirmar(String texto) => showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('¿Publicar de todos modos?'),
      content: Text(texto),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancelar')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Publicar')),
      ],
    ),
  ).then((v) => v ?? false);

  @override
  Widget build(BuildContext context) {
    final ed = _ed;
    final c = context.col;
    final bloqueado = ed != null && !widget.admin && ed.publicado;
    final completas = _preguntas.where((p) => p.completa).length;
    return PopScope(
      canPop: !_cambios,
      onPopInvokedWithResult: (salio, _) async {
        if (salio) return;
        final ok = await confirmar0(context);
        if (ok && context.mounted) {
          setState(() => _cambios = false);
          Navigator.pop(context);
        }
      },
      child: Scaffold(
        appBar: AppBar(title: Text(widget.admin ? 'Examen' : 'Examen en línea')),
        body: _error != null
            ? Vacio(icono: Icons.lock_rounded, titulo: _error!.mensaje)
            : ed == null
            ? const EsqueletoBandeja(filas: 6)
            : ListView(
                key: const Key('cap-editor-examen'),
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
                children: [
                  Text(ed.capacitacion.tema, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 4),
                  Text(
                    bloqueado
                        ? 'RR. HH. ya publicó el examen. Si hace falta cambiarlo, pídeselo a RR. HH.'
                        : widget.admin
                        ? [
                            if (ed.vigente != null) 'Publicado: versión ${ed.vigente!['version']}',
                            if (ed.borrador != null) 'Borrador: versión ${ed.borrador!['version']}',
                            if (ed.armadoPorCapacitador) 'Armado por el capacitador',
                            if (ed.respondido) 'Ya tiene respuestas: publicar crea una versión nueva',
                          ].join(' · ')
                        : 'Escribe 10 preguntas y marca la respuesta correcta. RR. HH. lo revisa y lo publica; el sistema califica solo.',
                    style: TextStyle(color: bloqueado ? c.error : c.suave, fontSize: 13),
                  ),
                  if (ed.archivos.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    for (final a in ed.archivos)
                      Card(
                        child: ListTile(
                          leading: const Icon(Icons.attach_file_rounded),
                          title: Text(a.nombre),
                          subtitle: const Text('Examen entregado en archivo'),
                          trailing: const Icon(Icons.open_in_new_rounded),
                          onTap: () => abrirEnNavegador(context, '/evidencias/${a.id}/?ver=1'),
                        ),
                      ),
                  ],
                  const SizedBox(height: 8),
                  LinearProgressIndicator(value: _preguntas.isEmpty ? 0 : completas / _preguntas.length),
                  Padding(
                    padding: const EdgeInsets.only(top: 4, bottom: 4),
                    child: Text('$completas de ${_preguntas.length} completas', style: TextStyle(fontSize: 12, color: c.suave)),
                  ),
                  for (var i = 0; i < _preguntas.length; i++)
                    _EditorPregunta(
                      key: ValueKey('pregunta-$i'),
                      n: i + 1,
                      p: _preguntas[i],
                      tipos: ed.tipos,
                      soloLectura: bloqueado,
                      alCambiar: () => setState(() => _cambios = true),
                    ),
                  const SizedBox(height: 16),
                  if (!bloqueado) ...[
                    OutlinedButton.icon(
                      key: const Key('cap-guardar-borrador'),
                      onPressed: _guardando ? null : () => _guardar(widget.admin ? 'guardar' : 'borrador'),
                      icon: const Icon(Icons.save_rounded),
                      label: const Text('Guardar borrador'),
                    ),
                    const SizedBox(height: 10),
                    BotonDegradado(
                      key: const Key('cap-entregar-examen'),
                      texto: widget.admin ? 'Publicar para el personal' : 'Entregar a RR. HH.',
                      icono: widget.admin ? Icons.publish_rounded : Icons.send_rounded,
                      cargando: _guardando,
                      alPulsar: (widget.admin ? ed.puedePublicar : ed.puedeEntregar)
                          ? () => _guardar(widget.admin ? 'publicar' : 'entregar')
                          : null,
                    ),
                    if (!(widget.admin ? ed.puedePublicar : ed.puedeEntregar))
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Text(
                          'Podrás ${widget.admin ? 'publicar' : 'entregar'} después de registrar la ejecución. Guarda el borrador por ahora.',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 12.5, color: c.suave),
                        ),
                      ),
                  ],
                ],
              ),
      ),
    );
  }
}

Future<bool> confirmar0(BuildContext context) =>
    confirmar(context, '¿Salir sin guardar?', texto: 'Perderás los cambios que no guardaste.', si: 'Salir', peligro: true);

class _EditorPregunta extends StatefulWidget {
  const _EditorPregunta({
    super.key,
    required this.n,
    required this.p,
    required this.tipos,
    required this.soloLectura,
    required this.alCambiar,
  });
  final int n;
  final PreguntaEditor p;
  final List<Eleccion> tipos;
  final bool soloLectura;
  final VoidCallback alCambiar;

  @override
  State<_EditorPregunta> createState() => _EditorPreguntaState();
}

class _EditorPreguntaState extends State<_EditorPregunta> {
  late final _texto = TextEditingController(text: widget.p.texto);
  late final _corta = TextEditingController(text: widget.p.respuestaCorta);
  late final List<TextEditingController> _opciones = [for (final o in widget.p.opciones) TextEditingController(text: o)];

  @override
  void dispose() {
    _texto.dispose();
    _corta.dispose();
    for (final o in _opciones) {
      o.dispose();
    }
    super.dispose();
  }

  void _cambio(VoidCallback f) {
    setState(f);
    widget.alCambiar();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.p;
    final c = context.col;
    final ro = widget.soloLectura;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Text('Pregunta ${widget.n}', style: const TextStyle(fontWeight: FontWeight.w800)),
                const SizedBox(width: 8),
                if (p.completa) Icon(Icons.check_circle_rounded, size: 18, color: c.ok),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButton<String>(
                    key: Key('cap-tipo-${widget.n}'),
                    value: p.tipo,
                    isExpanded: true,
                    alignment: AlignmentDirectional.centerEnd,
                    underline: const SizedBox.shrink(),
                    items: [
                      for (final t in widget.tipos)
                        DropdownMenuItem(
                          value: t.valor,
                          alignment: AlignmentDirectional.centerEnd,
                          child: Text(t.texto, overflow: TextOverflow.ellipsis),
                        ),
                    ],
                    onChanged: ro
                        ? null
                        : (v) => _cambio(() {
                            p.tipo = v!;
                            p.correcta = '';
                          }),
                  ),
                ),
              ],
            ),
            TextField(
              key: Key('cap-texto-${widget.n}'),
              controller: _texto,
              readOnly: ro,
              minLines: 1,
              maxLines: 4,
              textCapitalization: TextCapitalization.sentences,
              decoration: const InputDecoration(hintText: 'Escribe la pregunta'),
              onChanged: (v) => _cambio(() => p.texto = v),
            ),
            const SizedBox(height: 8),
            if (p.tipo == 'corta')
              TextField(
                key: Key('cap-clave-corta-${widget.n}'),
                controller: _corta,
                readOnly: ro,
                decoration: const InputDecoration(
                  labelText: 'Respuesta correcta',
                  helperText: 'Se compara sin mayúsculas ni tildes.',
                ),
                onChanged: (v) => _cambio(() => p.respuestaCorta = v),
              )
            else if (p.tipo == 'vf')
              RadioGroup<String>(
                groupValue: p.correcta.isEmpty ? null : p.correcta,
                onChanged: (v) {
                  if (!ro) _cambio(() => p.correcta = v!);
                },
                child: Row(
                  children: [
                    for (final t in ['Verdadero', 'Falso'])
                      Expanded(
                        child: RadioListTile<String>(
                          key: Key('cap-vf-${widget.n}-$t'),
                          contentPadding: EdgeInsets.zero,
                          dense: true,
                          value: t,
                          title: Text(t),
                        ),
                      ),
                  ],
                ),
              )
            else ...[
              Text('Marca la correcta', style: TextStyle(fontSize: 12, color: c.suave)),
              RadioGroup<String>(
                groupValue: p.correcta.isEmpty ? null : p.correcta,
                onChanged: (v) {
                  if (!ro) _cambio(() => p.correcta = v!);
                },
                child: Column(
                  children: [
                    for (var j = 0; j < _opciones.length; j++)
                      Row(
                        children: [
                          Radio<String>(key: Key('cap-correcta-${widget.n}-${j + 1}'), value: '${j + 1}'),
                          Expanded(
                            child: TextField(
                              key: Key('cap-opcion-${widget.n}-${j + 1}'),
                              controller: _opciones[j],
                              readOnly: ro,
                              decoration: InputDecoration(hintText: 'Opción ${j + 1}', isDense: true),
                              onChanged: (v) => _cambio(() => p.opciones[j] = v),
                            ),
                          ),
                          if (!ro && _opciones.length > 2)
                            IconButton(
                              tooltip: 'Quitar opción',
                              icon: const Icon(Icons.remove_circle_outline_rounded),
                              onPressed: () => _cambio(() {
                                _opciones.removeAt(j).dispose();
                                p.opciones.removeAt(j);
                                final k = int.tryParse(p.correcta) ?? 0;
                                if (k == j + 1) {
                                  p.correcta = '';
                                } else if (k > j + 1) {
                                  p.correcta = '${k - 1}';
                                }
                              }),
                            ),
                        ],
                      ),
                  ],
                ),
              ),
              if (!ro && _opciones.length < 6)
                TextButton.icon(
                  onPressed: () => _cambio(() {
                    _opciones.add(TextEditingController());
                    p.opciones.add('');
                  }),
                  icon: const Icon(Icons.add_rounded),
                  label: const Text('Opción'),
                ),
            ],
          ],
        ),
      ),
    );
  }
}
