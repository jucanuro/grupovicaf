import 'dart:async';
import 'dart:typed_data';

import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../fotos/detector_ensayo.dart' show claseDeTipo;
import '../fotos/recorte_ensayo.dart';
import '../modelos/ensayos.dart' show fechaCorta, fechaIso;
import '../modelos/registro.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'sesion_ensayo.dart';

const _etiquetasResultado = {
  'diametro_prom': ('Diámetro promedio', 'mm'),
  'longitud_prom': ('Altura promedio', 'mm'),
  'area': ('Área', 'mm²'),
  'relacion_ld': ('Relación L/D', ''),
  'factor': ('Factor de corrección', ''),
  'resistencia_mpa': ('Resistencia', 'MPa'),
  'resistencia_kgcm2': ('Resistencia', 'kg/cm²'),
  'porcentaje': ("% del f'c", '%'),
  'densidad': ('Densidad', 'kg/m³'),
};

const _nombreClase = {
  'probeta': 'de la probeta en la prensa',
  'pizarra': 'de la prensa con la pizarra',
  'visor': 'del display con la carga',
};

String _hhmm(TimeOfDay t) => '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

TimeOfDay? _hora(Object? v) {
  final p = '${v ?? ''}'.split(':');
  if (p.length < 2) return null;
  final h = int.tryParse(p[0]), m = int.tryParse(p[1]);
  return h == null || m == null ? null : TimeOfDay(hour: h, minute: m);
}

/// Registro de una probeta o ensayo (Entrega B, HU-APP-33 a 38), como `/proyectos/resultados/<id>/` en escritorio.
/// Sigue el orden del laboratorio: 1 datos del cliente, 2 medidas y masa, 3 fotos en la prensa antes de ensayar,
/// 4 carga + resultado preliminar + foto del display, 5 probeta rota (falla y 2 fotos). Cada campo se guarda solo al
/// salir de él; el servidor calcula y dice qué falta. «Terminar» pide la sesión abierta con la misma fecha.
class PantallaRegistro extends StatefulWidget {
  const PantallaRegistro({super.key, required this.detalleId});
  final int detalleId;

  @override
  State<PantallaRegistro> createState() => _PantallaRegistroState();
}

class _PantallaRegistroState extends State<PantallaRegistro> {
  RegistroProbeta? _r;
  ApiError? _error;
  final _ctrl = <String, TextEditingController>{};
  final _focos = <String, FocusNode>{};
  DateTime? _fechaEnsayo, _fabricacion;
  TimeOfDay? _horaEnsayo, _horaMoldeo;
  String _fcUnidad = 'kgcm2', _cargaUnidad = 'kN';
  int? _fractura;
  bool? _perpendicularidad, _planitud;
  bool _video = false;
  final _defectos = <String>{};
  final _datosSeleccion = <String, String>{};
  String _estado = 'Lo que escribas se guarda solo.';
  bool _estadoError = false, _ocupado = false, _autoguardando = false, _pendiente = false;
  List<String> _omitidos = const [];
  Timer? _espera;
  final _fotosCache = <String, Uint8List>{};
  String? _subiendo;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_r == null && _error == null) _cargar();
  }

  @override
  void dispose() {
    _espera?.cancel();
    for (final c in _ctrl.values) {
      c.dispose();
    }
    for (final f in _focos.values) {
      f.dispose();
    }
    super.dispose();
  }

  TextEditingController _c(String nombre) => _ctrl.putIfAbsent(nombre, TextEditingController.new);

  FocusNode _f(String nombre) => _focos.putIfAbsent(nombre, () {
    final f = FocusNode();
    // Como `autoguardado.js`: al salir de cada campo se guarda lo escrito.
    f.addListener(() {
      if (!f.hasFocus) _programar();
    });
    return f;
  });

  Future<void> _cargar() async {
    setState(() => _error = null);
    try {
      final r = await context.lims.registro(widget.detalleId);
      if (!mounted) return;
      setState(() {
        _r = r;
        _llenar(r);
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  /// Pone en los campos lo guardado en el servidor (solo al abrir: después manda lo que escribe la persona).
  void _llenar(RegistroProbeta r) {
    final m = r.muestra, v = r.valores;
    _c('muestra-codigo_cliente').text = '${m['codigo_cliente'] ?? ''}';
    _c('muestra-elemento_estructural').text = '${m['elemento_estructural'] ?? ''}';
    _c('muestra-fc_diseno').text = '${m['fc_diseno'] ?? ''}';
    _c('muestra-edad_ensayo_dias').text = '${m['edad_ensayo_dias'] ?? ''}';
    _c('ubicacion_proyecto').text = '${m['ubicacion_proyecto'] ?? ''}';
    for (final n in [
      'masa_g',
      'd1',
      'd2',
      'l1',
      'l2',
      'l3',
      'carga_kn',
      'carga_original',
      'defectos',
      'observaciones',
      'resumen',
    ]) {
      _c(n).text = '${v[n] ?? ''}';
    }
    _fabricacion = m['fecha_fabricacion'] == null ? null : DateTime.tryParse(m['fecha_fabricacion'] as String);
    _horaMoldeo = _hora(m['hora_moldeo']);
    _fechaEnsayo = v['fecha_ensayo'] == null ? null : DateTime.tryParse(v['fecha_ensayo'] as String);
    _horaEnsayo = _hora(v['hora_ensayo']);
    _cargaUnidad = '${v['carga_unidad'] ?? 'kN'}';
    _fractura = v['tipo_fractura'] as int?;
    _perpendicularidad = v['verif_perpendicularidad'] as bool?;
    _planitud = v['verif_planitud'] as bool?;
    _video = v['video_grabado'] == true;
    _defectos
      ..clear()
      ..addAll([for (final d in (v['tipos_defecto'] as List? ?? const [])) '$d']);
    for (final c in r.campos) {
      if (const ['seleccion', 'si_no', 'cumple', 'fecha'].contains(c.tipo)) {
        _datosSeleccion[c.clave] = c.valor;
      } else {
        _c('dato_${c.clave}').text = c.valor;
      }
    }
  }

  /// El formulario con los mismos nombres que `compresion_registro.html`.
  Map<String, Object?> _campos() {
    final r = _r!;
    String t(String n) => _c(n).text.trim();
    final campos = <String, Object?>{
      'muestra-codigo_cliente': t('muestra-codigo_cliente'),
      'muestra-elemento_estructural': t('muestra-elemento_estructural'),
      'muestra-fc_diseno': t('muestra-fc_diseno'),
      'muestra-fc_unidad': _fcUnidad,
      'muestra-fecha_fabricacion': _fabricacion == null ? '' : fechaIso(_fabricacion!),
      'muestra-hora_moldeo': _horaMoldeo == null ? '' : _hhmm(_horaMoldeo!),
      'muestra-edad_ensayo_dias': t('muestra-edad_ensayo_dias'),
      'ubicacion_proyecto': t('ubicacion_proyecto'),
      'fecha_ensayo': _fechaEnsayo == null ? '' : fechaIso(_fechaEnsayo!),
      'hora_ensayo': _horaEnsayo == null ? '' : _hhmm(_horaEnsayo!),
      for (final n in ['masa_g', 'd1', 'd2', 'l1', 'l2', 'l3']) n: t(n),
      'carga_unidad': _cargaUnidad,
      if (_cargaUnidad == 'kN') 'carga_kn': t('carga_kn') else 'carga_original': t('carga_original'),
      'tipo_fractura': _fractura?.toString() ?? '',
      'tipos_defecto': _defectos.toList(),
      'defectos': t('defectos'),
      'verif_perpendicularidad': _perpendicularidad == null ? '' : (_perpendicularidad! ? '1' : '0'),
      'verif_planitud': _planitud == null ? '' : (_planitud! ? '1' : '0'),
      if (_video) 'video_grabado': '1',
      'observaciones': t('observaciones'),
    };
    if (!r.esCompresion) {
      if (r.campos.isEmpty) campos['resumen'] = t('resumen');
      for (final c in r.campos) {
        campos['dato_${c.clave}'] = _datosSeleccion.containsKey(c.clave) ? _datosSeleccion[c.clave] : t('dato_${c.clave}');
      }
    }
    return campos;
  }

  void _programar() {
    if (_r == null || _r!.terminado) return;
    _espera?.cancel();
    _espera = Timer(const Duration(milliseconds: 400), _autoguardar);
  }

  void _cambio(VoidCallback f) {
    setState(f);
    _programar();
  }

  Future<void> _autoguardar() async {
    if (_r == null || _ocupado) return;
    if (_autoguardando) {
      _pendiente = true;
      return;
    }
    setState(() {
      _autoguardando = true;
      _estado = 'Guardando…';
      _estadoError = false;
    });
    try {
      final g = await context.lims.guardarRegistro(widget.detalleId, 'autoguardar', _campos());
      if (!mounted) return;
      setState(() {
        _r = g.registro;
        _omitidos = g.omitidos;
        _estado = g.omitidos.isEmpty ? 'Guardado a las ${g.hora}' : 'Guardado a las ${g.hora}, salvo lo marcado';
        _estadoError = g.omitidos.isNotEmpty;
      });
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() {
        _estado = e.sinConexion ? 'Sin señal: se reintentará solo.' : e.mensaje;
        _estadoError = true;
      });
      if (e.sinConexion) _espera = Timer(const Duration(seconds: 8), _autoguardar);
    } finally {
      if (mounted) setState(() => _autoguardando = false);
      if (_pendiente && mounted) {
        _pendiente = false;
        unawaited(_autoguardar());
      }
    }
  }

  Future<void> _accion(String accion) async {
    FocusScope.of(context).unfocus();
    _espera?.cancel();
    if (accion == 'terminar') {
      final ok = await confirmar(
        context,
        'Terminar ${_r!.codigo}',
        texto: 'Al terminar ya no se puede modificar: pasa a revisión. ¿Continuar?',
        si: 'Terminar',
      );
      if (!ok || !mounted) return;
    }
    setState(() => _ocupado = true);
    try {
      final g = await context.lims.guardarRegistro(widget.detalleId, accion, _campos());
      if (!mounted) return;
      setState(() => _r = g.registro);
      avisar(context, g.mensaje.isEmpty ? 'Datos guardados.' : g.mensaje);
      if (g.terminado) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
      // El servidor manda el registro actualizado (lo guardado antes del error).
      if (mounted) unawaited(_recargarSinTocarCampos());
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<void> _recargarSinTocarCampos() async {
    try {
      final r = await context.lims.registro(widget.detalleId);
      if (mounted) setState(() => _r = r);
    } on ApiError {
      // sin cambios
    }
  }

  // ---------------------------------------------------------------- sesión

  Future<void> _abrirSesion() async {
    final abierta = await Navigator.push<bool>(
      context,
      MaterialPageRoute(fullscreenDialog: true, builder: (_) => PantallaSesionEnsayo(tecnico: _r!.aNombreDeId)),
    );
    if (abierta == true && mounted) unawaited(_recargarSinTocarCampos());
  }

  // ---------------------------------------------------------------- fotos

  Future<void> _foto(FotoSlot s) async {
    if (_r!.terminado) return;
    final origen = await showModalBottomSheet<ImageSource>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
              child: Text(s.etiqueta, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
            ),
            ListTile(
              key: const Key('foto-camara'),
              leading: const Icon(Icons.photo_camera_rounded),
              title: Text(s.cargada ? 'Repetir con la cámara' : 'Tomar foto'),
              onTap: () => Navigator.pop(ctx, ImageSource.camera),
            ),
            ListTile(
              key: const Key('foto-galeria'),
              leading: const Icon(Icons.photo_library_rounded),
              title: const Text('Elegir de la galería'),
              onTap: () => Navigator.pop(ctx, ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (origen == null || !mounted) return;
    final archivo = await ImagePicker().pickImage(source: origen, maxWidth: 2400, maxHeight: 2400, imageQuality: 90);
    if (archivo == null || !mounted) return;
    final bytes = await archivo.readAsBytes();
    if (!mounted) return;
    // Marco con las referencias de la prensa (como la web); si no las encuentra, el servidor la recorta al centro.
    setState(() => _subiendo = s.tipo);
    RecorteFoto rec;
    try {
      rec = await recortarFotoEnsayo(bytes, s.tipo, s.ancho, s.alto);
    } catch (_) {
      rec = RecorteFoto(bytes: bytes, metodo: 'centro');
    }
    if (!mounted) return;
    setState(() => _subiendo = null);
    // Orden de fotos: si parece de otro recuadro (p. ej. el display en «antes»), se ofrece pasarla al libre de su clase.
    FotoSlot? destino;
    if (rec.otraClase != null) {
      for (final f in _r!.fotos) {
        if (f.tipo != s.tipo && claseDeTipo[f.tipo] == rec.otraClase && !f.cargada) {
          destino = f;
          break;
        }
      }
    }
    final eleccion = await showDialog<String>(
      context: context,
      builder: (ctx) {
        final esquema = Theme.of(ctx).colorScheme;
        return AlertDialog(
          title: Text(s.etiqueta),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (rec.otraClase != null)
                  Container(
                    key: const Key('foto-otro-recuadro'),
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(color: esquema.tertiaryContainer, borderRadius: BorderRadius.circular(12)),
                    child: Text(
                      'Esta foto parece ${_nombreClase[rec.otraClase] ?? 'de otro recuadro'}, no de «${s.etiqueta}».'
                      '${destino == null ? ' Revisa que sea la foto correcta.' : ''}',
                      style: TextStyle(color: esquema.onTertiaryContainer),
                    ),
                  ),
                AspectRatio(
                  aspectRatio: s.ancho / s.alto,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(12),
                    child: Image.memory(rec.bytes, fit: BoxFit.cover),
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  rec.detectada
                      ? 'Encuadre puesto con las referencias de la prensa.'
                      : 'No encontré las referencias de la prensa: se recorta al centro.',
                  style: Theme.of(ctx).textTheme.bodySmall,
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Repetir')),
            if (destino != null)
              TextButton(
                key: const Key('pasar-foto'),
                onPressed: () => Navigator.pop(ctx, 'pasar'),
                child: Text('Pasar a «${destino.etiqueta}»'),
              ),
            FilledButton(key: const Key('usar-foto'), onPressed: () => Navigator.pop(ctx, 'usar'), child: const Text('Usar foto')),
          ],
        );
      },
    );
    if (eleccion == null || !mounted) return;
    if (eleccion == 'pasar' && destino != null && rec.caja != null) {
      setState(() => _subiendo = destino!.tipo);
      final movida = await recortarConCaja(bytes, rec.caja!, rec.otraClase!, destino.ancho, destino.alto);
      if (!mounted) return;
      await _subirFoto(destino, movida.bytes);
      return;
    }
    await _subirFoto(s, rec.bytes);
  }

  Future<void> _subirFoto(FotoSlot s, Uint8List bytes) async {
    setState(() => _subiendo = s.tipo);
    try {
      final g = await context.lims.subirFotoEnsayo(widget.detalleId, s.tipo, bytes);
      if (!mounted) return;
      setState(() => _r = g.registro);
      avisar(context, 'Foto «${s.etiqueta}» guardada');
    } on ApiError catch (e) {
      if (mounted) avisar(context, e.mensaje, error: true);
    } finally {
      if (mounted) setState(() => _subiendo = null);
    }
  }

  Future<Uint8List?> _imagen(FotoSlot s) async {
    final clave = '${s.fotoId}-${s.version}';
    final guardada = _fotosCache[clave];
    if (guardada != null) return guardada;
    try {
      final b = Uint8List.fromList(await context.lims.fotoEnsayo(s.fotoId!));
      _fotosCache[clave] = b;
      return b;
    } on ApiError {
      return null;
    }
  }

  // ---------------------------------------------------------------- pantalla

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              r?.codigo ?? 'Registro',
              style: const TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w800),
            ),
            if (r != null)
              Text(
                [r.solicitud, r.ensayoNombre].where((x) => x.isNotEmpty).join(' · '),
                style: TextStyle(fontSize: 12, color: c.suave),
                overflow: TextOverflow.ellipsis,
              ),
          ],
        ),
      ),
      body: _error != null && r == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : r == null
          ? const EsqueletoBandeja(filas: 5)
          : _cuerpo(r),
      bottomNavigationBar: r == null || r.terminado
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      _estado,
                      key: const Key('estado-registro'),
                      style: TextStyle(fontSize: 12.5, color: _estadoError ? c.error : c.suave),
                    ),
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton.icon(
                            key: const Key('guardar-registro'),
                            onPressed: _ocupado ? null : () => _accion('guardar'),
                            icon: const Icon(Icons.save_outlined),
                            label: const Text('Guardar'),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          flex: 2,
                          child: BotonDegradado(
                            key: const Key('terminar-registro'),
                            texto: _ocupado ? 'Guardando…' : 'Terminar',
                            icono: Icons.check_circle_rounded,
                            compacto: true,
                            cargando: _ocupado,
                            alPulsar: _ocupado ? null : () => _accion('terminar'),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
    );
  }

  bool get _ro => _r!.terminado;

  String? _marca(String nombre) {
    final m = _r!.marcas;
    if (!m.containsKey(nombre)) return null;
    final t = '${m[nombre] ?? ''}';
    return t.isEmpty ? 'Marcado por el revisor' : t;
  }

  Widget _texto(String nombre, String etiqueta, {String? unidad, bool numero = true, int lineas = 1, String? ayuda}) {
    return TextField(
      key: Key('campo-$nombre'),
      controller: _c(nombre),
      focusNode: _f(nombre),
      enabled: !_ro,
      minLines: lineas,
      maxLines: lineas == 1 ? 1 : lineas + 2,
      keyboardType: numero
          ? const TextInputType.numberWithOptions(decimal: true)
          : (lineas == 1 ? TextInputType.text : TextInputType.multiline),
      textInputAction: lineas == 1 ? TextInputAction.next : TextInputAction.newline,
      decoration: InputDecoration(labelText: etiqueta, suffixText: unidad, helperText: ayuda, errorText: _marca(nombre)),
    );
  }

  Widget _par(Widget a, Widget b) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Expanded(child: a),
      const SizedBox(width: 8),
      Expanded(child: b),
    ],
  );

  Widget _campoTocable(Key clave, String etiqueta, String valor, VoidCallback? alPulsar, {String? marca}) {
    final c = context.col;
    return InkWell(
      key: clave,
      onTap: _ro ? null : alPulsar,
      borderRadius: BorderRadius.circular(12),
      child: InputDecorator(
        decoration: InputDecoration(labelText: etiqueta, errorText: marca),
        child: Text(
          valor,
          style: TextStyle(fontWeight: FontWeight.w700, color: valor == '—' ? c.suave : c.texto),
        ),
      ),
    );
  }

  Widget _siNo(String etiqueta, bool? valor, ValueChanged<bool> alCambiar, String nombre) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(etiqueta, style: TextStyle(fontSize: 12.5, color: _marca(nombre) != null ? context.col.error : context.col.suave)),
        const SizedBox(height: 4),
        SegmentedButton<bool>(
          key: Key('campo-$nombre'),
          emptySelectionAllowed: true,
          showSelectedIcon: false,
          segments: const [
            ButtonSegment(value: true, label: Text('Sí')),
            ButtonSegment(value: false, label: Text('No')),
          ],
          selected: valor == null ? <bool>{} : {valor},
          onSelectionChanged: _ro ? null : (s) => s.isEmpty ? null : _cambio(() => alCambiar(s.first)),
        ),
      ],
    );
  }

  Future<DateTime?> _dia(DateTime? inicial, String titulo, {DateTime? minimo}) {
    final r = _r!;
    return showDatePicker(
      context: context,
      initialDate: inicial ?? r.hoy,
      firstDate: minimo ?? r.hoy.subtract(const Duration(days: 730)),
      lastDate: r.hoy,
      helpText: titulo,
    );
  }

  Widget _cuerpo(RegistroProbeta r) {
    final c = context.col;
    final fotos = {for (final f in r.fotos) f.tipo: f};
    List<FotoSlot> de(List<String> tipos) => [for (final t in tipos) ?fotos[t]];
    return ListView(
      key: const Key('lista-registro-probeta'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        if (r.terminado)
          _Aviso(
            Icons.lock_rounded,
            c.ok,
            r.estado == 'aprobado' ? 'Aprobado: ya está en el informe.' : 'Terminado: pasó a revisión. Ya no se modifica.',
          ),
        if (r.devuelta)
          _Aviso(
            Icons.undo_rounded,
            c.error,
            'Devuelto por el revisor${r.observacionRevision.isEmpty ? '' : ': ${r.observacionRevision}'}. '
            'Corrige lo marcado en rojo y vuelve a terminar.',
          ),
        if (r.aNombreDe != null)
          _Aviso(Icons.badge_rounded, c.acento, 'Registras a nombre de ${r.aNombreDe} (formato en papel).'),
        if (r.avisoEdad.isNotEmpty) _Aviso(Icons.schedule_rounded, c.alerta, r.avisoEdad),
        if (r.esCompresion && !r.terminado) _tarjetaSesion(r),
        // 1 · Datos del cliente (los copia el técnico).
        Seccion(
          icono: Icons.badge_outlined,
          titulo: '1 · Cliente',
          child: Column(
            children: [
              InputDecorator(
                decoration: const InputDecoration(labelText: 'Código del cliente (de la cotización)'),
                child: Text(r.codigoClienteOficial.isEmpty ? '—' : r.codigoClienteOficial),
              ),
              const SizedBox(height: 10),
              _par(
                _texto('muestra-codigo_cliente', 'ID de la muestra (del cliente)', numero: false),
                _texto('muestra-elemento_estructural', 'Elemento estructural', numero: false),
              ),
              const SizedBox(height: 10),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: _texto('muestra-fc_diseno', "f'c")),
                  const SizedBox(width: 8),
                  SegmentedButton<String>(
                    key: const Key('campo-muestra-fc_unidad'),
                    showSelectedIcon: false,
                    segments: const [
                      ButtonSegment(value: 'kgcm2', label: Text('kg/cm²')),
                      ButtonSegment(value: 'mpa', label: Text('MPa')),
                    ],
                    selected: {_fcUnidad},
                    onSelectionChanged: _ro ? null : (s) => _cambio(() => _fcUnidad = s.first),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              _par(
                _campoTocable(
                  const Key('campo-muestra-fecha_fabricacion'),
                  'Fabricación',
                  _fabricacion == null ? '—' : fechaCorta(_fabricacion),
                  () async {
                    final d = await _dia(_fabricacion, 'Fecha de fabricación');
                    if (d != null) _cambio(() => _fabricacion = d);
                  },
                  marca: _marca('muestra-fecha_fabricacion'),
                ),
                _campoTocable(
                  const Key('campo-muestra-hora_moldeo'),
                  'Hora de moldeo',
                  _horaMoldeo == null ? '—' : _hhmm(_horaMoldeo!),
                  () async {
                    final h = await showTimePicker(
                      context: context,
                      initialTime: _horaMoldeo ?? const TimeOfDay(hour: 8, minute: 0),
                    );
                    if (h != null) _cambio(() => _horaMoldeo = h);
                  },
                ),
              ),
              const SizedBox(height: 10),
              _par(
                _texto('muestra-edad_ensayo_dias', 'Edad (días)'),
                _texto('ubicacion_proyecto', 'Ubicación del proyecto', numero: false),
              ),
            ],
          ),
        ),
        // 2 · Medidas y masa.
        Seccion(
          icono: Icons.straighten_rounded,
          titulo: '2 · Medidas',
          child: Column(
            children: [
              _par(
                _campoTocable(
                  const Key('campo-fecha_ensayo'),
                  'Fecha de ensayo',
                  _fechaEnsayo == null ? '—' : fechaCorta(_fechaEnsayo),
                  () async {
                    final d = await _dia(_fechaEnsayo, 'Fecha de ensayo', minimo: r.fechaMinima);
                    if (d != null) _cambio(() => _fechaEnsayo = d);
                  },
                  marca: _marca('fecha_ensayo'),
                ),
                _campoTocable(
                  const Key('campo-hora_ensayo'),
                  'Hora de ensayo',
                  _horaEnsayo == null ? '—' : _hhmm(_horaEnsayo!),
                  () async {
                    final h = await showTimePicker(context: context, initialTime: _horaEnsayo ?? TimeOfDay.now());
                    if (h != null) _cambio(() => _horaEnsayo = h);
                  },
                ),
              ),
              const SizedBox(height: 10),
              _texto('masa_g', 'Masa', unidad: 'g'),
              const SizedBox(height: 10),
              _par(_texto('d1', 'D1', unidad: 'mm'), _texto('d2', 'D2', unidad: 'mm')),
              if (r.verificacionDiametro != null)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Chip2(
                      'Diferencia de diámetros ${r.verificacionDiametro!['diferencia']} % '
                      '${r.verificacionDiametro!['cumple'] == true ? '(≤ 2 %: cumple)' : '(> 2 %: no cumple)'}',
                      color: r.verificacionDiametro!['cumple'] == true ? c.ok : c.error,
                    ),
                  ),
                ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(child: _texto('l1', 'L1 (mm)')),
                  const SizedBox(width: 8),
                  Expanded(child: _texto('l2', 'L2 (mm)')),
                  const SizedBox(width: 8),
                  Expanded(child: _texto('l3', 'L3 (mm)')),
                ],
              ),
              const SizedBox(height: 12),
              _par(
                _siNo('Perpendicularidad', _perpendicularidad, (v) => _perpendicularidad = v, 'verif_perpendicularidad'),
                _siNo('Planitud', _planitud, (v) => _planitud = v, 'verif_planitud'),
              ),
              const SizedBox(height: 12),
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Defectos',
                  style: TextStyle(fontSize: 12.5, color: _marca('tipos_defecto') != null ? c.error : c.suave),
                ),
              ),
              Wrap(
                spacing: 6,
                runSpacing: 4,
                children: [
                  for (final d in (r.opciones['tipos_defecto'] as List? ?? const []))
                    FilterChip(
                      key: Key('defecto-${d['clave']}'),
                      label: Text('${d['clave']}) ${d['etiqueta']}'),
                      selected: _defectos.contains(d['clave']),
                      onSelected: _ro
                          ? null
                          : (v) => _cambio(() => v ? _defectos.add('${d['clave']}') : _defectos.remove('${d['clave']}')),
                    ),
                ],
              ),
              if (_defectos.contains('e')) ...[
                const SizedBox(height: 8),
                _texto('defectos', 'Detalle de «Otros»', numero: false),
              ],
            ],
          ),
        ),
        // 3 · Fotos en la prensa antes de ensayar.
        _seccionFotos('3 · Fotos antes', de(['antes', 'antes_pizarra'])),
        // 4 · Carga, resultado preliminar y foto del display.
        Seccion(
          icono: Icons.speed_rounded,
          titulo: '4 · Carga',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: _cargaUnidad == 'kN'
                        ? _texto('carga_kn', 'Carga máxima', unidad: 'kN')
                        : _texto('carga_original', 'Carga leída en la prensa', unidad: _cargaUnidad),
                  ),
                  const SizedBox(width: 8),
                  DropdownButton<String>(
                    key: const Key('campo-carga_unidad'),
                    value: _cargaUnidad,
                    items: [
                      for (final u in (r.opciones['unidades_carga'] as List? ?? const ['kN']))
                        DropdownMenuItem(value: '$u', child: Text('$u')),
                    ],
                    onChanged: _ro ? null : (u) => u == null ? null : _cambio(() => _cargaUnidad = u),
                  ),
                ],
              ),
              if (_cargaUnidad != 'kN' && r.valores['carga_kn'] != null)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text('Se guarda en kN: ${r.valores['carga_kn']} kN', style: TextStyle(fontSize: 12, color: c.suave)),
                ),
              const SizedBox(height: 10),
              _ResultadoCalculado(r),
              const SizedBox(height: 10),
              for (final s in de(['durante', 'carga']))
                _FotoTile(
                  s,
                  subiendo: _subiendo == s.tipo,
                  imagen: _imagen,
                  alPulsar: () => _foto(s),
                  marca: _marca('foto:${s.tipo}'),
                ),
            ],
          ),
        ),
        // 5 · Probeta rota.
        Seccion(
          icono: Icons.broken_image_rounded,
          titulo: '5 · Rotura',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Tipo de fractura',
                style: TextStyle(fontSize: 12.5, color: _marca('tipo_fractura') != null ? c.error : c.suave),
              ),
              const SizedBox(height: 4),
              Wrap(
                spacing: 6,
                children: [
                  for (final n in (r.opciones['fracturas'] as List? ?? const [1, 2, 3, 4, 5, 6]))
                    ChoiceChip(
                      key: Key('fractura-$n'),
                      label: Text('Tipo $n'),
                      selected: _fractura == n,
                      onSelected: _ro ? null : (_) => _cambio(() => _fractura = n as int),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              SwitchListTile(
                key: const Key('campo-video_grabado'),
                contentPadding: EdgeInsets.zero,
                title: const Text('Se grabó video del ensayo'),
                subtitle: const Text('El video se sube desde escritorio.'),
                value: _video,
                onChanged: _ro ? null : (v) => _cambio(() => _video = v),
              ),
              for (final s in de(['despues', 'despues_pizarra']))
                _FotoTile(
                  s,
                  subiendo: _subiendo == s.tipo,
                  imagen: _imagen,
                  alPulsar: () => _foto(s),
                  marca: _marca('foto:${s.tipo}'),
                ),
              const SizedBox(height: 8),
              _texto('observaciones', 'Observaciones', numero: false, lineas: 2),
            ],
          ),
        ),
        if (!r.esCompresion) _seccionGeneral(r),
        if (_omitidos.isNotEmpty) _Aviso(Icons.warning_amber_rounded, c.alerta, 'No se guardó: ${_omitidos.join(' · ')}'),
        if (r.faltan != null && r.faltan!.isNotEmpty)
          Card(
            key: const Key('faltan'),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Para terminar falta', style: TextStyle(fontWeight: FontWeight.w800)),
                  const SizedBox(height: 4),
                  for (final f in r.faltan!) Text('• $f', style: TextStyle(fontSize: 12.5, color: c.suave)),
                ],
              ),
            ),
          ),
        if (r.cambios.isNotEmpty)
          Card(
            child: ExpansionTile(
              shape: const Border(),
              leading: const Icon(Icons.history_rounded),
              title: Text('Trazabilidad (${r.cambios.length} corrección${r.cambios.length == 1 ? '' : 'es'})'),
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
              children: [
                for (final cb in r.cambios)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text(cb.etiqueta),
                    subtitle: Text(
                      '${cb.anterior.isEmpty ? '—' : cb.anterior} → ${cb.nuevo.isEmpty ? '—' : cb.nuevo}'
                      '${cb.usuario.isEmpty ? '' : ' · ${cb.usuario}'}',
                    ),
                  ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _tarjetaSesion(RegistroProbeta r) {
    final c = context.col;
    final s = r.sesion;
    return Card(
      key: const Key('sesion-registro'),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: s == null ? c.alerta : c.ok),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(
          children: [
            Icon(
              s == null ? Icons.pause_circle_outline_rounded : Icons.play_circle_fill_rounded,
              color: s == null ? c.alerta : c.ok,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(s == null ? 'Sin sesión abierta' : 'Sesión abierta', style: const TextStyle(fontWeight: FontWeight.w800)),
                  Text(
                    s == null ? 'Sin sesión abierta no se termina una probeta: condiciones ambientales y equipos.' : s.resumen,
                    style: TextStyle(fontSize: 12.5, color: c.suave),
                  ),
                ],
              ),
            ),
            if (s == null)
              FilledButton(key: const Key('abrir-sesion'), onPressed: _abrirSesion, child: const Text('Abrir'))
            else
              TextButton(key: const Key('cerrar-sesion'), onPressed: _abrirSesion, child: const Text('Cerrar')),
          ],
        ),
      ),
    );
  }

  Widget _seccionFotos(String titulo, List<FotoSlot> slots) => Seccion(
    icono: Icons.photo_camera_rounded,
    titulo: titulo,
    child: Column(
      children: [
        for (final s in slots)
          _FotoTile(s, subiendo: _subiendo == s.tipo, imagen: _imagen, alPulsar: () => _foto(s), marca: _marca('foto:${s.tipo}')),
      ],
    ),
  );

  /// Ensayos que no son compresión: el formulario que se define en el administrador (o el resumen).
  Widget _seccionGeneral(RegistroProbeta r) {
    final c = context.col;
    return Seccion(
      icono: Icons.science_rounded,
      titulo: 'Resultados del ensayo',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (r.instrucciones.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(r.instrucciones, style: TextStyle(fontSize: 12.5, color: c.suave)),
            ),
          if (r.campos.isEmpty) _texto('resumen', 'Resumen de resultados', numero: false, lineas: 3),
          for (final campo in r.campos) Padding(padding: const EdgeInsets.only(bottom: 10), child: _campoGeneral(campo)),
        ],
      ),
    );
  }

  Widget _campoGeneral(CampoFormulario campo) {
    final etiqueta = '${campo.etiqueta}${campo.obligatorio ? ' *' : ''}';
    final nombre = 'dato_${campo.clave}';
    if (campo.opciones.isNotEmpty) {
      final actual = _datosSeleccion[campo.clave] ?? '';
      return InputDecorator(
        decoration: InputDecoration(labelText: etiqueta, errorText: _marca(nombre)),
        child: DropdownButton<String>(
          key: Key('campo-$nombre'),
          isExpanded: true,
          underline: const SizedBox.shrink(),
          value: campo.opciones.contains(actual) ? actual : null,
          hint: const Text('Elige…'),
          items: [for (final o in campo.opciones) DropdownMenuItem(value: o, child: Text(o))],
          onChanged: _ro ? null : (v) => _cambio(() => _datosSeleccion[campo.clave] = v ?? ''),
        ),
      );
    }
    // Sí / No y Cumple / No cumple, con los valores que guarda escritorio (formularios_ensayo.leer_valor).
    if (campo.tipo == 'si_no' || campo.tipo == 'cumple') {
      final (a, b, ta, tb) = campo.tipo == 'si_no' ? ('si', 'no', 'Sí', 'No') : ('cumple', 'no_cumple', 'Cumple', 'No cumple');
      final v = _datosSeleccion[campo.clave] ?? '';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(etiqueta, style: TextStyle(fontSize: 12.5, color: _marca(nombre) != null ? context.col.error : context.col.suave)),
          const SizedBox(height: 4),
          SegmentedButton<String>(
            key: Key('campo-$nombre'),
            emptySelectionAllowed: true,
            showSelectedIcon: false,
            segments: [
              ButtonSegment(value: a, label: Text(ta)),
              ButtonSegment(value: b, label: Text(tb)),
            ],
            selected: v.isEmpty ? <String>{} : {v},
            onSelectionChanged: _ro
                ? null
                : (sel) => sel.isEmpty ? null : _cambio(() => _datosSeleccion[campo.clave] = sel.first),
          ),
        ],
      );
    }
    if (campo.tipo == 'fecha') {
      final v = DateTime.tryParse(_datosSeleccion[campo.clave] ?? '');
      return _campoTocable(Key('campo-$nombre'), etiqueta, v == null ? '—' : fechaCorta(v), () async {
        final d = await _dia(v, campo.etiqueta);
        if (d != null) _cambio(() => _datosSeleccion[campo.clave] = fechaIso(d));
      }, marca: _marca(nombre));
    }
    final numero = campo.tipo == 'numero';
    return _texto(
      nombre,
      etiqueta,
      unidad: campo.unidad.isEmpty ? null : campo.unidad,
      numero: numero,
      lineas: campo.tipo == 'texto_largo' ? 3 : 1,
      ayuda: campo.ayuda.isEmpty ? null : campo.ayuda,
    );
  }
}

class _Aviso extends StatelessWidget {
  const _Aviso(this.icono, this.color, this.texto);
  final IconData icono;
  final Color color;
  final String texto;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: color.withValues(alpha: context.oscuro ? .16 : .08),
      borderRadius: BorderRadius.circular(14),
      border: Border.all(color: color.withValues(alpha: .35)),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icono, size: 18, color: color),
        const SizedBox(width: 8),
        Expanded(child: Text(texto, style: const TextStyle(fontSize: 13))),
      ],
    ),
  );
}

class _ResultadoCalculado extends StatelessWidget {
  const _ResultadoCalculado(this.r);
  final RegistroProbeta r;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final res = r.resultado;
    return Container(
      key: const Key('resultado-calculado'),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: c.superficie2,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: c.borde),
      ),
      child: res == null
          ? Text(
              r.errorCalculo ?? 'El resultado se calcula al tener medidas y carga.',
              style: TextStyle(fontSize: 12.5, color: c.suave),
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Resultado preliminar (lo calcula el servidor)', style: TextStyle(fontSize: 12, color: c.suave)),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 14,
                  runSpacing: 4,
                  children: [
                    for (final e in _etiquetasResultado.entries)
                      if (res[e.key] != null)
                        Text.rich(
                          TextSpan(
                            children: [
                              TextSpan(
                                text: '${e.value.$1} ',
                                style: TextStyle(color: c.suave),
                              ),
                              TextSpan(
                                text: '${res[e.key]}${e.value.$2.isEmpty ? '' : ' ${e.value.$2}'}',
                                style: const TextStyle(fontWeight: FontWeight.w700),
                              ),
                            ],
                          ),
                          style: const TextStyle(fontSize: 12.5),
                        ),
                  ],
                ),
              ],
            ),
    );
  }
}

class _FotoTile extends StatelessWidget {
  const _FotoTile(this.s, {required this.subiendo, required this.imagen, required this.alPulsar, this.marca});
  final FotoSlot s;
  final bool subiendo;
  final Future<Uint8List?> Function(FotoSlot) imagen;
  final VoidCallback alPulsar;
  final String? marca;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final borde = marca != null ? c.error : (s.cargada ? c.ok : c.borde);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        key: Key('foto-${s.tipo}'),
        onTap: alPulsar,
        borderRadius: BorderRadius.circular(14),
        child: Container(
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: borde, width: 1.4),
          ),
          child: Row(
            children: [
              SizedBox(
                width: 52,
                child: AspectRatio(
                  aspectRatio: s.ancho / s.alto,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: s.cargada
                        ? FutureBuilder<Uint8List?>(
                            future: imagen(s),
                            builder: (_, snap) =>
                                snap.data == null ? Container(color: c.superficie2) : Image.memory(snap.data!, fit: BoxFit.cover),
                          )
                        : Container(
                            color: c.superficie2,
                            child: Icon(Icons.add_a_photo_rounded, color: c.suave),
                          ),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(s.etiqueta, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                    Text(
                      marca ?? (s.cargada ? 'Cargada · toca para repetir' : 'Falta · toca para tomarla'),
                      style: TextStyle(fontSize: 12, color: marca != null ? c.error : (s.cargada ? c.ok : c.suave)),
                    ),
                  ],
                ),
              ),
              if (subiendo) const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
            ],
          ),
        ),
      ),
    );
  }
}
