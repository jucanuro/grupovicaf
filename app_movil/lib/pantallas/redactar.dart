import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/destinatarios.dart';

/// Correo nuevo (v1.1). Es un borrador en el servidor: se guarda solo y, si sales, queda en
/// Borradores para terminarlo en la web o aquí. La firma de la cuenta se agrega al enviar.
class PantallaRedactar extends StatefulWidget {
  const PantallaRedactar({super.key, required this.cuentas, required this.cuenta});
  final List<Cuenta> cuentas;
  final Cuenta cuenta;

  @override
  State<PantallaRedactar> createState() => _PantallaRedactarState();
}

class _PantallaRedactarState extends State<PantallaRedactar> {
  late Cuenta _cuenta;
  Borrador? _b;
  final _para = <String>[], _cc = <String>[];
  final _asunto = TextEditingController();
  final _texto = TextEditingController();
  final _kPara = GlobalKey<State<CampoDestinatarios>>();
  final _kCc = GlobalKey<State<CampoDestinatarios>>();
  bool _verCc = false, _enviando = false, _subiendo = false;
  Map<String, List<String>> _errores = {};
  String? _error;
  Timer? _autoguardado;

  @override
  void initState() {
    super.initState();
    _cuenta = widget.cuentas.where((c) => c.slug == widget.cuenta.slug).firstOrNull ??
        (widget.cuentas.isNotEmpty ? widget.cuentas.first : widget.cuenta);
    _asunto.addListener(_programarGuardado);
    _texto.addListener(_programarGuardado);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_b == null && _error == null) _crear();
  }

  @override
  void dispose() {
    _autoguardado?.cancel();
    super.dispose();
  }

  Future<void> _crear() async {
    try {
      final b = await context.correo.crearBorrador(_cuenta.slug);
      if (mounted) setState(() => _b = b);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  bool get _vacio => _para.isEmpty && _cc.isEmpty && _asunto.text.trim().isEmpty && _texto.text.trim().isEmpty &&
      (_b?.adjuntos.isEmpty ?? true);

  void _programarGuardado() {
    _autoguardado?.cancel();
    _autoguardado = Timer(const Duration(seconds: 3), _guardar);
  }

  Future<void> _guardar() async {
    final b = _b;
    if (b == null) return;
    _autoguardado?.cancel();
    final nuevo = await context.correo
        .guardarBorrador(b.id, para: _para, cc: _cc, cco: const [], asunto: _asunto.text, texto: _texto.text);
    if (mounted) setState(() => _b = nuevo);
  }

  Future<void> _cambiarCuenta(Cuenta c) async {
    if (c.slug == _cuenta.slug) return;
    final anterior = _b;
    final correo = context.correo;
    setState(() {
      _cuenta = c;
      _b = null;
    });
    try {
      final b = await correo.crearBorrador(c.slug);
      if (anterior != null) {
        // Los adjuntos ya subidos no se pasan de cuenta: se avisa si había.
        if (anterior.adjuntos.isNotEmpty && mounted) avisar(context, 'Vuelve a adjuntar los archivos.');
        await correo.descartarBorrador(anterior.id);
      }
      if (mounted) setState(() => _b = b);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _adjuntar() async {
    final b = _b;
    if (b == null) return;
    final correo = context.correo;
    final archivos = await FilePicker.pickFiles();
    if (archivos.isEmpty || !mounted) return;
    setState(() => _subiendo = true);
    try {
      var actual = b;
      for (final f in archivos) {
        final bytes = await f.readAsBytes();
        if (actual.totalAdjuntos + bytes.length > actual.maxAdjuntos) {
          if (mounted) avisar(context, '«${f.name}» no entra: el límite es ${tamano(actual.maxAdjuntos)} por correo.', error: true);
          continue;
        }
        actual = await correo.subirAdjunto(b.id, f.name, bytes);
        if (mounted) setState(() => _b = actual);
      }
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _subiendo = false);
    }
  }

  Future<void> _quitarAdjunto(Adjunto a) async {
    try {
      final b = await context.correo.quitarAdjunto(_b!.id, a.id);
      if (mounted) setState(() => _b = b);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _enviar() async {
    _kPara.confirmar();
    _kCc.confirmar();
    if (_para.isEmpty && _cc.isEmpty) {
      setState(() => _errores = {'para': ['Agrega al menos un destinatario.']});
      return;
    }
    if (_asunto.text.trim().isEmpty) {
      final seguir = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('¿Enviar sin asunto?'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Escribir asunto')),
            TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Enviar')),
          ],
        ),
      );
      if (seguir != true) return;
    }
    setState(() {
      _enviando = true;
      _errores = {};
    });
    try {
      await _guardar();
      if (!mounted) return;
      await context.correo.enviarBorrador(_b!.id);
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => _errores = e.campos);
      if (e.campos.isEmpty || e.campos.containsKey('adjuntos')) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
    }
  }

  Future<void> _salir() async {
    final b = _b;
    final nav = Navigator.of(context);
    final correo = context.correo;
    if (b == null) {
      nav.pop(false);
      return;
    }
    if (_vacio) {
      unawaited(correo.descartarBorrador(b.id).catchError((_) {}));
      nav.pop(false);
      return;
    }
    final r = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('¿Guardar el borrador?'),
        content: const Text('Queda en Borradores de esta cuenta.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, 'descartar'), child: const Text('Descartar')),
          TextButton(onPressed: () => Navigator.pop(ctx, 'guardar'), child: const Text('Guardar')),
        ],
      ),
    );
    if (r == null) return;
    try {
      if (r == 'guardar') {
        await _guardar();
      } else {
        await correo.descartarBorrador(b.id);
      }
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      return;
    }
    nav.pop(false);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final b = _b;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (hecho, _) {
        if (!hecho) _salir();
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Nuevo correo'),
          actions: [
            IconButton(
              tooltip: 'Adjuntar',
              onPressed: b == null || _subiendo ? null : _adjuntar,
              icon: _subiendo
                  ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.attach_file),
            ),
            IconButton(
              tooltip: 'Enviar',
              onPressed: b == null || _enviando ? null : _enviar,
              icon: Icon(Icons.send, color: b == null ? null : c.acento),
            ),
          ],
        ),
        body: _error != null
            ? Vacio(icono: Icons.error_outline, titulo: _error!, accion: 'Reintentar', alPulsar: () {
                setState(() => _error = null);
                _crear();
              })
            : ListView(padding: const EdgeInsets.symmetric(horizontal: 16), children: [
                Row(children: [
                  SizedBox(width: 44, child: Text('De', style: TextStyle(color: c.suave))),
                  Expanded(
                    child: widget.cuentas.length > 1
                        ? DropdownButton<String>(
                            value: _cuenta.slug,
                            isExpanded: true,
                            underline: const SizedBox(),
                            items: [
                              for (final k in widget.cuentas)
                                DropdownMenuItem(value: k.slug, child: Text(k.direccion, overflow: TextOverflow.ellipsis)),
                            ],
                            onChanged: (s) => _cambiarCuenta(widget.cuentas.firstWhere((k) => k.slug == s)),
                          )
                        : Padding(
                            padding: const EdgeInsets.symmetric(vertical: 14),
                            child: Text(_cuenta.direccion),
                          ),
                  ),
                  if (!_verCc)
                    TextButton(onPressed: () => setState(() => _verCc = true), child: const Text('CC')),
                ]),
                Divider(height: 1, color: c.borde),
                CampoDestinatarios(
                  key: _kPara,
                  etiqueta: 'Para',
                  correos: _para,
                  error: _errores['para']?.join(' '),
                  alCambiar: _programarGuardado,
                ),
                if (_verCc)
                  CampoDestinatarios(
                    key: _kCc,
                    etiqueta: 'CC',
                    correos: _cc,
                    error: _errores['cc']?.join(' '),
                    alCambiar: _programarGuardado,
                  ),
                Divider(height: 1, color: c.borde),
                TextField(
                  controller: _asunto,
                  textCapitalization: TextCapitalization.sentences,
                  decoration: InputDecoration(
                    border: InputBorder.none,
                    hintText: 'Asunto',
                    errorText: _errores['asunto']?.join(' '),
                  ),
                ),
                Divider(height: 1, color: c.borde),
                TextField(
                  controller: _texto,
                  minLines: 10,
                  maxLines: null,
                  keyboardType: TextInputType.multiline,
                  textCapitalization: TextCapitalization.sentences,
                  decoration: const InputDecoration(border: InputBorder.none, hintText: 'Escribe tu mensaje'),
                ),
                if (b != null && b.adjuntos.isNotEmpty)
                  Wrap(spacing: 8, runSpacing: 8, children: [
                    for (final a in b.adjuntos)
                      InputChip(
                        avatar: const Icon(Icons.attach_file, size: 16),
                        label: Text('${a.nombre} · ${tamano(a.tamano)}'),
                        onDeleted: () => _quitarAdjunto(a),
                      ),
                  ]),
                if (b != null && b.firmaHtml.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                    child: Text('Se agrega la firma de ${_cuenta.direccion} al enviar.',
                        style: TextStyle(fontSize: 12.5, color: c.suave)),
                  ),
              ]),
      ),
    );
  }
}
