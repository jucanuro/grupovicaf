import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../api/correo_api.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/cuerpo_html.dart';
import '../widgets/destinatarios.dart';

/// Aviso tras enviar con «Deshacer» durante `segundos` (HU-LIMS-62, como la web): el envío espera en el
/// servidor; si se pulsa a tiempo, el mensaje vuelve a Borradores y se reabre aquí con todo lo escrito
/// y los adjuntos. Usa el navegador y los avisos de la app (la pantalla de redactar ya se cerró).
void avisarEnviado(
  ScaffoldMessengerState avisos,
  NavigatorState nav,
  CorreoApi correo,
  int id,
  int segundos,
  Color colorError,
) {
  avisos.hideCurrentSnackBar();
  if (segundos <= 0) {
    avisos.showSnackBar(
      const SnackBar(
        content: Text('Enviando… queda en la Bandeja de salida hasta que salga.'),
        behavior: SnackBarBehavior.floating,
      ),
    );
    return;
  }
  avisos.showSnackBar(
    SnackBar(
      content: const Text('Mensaje enviado.'),
      behavior: SnackBarBehavior.floating,
      duration: Duration(seconds: segundos),
      persist: false,
      action: SnackBarAction(
        label: 'Deshacer',
        onPressed: () async {
          try {
            final b = await correo.deshacerEnvio(id);
            avisos.showSnackBar(
              const SnackBar(content: Text('Envío deshecho. Volvió a Borradores.'), behavior: SnackBarBehavior.floating),
            );
            unawaited(nav.push(MaterialPageRoute<bool>(builder: (_) => PantallaRedactar(borradorId: b.id))));
          } on ApiError catch (e) {
            avisos.showSnackBar(
              SnackBar(content: Text(e.mensaje), backgroundColor: colorError, behavior: SnackBarBehavior.floating),
            );
          }
        },
      ),
    ),
  );
}

/// Redactar, responder, reenviar o seguir un borrador: siempre es un borrador en el servidor
/// (se guarda solo y queda en Borradores si sales). El servidor pone destinatarios, asunto, firma y
/// cita igual que la web. Devuelve true si se envió.
class PantallaRedactar extends StatefulWidget {
  const PantallaRedactar({
    super.key,
    this.cuentas = const [],
    this.cuenta,
    this.borradorId,
    this.responderA,
    this.modo = 'responder',
    this.plantilla,
  });

  /// Correo nuevo: cuentas desde las que se puede enviar y la elegida.
  final List<Cuenta> cuentas;
  final Cuenta? cuenta;

  /// Seguir un borrador que ya existe.
  final int? borradorId;

  /// Responder o reenviar ese mensaje (`modo`: responder, responder_todos, reenviar), con plantilla opcional.
  final int? responderA;
  final String modo;
  final int? plantilla;

  @override
  State<PantallaRedactar> createState() => _PantallaRedactarState();
}

class _PantallaRedactarState extends State<PantallaRedactar> {
  Cuenta? _cuenta;
  Borrador? _b;
  final _para = <String>[], _cc = <String>[], _cco = <String>[];
  final _asunto = TextEditingController();
  final _texto = TextEditingController();
  final _kPara = GlobalKey<State<CampoDestinatarios>>();
  final _kCc = GlobalKey<State<CampoDestinatarios>>();
  final _kCco = GlobalKey<State<CampoDestinatarios>>();
  bool _verCc = false, _enviando = false, _subiendo = false, _verOriginal = false;
  Map<String, List<String>> _errores = {};
  String? _error;
  Timer? _autoguardado;
  List<Firma>? _firmas;
  String _firmaNombre = '';

  bool get _nuevo => widget.borradorId == null && widget.responderA == null;

  @override
  void initState() {
    super.initState();
    if (widget.cuenta != null) {
      _cuenta =
          widget.cuentas.where((c) => c.slug == widget.cuenta!.slug).firstOrNull ??
          (widget.cuentas.isNotEmpty ? widget.cuentas.first : widget.cuenta);
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_b == null && _error == null) _crear();
  }

  @override
  void dispose() {
    _autoguardado?.cancel();
    _asunto.dispose();
    _texto.dispose();
    super.dispose();
  }

  Future<void> _crear() async {
    final correo = context.correo;
    try {
      final Borrador b;
      if (widget.borradorId != null) {
        b = await correo.borrador(widget.borradorId!);
      } else if (widget.responderA != null) {
        b = await correo.borradorRespuesta(widget.responderA!, widget.modo, plantilla: widget.plantilla);
      } else {
        b = await correo.crearBorrador(_cuenta!.slug);
      }
      if (mounted) _poner(b);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.mensaje);
    }
  }

  /// Llena el formulario con lo que mandó el servidor (destinatarios sugeridos, asunto, texto).
  void _poner(Borrador b) {
    _asunto.removeListener(_programarGuardado);
    _texto.removeListener(_programarGuardado);
    setState(() {
      _b = b;
      _para
        ..clear()
        ..addAll(b.para.map((p) => p.correo));
      _cc
        ..clear()
        ..addAll(b.cc.map((p) => p.correo));
      _cco
        ..clear()
        ..addAll(b.cco.map((p) => p.correo));
      _verCc = _cc.isNotEmpty || _cco.isNotEmpty;
      _asunto.text = b.asunto;
      _texto.text = b.cuerpoTexto;
    });
    _asunto.addListener(_programarGuardado);
    _texto.addListener(_programarGuardado);
  }

  bool get _vacio =>
      _para.isEmpty &&
      _cc.isEmpty &&
      _cco.isEmpty &&
      _asunto.text.trim().isEmpty &&
      _texto.text.trim().isEmpty &&
      (_b?.adjuntos.isEmpty ?? true);

  void _programarGuardado() {
    _autoguardado?.cancel();
    _autoguardado = Timer(const Duration(seconds: 3), () => _guardar().catchError((_) {}));
  }

  Future<void> _guardar({int? firma}) async {
    final b = _b;
    if (b == null) return;
    _autoguardado?.cancel();
    final nuevo = await context.correo.guardarBorrador(
      b.id,
      para: _para,
      cc: _cc,
      cco: _cco,
      asunto: _asunto.text,
      texto: _texto.text,
      firma: firma,
    );
    if (mounted) setState(() => _b = nuevo);
  }

  Future<void> _cambiarCuenta(Cuenta c) async {
    if (c.slug == _cuenta?.slug) return;
    final anterior = _b;
    final correo = context.correo;
    setState(() {
      _cuenta = c;
      _b = null;
    });
    try {
      final b = await correo.crearBorrador(c.slug);
      if (anterior != null) {
        if (anterior.adjuntos.isNotEmpty && mounted) avisar(context, 'Vuelve a adjuntar los archivos.');
        await correo.descartarBorrador(anterior.id);
      }
      if (!mounted) return;
      setState(() => _b = b);
      _programarGuardado();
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
          if (mounted) {
            avisar(context, '«${f.name}» no entra: el límite es ${tamano(actual.maxAdjuntos)} por correo.', error: true);
          }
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

  // ------------------------------------------------------------ firma, plantilla y cotización

  Future<void> _firma() async {
    final correo = context.correo;
    try {
      _firmas ??= await correo.firmas();
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    final c = context.col;
    final cuenta = _b?.cuenta;
    final v = await elegirOpcion<int>(
      context,
      titulo: 'Firma',
      opciones: [
        for (final f in _firmas!.where((f) => f.cuenta == null || f.cuenta == cuenta))
          Opcion(f.id, f.nombre, Icons.draw_rounded, detalle: f.cuenta == null ? 'Personal' : 'De la cuenta'),
        Opcion(0, 'Sin firma', Icons.block_rounded, color: c.suave),
      ],
    );
    if (v == null) return;
    try {
      await _guardar(firma: v);
      if (mounted) setState(() => _firmaNombre = v == 0 ? 'Sin firma' : _firmas!.firstWhere((f) => f.id == v).nombre);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _plantilla() async {
    final correo = context.correo;
    List<Plantilla> lista;
    try {
      lista = await correo.plantillas(hilo: _b?.original?.hiloId);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      return;
    }
    if (!mounted) return;
    if (lista.isEmpty) {
      avisar(context, 'No hay plantillas. Se crean en el correo web.');
      return;
    }
    final v = await elegirOpcion<int>(
      context,
      titulo: 'Insertar plantilla',
      opciones: [
        for (final p in lista)
          Opcion(
            p.id,
            p.nombre,
            Icons.text_snippet_rounded,
            detalle: p.texto.replaceAll(RegExp(r'\s+'), ' ').trim().characters.take(80).toString(),
          ),
      ],
    );
    if (v == null) return;
    final p = lista.firstWhere((x) => x.id == v);
    setState(() {
      if (_asunto.text.trim().isEmpty && p.asunto.isNotEmpty) _asunto.text = p.asunto;
      _texto.text = _texto.text.trim().isEmpty ? p.texto : '${p.texto}\n\n${_texto.text}';
    });
  }

  Future<void> _cotizacion() async {
    final b = _b;
    if (b == null) return;
    final correo = context.correo;
    final elegida = await showModalBottomSheet<CotizacionCorta>(
      context: context,
      isScrollControlled: true,
      builder: (_) => const _BuscarCotizacion(),
    );
    if (elegida == null || !mounted) return;
    setState(() => _subiendo = true);
    try {
      await correo.adjuntarCotizacion(b.id, elegida.id);
      final nuevo = await correo.borrador(b.id);
      if (!mounted) return;
      setState(() => _b = nuevo);
      avisar(context, 'Se adjuntó la oferta ${elegida.numero}.');
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _subiendo = false);
    }
  }

  Future<void> _adjuntos() async {
    final puedeCotizar = context.sesion.usuario?.puede('cotizaciones.ver') ?? false;
    final v = await elegirOpcion<String>(
      context,
      titulo: 'Adjuntar',
      opciones: [
        const Opcion('archivo', 'Archivo del celular', Icons.upload_file_rounded),
        if (puedeCotizar) const Opcion('cotizacion', 'Oferta (cotización) del LIMS', Icons.request_quote_rounded),
      ],
    );
    if (v == 'archivo') await _adjuntar();
    if (v == 'cotizacion') await _cotizacion();
  }

  // ------------------------------------------------------------ enviar y salir

  Future<void> _enviar() async {
    _kPara.confirmar();
    _kCc.confirmar();
    _kCco.confirmar();
    if (_para.isEmpty && _cc.isEmpty && _cco.isEmpty) {
      setState(
        () => _errores = {
          'para': ['Agrega al menos un destinatario.'],
        },
      );
      return;
    }
    if (_asunto.text.trim().isEmpty && !await confirmar(context, '¿Enviar sin asunto?', si: 'Enviar')) {
      return;
    }
    if (!mounted) return;
    setState(() {
      _enviando = true;
      _errores = {};
    });
    try {
      await _guardar();
      if (!mounted) return;
      final correo = context.correo;
      final nav = Navigator.of(context);
      final avisos = ScaffoldMessenger.of(context);
      final colorError = context.col.error;
      final id = _b!.id;
      final segundos = await correo.enviarBorrador(id);
      if (!mounted) return;
      avisarEnviado(avisos, nav, correo, id, segundos, colorError);
      Navigator.pop(context, true);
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
    if (_vacio && _nuevo) {
      unawaited(correo.descartarBorrador(b.id).catchError((_) {}));
      nav.pop(false);
      return;
    }
    final r = await elegirOpcion<String>(
      context,
      titulo: '¿Qué hacemos con el borrador?',
      opciones: [
        const Opcion('guardar', 'Guardar en Borradores', Icons.save_rounded),
        Opcion('descartar', 'Descartar', Icons.delete_outline_rounded, color: context.col.error),
      ],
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

  String get _titulo => switch (_b?.modo ?? (widget.responderA == null ? 'nuevo' : widget.modo)) {
    'nuevo' => widget.borradorId == null ? 'Redactar' : 'Borrador',
    'reenviar' => 'Reenviar',
    _ => 'Responder',
  };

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
          leading: IconButton(tooltip: 'Cerrar', icon: const Icon(Icons.close_rounded), onPressed: _salir),
          title: Text(_titulo),
          actions: [
            IconButton(
              tooltip: 'Adjuntar',
              onPressed: b == null || _subiendo ? null : _adjuntos,
              icon: _subiendo
                  ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.attach_file_rounded),
            ),
            Padding(
              padding: const EdgeInsets.only(right: 10, left: 4),
              child: BotonDegradado(
                texto: 'Enviar',
                icono: Icons.send_rounded,
                compacto: true,
                cargando: _enviando,
                alPulsar: b == null ? null : _enviar,
              ),
            ),
          ],
        ),
        body: _error != null
            ? Vacio(
                icono: Icons.error_outline_rounded,
                titulo: _error!,
                accion: 'Reintentar',
                alPulsar: () {
                  setState(() => _error = null);
                  _crear();
                },
              )
            : b == null
            ? const Center(child: CircularProgressIndicator())
            : _formulario(b, c),
      ),
    );
  }

  Widget _formulario(Borrador b, Colores c) {
    final cuentas = widget.cuentas;
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 32),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
            child: Column(
              children: [
                Row(
                  children: [
                    SizedBox(
                      width: 44,
                      child: Text('De', style: TextStyle(color: c.suave)),
                    ),
                    Expanded(
                      child: _nuevo && cuentas.length > 1
                          ? DropdownButton<String>(
                              value: _cuenta?.slug,
                              isExpanded: true,
                              underline: const SizedBox(),
                              borderRadius: BorderRadius.circular(16),
                              items: [
                                for (final k in cuentas)
                                  DropdownMenuItem(
                                    value: k.slug,
                                    child: Text(k.direccion, overflow: TextOverflow.ellipsis),
                                  ),
                              ],
                              onChanged: (s) => _cambiarCuenta(cuentas.firstWhere((k) => k.slug == s)),
                            )
                          : Padding(
                              padding: const EdgeInsets.symmetric(vertical: 14),
                              child: Text(b.de, overflow: TextOverflow.ellipsis),
                            ),
                    ),
                    if (!_verCc) TextButton(onPressed: () => setState(() => _verCc = true), child: const Text('CC/CCO')),
                  ],
                ),
                Divider(height: 1, color: c.borde),
                CampoDestinatarios(
                  key: _kPara,
                  etiqueta: 'Para',
                  correos: _para,
                  error: _errores['para']?.join(' '),
                  alCambiar: _programarGuardado,
                ),
                if (_verCc) ...[
                  CampoDestinatarios(
                    key: _kCc,
                    etiqueta: 'CC',
                    correos: _cc,
                    error: _errores['cc']?.join(' '),
                    alCambiar: _programarGuardado,
                  ),
                  CampoDestinatarios(
                    key: _kCco,
                    etiqueta: 'CCO',
                    correos: _cco,
                    error: _errores['cco']?.join(' '),
                    alCambiar: _programarGuardado,
                  ),
                ],
                Divider(height: 1, color: c.borde),
                TextField(
                  controller: _asunto,
                  textCapitalization: TextCapitalization.sentences,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                  decoration: InputDecoration(
                    filled: false,
                    border: InputBorder.none,
                    enabledBorder: InputBorder.none,
                    focusedBorder: InputBorder.none,
                    hintText: 'Asunto',
                    errorText: _errores['asunto']?.join(' '),
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        SizedBox(
          height: 40,
          child: ListView(
            scrollDirection: Axis.horizontal,
            children: [
              ActionChip(
                avatar: Icon(Icons.text_snippet_rounded, size: 17, color: c.acento),
                label: const Text('Plantilla'),
                onPressed: _plantilla,
              ),
              const SizedBox(width: 8),
              ActionChip(
                avatar: Icon(Icons.draw_rounded, size: 17, color: c.acento),
                label: Text(_firmaNombre.isNotEmpty ? 'Firma: $_firmaNombre' : (b.firmaHtml.isEmpty ? 'Sin firma' : 'Firma')),
                onPressed: _firma,
              ),
              const SizedBox(width: 8),
              ActionChip(
                avatar: Icon(Icons.attach_file_rounded, size: 17, color: c.acento),
                label: const Text('Adjuntar'),
                onPressed: _subiendo ? null : _adjuntos,
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            child: TextField(
              controller: _texto,
              minLines: 10,
              maxLines: null,
              keyboardType: TextInputType.multiline,
              textCapitalization: TextCapitalization.sentences,
              decoration: const InputDecoration(
                filled: false,
                border: InputBorder.none,
                enabledBorder: InputBorder.none,
                focusedBorder: InputBorder.none,
                hintText: 'Escribe tu mensaje',
              ),
            ),
          ),
        ),
        if (b.firmaHtml.isNotEmpty) ...[
          const SizedBox(height: 10),
          // La misma firma del correo web, tal como la verá quien lo recibe (sobre blanco).
          Theme(
            data: tema(Brightness.light),
            child: Card(
              key: const Key('vista-firma'),
              color: Colors.white,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: CuerpoHtml(html: b.firmaHtml, texto: ''),
              ),
            ),
          ),
        ],
        if (b.adjuntos.isNotEmpty) ...[
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final a in b.adjuntos)
                InputChip(
                  avatar: Icon(
                    a.tipoMime.contains('pdf') ? Icons.picture_as_pdf_rounded : Icons.insert_drive_file_rounded,
                    size: 17,
                  ),
                  label: Text('${a.nombre} · ${tamano(a.tamano)}'),
                  onDeleted: () => _quitarAdjunto(a),
                ),
            ],
          ),
          Padding(
            padding: const EdgeInsets.only(top: 6, left: 4),
            child: Text('${tamano(b.totalAdjuntos)} de ${tamano(b.maxAdjuntos)}', style: TextStyle(fontSize: 12, color: c.suave)),
          ),
        ],
        if (b.original != null) ...[
          const SizedBox(height: 12),
          InkWell(
            borderRadius: BorderRadius.circular(16),
            onTap: () => setState(() => _verOriginal = !_verOriginal),
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: c.superficie2,
                borderRadius: BorderRadius.circular(16),
                border: Border(left: BorderSide(color: c.acento, width: 3)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.format_quote_rounded, size: 18, color: c.acento),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          '${b.original!.de.visible} · ${fechaLarga(b.original!.fecha)}',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontWeight: FontWeight.w600, color: c.texto, fontSize: 13),
                        ),
                      ),
                      Icon(_verOriginal ? Icons.expand_less_rounded : Icons.expand_more_rounded, color: c.suave),
                    ],
                  ),
                  if (_verOriginal)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(b.original!.extracto, style: TextStyle(color: c.suave, fontSize: 13)),
                    ),
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text('El mensaje original se cita al enviar.', style: TextStyle(fontSize: 12, color: c.suave)),
                  ),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}

/// Buscador de cotizaciones para adjuntar su PDF (como «Adjuntar cotización» en la web).
class _BuscarCotizacion extends StatefulWidget {
  const _BuscarCotizacion();

  @override
  State<_BuscarCotizacion> createState() => _BuscarCotizacionState();
}

class _BuscarCotizacionState extends State<_BuscarCotizacion> {
  List<CotizacionCorta> _lista = [];
  bool _cargando = false;
  Timer? _espera;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _buscar(''));
  }

  @override
  void dispose() {
    _espera?.cancel();
    super.dispose();
  }

  void _buscar(String q) {
    _espera?.cancel();
    _espera = Timer(const Duration(milliseconds: 250), () async {
      setState(() => _cargando = true);
      try {
        final l = await context.correo.cotizaciones(q);
        if (mounted) setState(() => _lista = l);
      } on ApiError catch (e) {
        if (mounted) avisar(context, e.mensaje, error: true);
      } finally {
        if (mounted) setState(() => _cargando = false);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: SafeArea(
        child: SizedBox(
          height: MediaQuery.of(context).size.height * .7,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 10),
                child: Text('Adjuntar oferta', style: Theme.of(context).textTheme.titleLarge),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: TextField(
                  autofocus: true,
                  onChanged: _buscar,
                  decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'N.º de oferta o cliente'),
                ),
              ),
              if (_cargando) const LinearProgressIndicator(),
              Expanded(
                child: ListView(
                  padding: const EdgeInsets.all(8),
                  children: [
                    for (final q in _lista)
                      ListTile(
                        leading: const IconoTonal(Icons.request_quote_rounded, tamano: 38),
                        title: Text(q.numero, style: const TextStyle(fontWeight: FontWeight.w700)),
                        subtitle: Text(
                          [q.cliente, q.asunto].where((x) => x.isNotEmpty).join(' · '),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: Chip2(q.estado, color: c.suave),
                        onTap: () => Navigator.pop(context, q),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
