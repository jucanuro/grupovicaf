import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/destinatarios.dart';

/// Responder, responder a todos o reenviar (HU-APP-05). El servidor pone la firma de la
/// cuenta y la cita del original, igual que la web; aquí solo se escribe el texto.
class PantallaResponder extends StatefulWidget {
  const PantallaResponder({super.key, required this.hilo, required this.original, required this.modo});
  final Hilo hilo;
  final Mensaje original;
  final String modo;

  @override
  State<PantallaResponder> createState() => _PantallaResponderState();
}

class _PantallaResponderState extends State<PantallaResponder> {
  final _texto = TextEditingController();
  final _kPara = GlobalKey<State<CampoDestinatarios>>();
  final _kCc = GlobalKey<State<CampoDestinatarios>>();
  late final List<String> _para, _cc;

  /// La misma clave en cada reintento: si la red falla después de enviar, no sale dos veces.
  final _clave = const Uuid().v4();
  bool _enviando = false, _editado = false;
  Map<String, List<String>> _errores = {};

  bool get _reenviar => widget.modo == 'reenviar';

  @override
  void initState() {
    super.initState();
    // Lo mismo que sugiere el servidor (correo/respuestas.py: datos_respuesta); si no se
    // edita, la app no manda destinatarios y el servidor decide.
    final o = widget.original;
    final propia = widget.hilo.cuentaDireccion.toLowerCase();
    bool ajena(Persona p) => p.correo.toLowerCase() != propia;
    if (_reenviar) {
      _para = [];
      _cc = [];
    } else {
      _para = ajena(o.de) ? [o.de.correo] : o.para.where(ajena).map((p) => p.correo).toList();
      _cc = [];
      if (widget.modo == 'responder_todos') {
        _para.addAll(o.para.where(ajena).map((p) => p.correo).where((c) => !_para.contains(c)));
        _cc.addAll(o.cc.where(ajena).map((p) => p.correo));
      }
    }
  }

  String get _titulo => switch (widget.modo) {
        'responder_todos' => 'Responder a todos',
        'reenviar' => 'Reenviar',
        _ => 'Responder',
      };

  Future<void> _enviar() async {
    _kPara.confirmar();
    _kCc.confirmar();
    if (_texto.text.trim().isEmpty && !_reenviar) {
      setState(() => _errores = {'texto': ['Escribe la respuesta.']});
      return;
    }
    if (_para.isEmpty) {
      setState(() => _errores = {'para': [_reenviar ? 'Indica a quién reenviar.' : 'Agrega al menos un destinatario.']});
      return;
    }
    setState(() {
      _enviando = true;
      _errores = {};
    });
    try {
      await context.correo.responder(
        widget.hilo.id,
        modo: widget.modo,
        texto: _texto.text,
        clave: _clave,
        mensajeId: widget.original.id,
        para: _reenviar || _editado ? _para : null,
        cc: _reenviar || _editado ? _cc : null,
      );
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => _errores = e.campos);
      if (e.campos.isEmpty) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
    }
  }

  Future<bool> _salir() async {
    if (_texto.text.trim().isEmpty) return true;
    final r = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('¿Descartar la respuesta?'),
        content: const Text('Lo que escribiste se perderá.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Seguir escribiendo')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Descartar')),
        ],
      ),
    );
    return r ?? false;
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final o = widget.original;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (hecho, _) async {
        if (hecho) return;
        if (await _salir() && context.mounted) Navigator.pop(context);
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(_titulo),
          actions: [
            IconButton(
              tooltip: 'Enviar',
              onPressed: _enviando ? null : _enviar,
              icon: _enviando
                  ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : Icon(Icons.send, color: c.acento),
            ),
          ],
        ),
        body: ListView(padding: const EdgeInsets.symmetric(horizontal: 16), children: [
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Text('Desde ${widget.hilo.cuentaDireccion}', style: TextStyle(fontSize: 12.5, color: c.suave)),
          ),
          CampoDestinatarios(
            key: _kPara,
            etiqueta: 'Para',
            correos: _para,
            error: _errores['para']?.join(' '),
            alCambiar: () => _editado = true,
          ),
          CampoDestinatarios(
            key: _kCc,
            etiqueta: 'CC',
            correos: _cc,
            error: _errores['cc']?.join(' '),
            alCambiar: () => _editado = true,
          ),
          Divider(color: c.borde),
          TextField(
            controller: _texto,
            autofocus: !_reenviar,
            minLines: 8,
            maxLines: null,
            keyboardType: TextInputType.multiline,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              border: InputBorder.none,
              hintText: _reenviar ? 'Agrega un comentario (opcional)' : 'Escribe tu respuesta',
              errorText: _errores['texto']?.join(' '),
            ),
          ),
          if (_errores['adjuntos'] != null)
            Text(_errores['adjuntos']!.join(' '), style: TextStyle(color: c.error)),
          Container(
            margin: const EdgeInsets.symmetric(vertical: 12),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(border: Border(left: BorderSide(color: c.borde, width: 3))),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Se agregan la firma de la cuenta y el mensaje de ${o.de.visible}'
                  '${_reenviar && o.adjuntos.isNotEmpty ? ' con sus ${o.adjuntos.length} adjunto(s)' : ''}.',
                  style: TextStyle(fontSize: 12.5, color: c.suave)),
              const SizedBox(height: 6),
              Text(o.cuerpoTexto.trim(), maxLines: 4, overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 13, color: c.suave)),
            ]),
          ),
        ]),
      ),
    );
  }
}
