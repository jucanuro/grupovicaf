/// Registro de la probeta (api/registro.py): lo mismo que `compresion_registro.html`. La app no calcula ni valida:
/// el servidor responde con los cálculos, la verificación del diámetro y lo que falta para terminar.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;
String _s(Object? v) => v == null ? '' : '$v';
Map<String, dynamic> _m(Object? v) => (v as Map<String, dynamic>?) ?? const {};

class FotoSlot {
  const FotoSlot({
    required this.tipo,
    required this.etiqueta,
    required this.ancho,
    required this.alto,
    this.fotoId,
    this.version,
  });
  final String tipo, etiqueta;
  final int ancho, alto;
  final int? fotoId, version;
  bool get cargada => fotoId != null;
}

class SesionRegistro {
  const SesionRegistro({required this.resumen, required this.fecha, required this.equipos, required this.terminadas});
  final String resumen;
  final DateTime? fecha;
  final List<String> equipos;
  final int terminadas;

  static SesionRegistro? json(Object? j) {
    if (j is! Map<String, dynamic>) return null;
    final datos = _m(j['datos']);
    return SesionRegistro(
      resumen: _s(j['resumen']),
      fecha: j['fecha'] == null ? null : DateTime.tryParse(j['fecha'] as String),
      equipos: [for (final e in (datos['equipos'] as List? ?? const [])) '${e['etiqueta']}: ${e['codigo']}'],
      terminadas: _i(j['terminadas']),
    );
  }
}

class CampoFormulario {
  const CampoFormulario(this.j);
  final Map<String, dynamic> j;
  String get clave => _s(j['clave']);
  String get etiqueta => _s(j['etiqueta']);
  String get tipo => _s(j['tipo']).isEmpty ? 'texto' : _s(j['tipo']);
  bool get obligatorio => j['requerido'] == true;
  String get unidad => _s(j['unidad']);
  String get ayuda => _s(j['ayuda']);
  List<String> get opciones => [for (final o in (j['opciones'] as List? ?? const [])) '$o'];
  String get valor => _s(j['valor']);
}

class CambioRegistro {
  const CambioRegistro(this.etiqueta, this.anterior, this.nuevo, this.usuario, this.fecha);
  final String etiqueta, anterior, nuevo, usuario;
  final DateTime? fecha;
}

class RegistroProbeta {
  RegistroProbeta(this.j);
  final Map<String, dynamic> j;

  int get id => _i(j['id']);
  String get codigo => _s(j['codigo']);
  String get solicitud => _s(j['solicitud']);
  String get ensayoNombre => _s(j['ensayo_nombre']);
  String get norma => _s(j['norma']);
  String get tecnico => _s(j['tecnico']);
  String? get aNombreDe => j['a_nombre_de'] as String?;
  int? get aNombreDeId => j['a_nombre_de_id'] as int?;
  String get codigoClienteOficial => _s(j['codigo_cliente_oficial']);
  bool get esCompresion => j['es_compresion'] == true;
  String? get estado => j['estado'] as String?;
  bool get terminado => j['terminado'] == true;
  String get observacionRevision => _s(j['observacion_revision']);
  Map<String, dynamic> get marcas => _m(j['marcas_revision']);
  bool get devuelta => observacionRevision.isNotEmpty || marcas.isNotEmpty;
  DateTime? get fechaMinima => j['fecha_minima'] == null ? null : DateTime.tryParse(j['fecha_minima'] as String);
  DateTime get hoy => DateTime.tryParse(_s(j['hoy'])) ?? DateTime.now();
  Map<String, dynamic> get hoja => _m(j['hoja']);
  Map<String, dynamic> get muestra => _m(j['muestra']);
  Map<String, dynamic> get valores => _m(j['valores']);
  List<CampoFormulario> get campos => [for (final c in (j['campos_formulario'] as List? ?? const [])) CampoFormulario(c)];
  String get instrucciones => _s(j['instrucciones_formulario']);
  Map<String, dynamic>? get resultado => j['resultado'] as Map<String, dynamic>?;
  String? get errorCalculo => j['error_calculo'] as String?;
  Map<String, dynamic>? get verificacionDiametro => j['verificacion_diametro'] as Map<String, dynamic>?;
  String get avisoEdad => _s(j['aviso_edad']);
  List<String>? get faltan => (j['faltan'] as List?)?.map((e) => '$e').toList();
  List<FotoSlot> get fotos => [
    for (final f in (j['fotos'] as List? ?? const []))
      FotoSlot(
        tipo: _s(f['tipo']),
        etiqueta: _s(f['etiqueta']),
        ancho: _i(f['ancho']),
        alto: _i(f['alto']),
        fotoId: f['foto_id'] as int?,
        version: f['version'] as int?,
      ),
  ];
  SesionRegistro? get sesion => SesionRegistro.json(j['sesion']);
  SesionRegistro? get sesionEnsayo => SesionRegistro.json(j['sesion_ensayo']);
  Map<String, dynamic> get opciones => _m(j['opciones']);
  List<CambioRegistro> get cambios => [
    for (final c in (j['cambios'] as List? ?? const []))
      CambioRegistro(
        _s(c['etiqueta']),
        _s(c['anterior']),
        _s(c['nuevo']),
        _s(c['usuario']),
        c['fecha'] == null ? null : DateTime.tryParse(c['fecha'] as String)?.toLocal(),
      ),
  ];
}

/// Respuesta de guardar/autoguardar/terminar.
class GuardadoRegistro {
  const GuardadoRegistro({
    required this.registro,
    this.omitidos = const [],
    this.mensaje = '',
    this.hora = '',
    this.terminado = false,
  });
  final RegistroProbeta registro;
  final List<String> omitidos;
  final String mensaje, hora;
  final bool terminado;

  factory GuardadoRegistro.json(Map<String, dynamic> j) => GuardadoRegistro(
    registro: RegistroProbeta(j['registro'] as Map<String, dynamic>),
    omitidos: [for (final o in (j['omitidos'] as List? ?? const [])) '$o'],
    mensaje: _s(j['mensaje']),
    hora: _s(j['hora']),
    terminado: j['terminado'] == true,
  );
}

// ---------------------------------------------------------------- Sesión de ensayo

class EquipoSesion {
  const EquipoSesion({required this.campo, required this.etiqueta, required this.opciones, this.inicial});
  final String campo, etiqueta;
  final List<(int, String)> opciones;
  final int? inicial;
}

class FormularioSesion {
  const FormularioSesion({
    required this.tecnico,
    required this.propia,
    required this.hoy,
    required this.equipos,
    required this.comprobacion,
    required this.faltanTipos,
    this.sesion,
  });
  final String tecnico;
  final bool propia;
  final DateTime hoy;
  final List<EquipoSesion> equipos;
  final List<(String, String, String)> comprobacion; // campo, equipo, pregunta
  final List<String> faltanTipos;
  final SesionRegistro? sesion;

  factory FormularioSesion.json(Map<String, dynamic> j) => FormularioSesion(
    tecnico: _s(j['tecnico']),
    propia: j['propia'] == true,
    hoy: DateTime.tryParse(_s(j['hoy'])) ?? DateTime.now(),
    sesion: SesionRegistro.json(j['sesion']),
    equipos: [
      for (final e in (j['equipos'] as List? ?? const []))
        EquipoSesion(
          campo: _s(e['campo']),
          etiqueta: _s(e['etiqueta']),
          opciones: [for (final o in (e['opciones'] as List? ?? const [])) (_i(o['id']), _s(o['texto']))],
          inicial: e['inicial'] as int?,
        ),
    ],
    comprobacion: [
      for (final c in (j['comprobacion'] as List? ?? const [])) (_s(c['campo']), _s(c['equipo']), _s(c['pregunta'])),
    ],
    faltanTipos: [for (final t in (j['faltan_tipos'] as List? ?? const [])) '$t'],
  );
}

// ---------------------------------------------------------------- Resultados de la solicitud

/// «Resultados de la solicitud» de escritorio (`lims/solicitudes/<id>/resultados/`): pasos, avance, líneas con su
/// estado y fotos, sesiones de ensayo y datos del cliente que faltan. La app solo lo pinta.
class ResultadosSolicitud {
  ResultadosSolicitud(this.j);
  final Map<String, dynamic> j;

  int get id => _i(j['id']);
  String get codigo => _s(j['codigo']);
  String get estado => _s(j['estado']);
  int get terminadas => _i(j['terminadas']);
  int get total => _i(j['total']);
  int get porcentaje => _i(j['porcentaje']);
  int get ocultas => _i(j['ocultas']);
  bool get puedeRegistrar => j['puede_registrar'] == true;
  bool get hayCompresionPendiente => j['hay_compresion_pendiente'] == true;
  List<String> get faltanDatosCliente => [for (final x in (j['faltan_datos_cliente'] as List? ?? const [])) '$x'];
  List<PasoSolicitud> get pasos => [
    for (final p in (j['pasos'] as List? ?? const []))
      PasoSolicitud(_i(p['n']), _s(p['titulo']), _s(p['detalle']), p['hecho'] == true, p['actual'] == true),
  ];
  List<SesionTecnico> get sesiones => [
    for (final s in (j['sesiones'] as List? ?? const []))
      SesionTecnico(_i(s['tecnico_id']), _s(s['tecnico']), s['propia'] == true, SesionRegistro.json(s['sesion'])),
  ];
  List<LineaResultado> get lineas => [
    for (final l in (j['lineas'] as List? ?? const [])) LineaResultado(l as Map<String, dynamic>),
  ];
}

class PasoSolicitud {
  const PasoSolicitud(this.n, this.titulo, this.detalle, this.hecho, this.actual);
  final int n;
  final String titulo, detalle;
  final bool hecho, actual;
}

class SesionTecnico {
  const SesionTecnico(this.tecnicoId, this.tecnico, this.propia, this.sesion);
  final int tecnicoId;
  final String tecnico;
  final bool propia;
  final SesionRegistro? sesion;
}

class LineaResultado {
  LineaResultado(this.j);
  final Map<String, dynamic> j;
  int get id => _i(j['id']);
  String get codigo => _s(j['codigo']);
  String get tipoMuestra => _s(j['tipo_muestra']);
  String get descripcion => _s(j['descripcion']);
  String get ensayo => _s(j['ensayo']);
  String get norma => _s(j['norma']);
  String get tecnico => _s(j['tecnico']);
  String get estado => _s(j['estado']);
  String get color => _s(j['color']);
  String get grupo => _s(j['grupo']);
  String get grupoTexto => _s(j['grupo_texto']);
  int get fotos => _i(j['fotos']);
  int get fotosTotal => _i(j['fotos_total']);
  bool get empezado => j['empezado'] == true;
  bool get terminado => j['terminado'] == true;
  bool get compresion => _s(j['plantilla']) == 'compresion';

  /// «Concreto — Calicata C-6», sin repetir el tipo si la descripción es igual.
  String get detalleMuestra {
    final d = descripcion.trim().toLowerCase() == tipoMuestra.trim().toLowerCase() ? '' : descripcion.trim();
    return [tipoMuestra, d].where((x) => x.isNotEmpty).join(' — ');
  }
}
