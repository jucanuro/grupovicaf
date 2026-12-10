/// Solicitudes de ensayo del proyecto (api/ensayos.py): la app solo pinta lo que manda el servidor.
library;

int _i(Object? v) => (v as num?)?.toInt() ?? 0;
String _s(Object? v) => (v as String?) ?? '';
DateTime? _d(Object? v) => v == null ? null : DateTime.tryParse(v as String);

String fechaIso(DateTime d) => '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
String fechaCorta(DateTime? d) =>
    d == null ? '—' : '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';

/// Una fila de la lista de solicitudes (misma etapa y avance que escritorio).
class FilaSolicitud {
  const FilaSolicitud({
    required this.id,
    required this.codigo,
    required this.estado,
    required this.estadoVisible,
    required this.etapa,
    required this.etapaVisible,
    required this.cliente,
    required this.cotizacion,
    required this.ensayos,
    required this.terminados,
    required this.avance,
    required this.puedeIniciar,
    this.fechaSolicitud,
    this.fechaEntrega,
  });
  final int id, ensayos, terminados, avance;
  final String codigo, estado, estadoVisible, etapa, etapaVisible, cliente, cotizacion;
  final bool puedeIniciar;
  final DateTime? fechaSolicitud, fechaEntrega;

  factory FilaSolicitud.json(Map<String, dynamic> j) => FilaSolicitud(
    id: _i(j['id']),
    codigo: _s(j['codigo']),
    estado: _s(j['estado']),
    estadoVisible: _s(j['estado_visible']),
    etapa: _s(j['etapa']),
    etapaVisible: _s(j['etapa_visible']),
    cliente: _s(j['cliente']),
    cotizacion: _s(j['cotizacion']),
    ensayos: _i(j['ensayos']),
    terminados: _i(j['terminados']),
    avance: _i(j['avance']),
    puedeIniciar: j['puede_iniciar'] == true,
    fechaSolicitud: _d(j['fecha_solicitud']),
    fechaEntrega: _d(j['fecha_entrega']),
  );
}

class EtapaSolicitudes {
  const EtapaSolicitudes(this.clave, this.etiqueta, this.cantidad);
  final String clave, etiqueta;
  final int cantidad;
}

class SolicitudesProyecto {
  const SolicitudesProyecto({
    required this.etapas,
    required this.filas,
    required this.puedeAsignar,
    required this.muestrasSinEnsayo,
  });
  final List<EtapaSolicitudes> etapas;
  final List<FilaSolicitud> filas;
  final bool puedeAsignar;
  final int muestrasSinEnsayo;

  factory SolicitudesProyecto.json(Map<String, dynamic> j) => SolicitudesProyecto(
    etapas: [
      for (final e in (j['etapas'] as List? ?? const [])) EtapaSolicitudes(_s(e['clave']), _s(e['etiqueta']), _i(e['cantidad'])),
    ],
    filas: [for (final f in (j['resultados'] as List? ?? const [])) FilaSolicitud.json(f as Map<String, dynamic>)],
    puedeAsignar: j['puede_asignar'] == true,
    muestrasSinEnsayo: _i(j['muestras_sin_ensayo']),
  );
}

class LineaEnsayo {
  const LineaEnsayo({
    required this.id,
    required this.muestra,
    required this.tipoMuestra,
    required this.tecnico,
    required this.terminado,
    this.resultado,
    this.fechaEntrega,
  });
  final int id;
  final String muestra, tipoMuestra, tecnico;
  final String? resultado;
  final bool terminado;
  final DateTime? fechaEntrega;
}

class GrupoEnsayo {
  const GrupoEnsayo(this.ensayo, this.norma, this.metodo, this.lineas);
  final String ensayo, norma, metodo;
  final List<LineaEnsayo> lineas;
}

class Incidencia {
  const Incidencia({required this.detalle, this.cliente = '', this.responsable = '', this.autorizada = false, this.fecha});
  final String detalle, cliente, responsable;
  final bool autorizada;
  final DateTime? fecha;

  factory Incidencia.json(Map<String, dynamic> j) => Incidencia(
    detalle: _s(j['detalle']),
    cliente: _s(j['cliente']),
    responsable: _s(j['responsable']),
    autorizada: j['autorizada'] == true,
    fecha: _d(j['fecha'])?.toLocal(),
  );
}

class Solicitud {
  const Solicitud({
    required this.fila,
    required this.elaboradoPor,
    required this.grupos,
    required this.incidencias,
    required this.puedeAsignar,
    this.proyectoId,
    this.bloqueadas = 0,
    this.omitidas = 0,
    this.resumen,
  });
  final FilaSolicitud fila;

  /// Solo al guardar: lo asignado y hecho (como el resumen de escritorio).
  final ResumenSolicitud? resumen;
  final String elaboradoPor;
  final List<GrupoEnsayo> grupos;
  final List<Incidencia> incidencias;
  final bool puedeAsignar;
  final int? proyectoId;

  /// Al guardar: líneas con resultado que no se cambiaron y filas incompletas que no se registraron.
  final int bloqueadas, omitidas;

  factory Solicitud.json(Map<String, dynamic> j) => Solicitud(
    fila: FilaSolicitud.json(j),
    elaboradoPor: _s(j['elaborado_por']),
    proyectoId: (j['proyecto'] as Map<String, dynamic>?)?['id'] as int?,
    grupos: [
      for (final g in (j['grupos'] as List? ?? const []))
        GrupoEnsayo(_s(g['ensayo']), _s(g['norma']), _s(g['metodo']), [
          for (final l in (g['lineas'] as List? ?? const []))
            LineaEnsayo(
              id: _i(l['id']),
              muestra: _s(l['muestra']),
              tipoMuestra: _s(l['tipo_muestra']),
              tecnico: _s(l['tecnico']),
              resultado: l['resultado'] as String?,
              terminado: l['terminado'] == true,
              fechaEntrega: _d(l['fecha_entrega']),
            ),
        ]),
    ],
    incidencias: [for (final i in (j['incidencias'] as List? ?? const [])) Incidencia.json(i as Map<String, dynamic>)],
    puedeAsignar: j['puede_asignar'] == true,
    bloqueadas: _i(j['bloqueadas']),
    omitidas: _i(j['omitidas']),
    resumen: j['resumen'] is Map<String, dynamic> ? ResumenSolicitud(j['resumen'] as Map<String, dynamic>) : null,
  );
}

/// Resumen al guardar (`proyectos/solicitudes.resumen_solicitud`, el mismo de escritorio): cotización, proyecto,
/// cliente, recepción, cada ensayo con sus filas, incidencias, total de líneas y entrega programada.
class ResumenSolicitud {
  ResumenSolicitud(this.j);
  final Map<String, dynamic> j;

  int get id => _i(j['id']);
  String get codigo => _s(j['codigo']);
  String get cotizacion => _s(j['cotizacion']);
  String get cliente => _s(j['cliente']);
  String get proyectoCodigo => _s((j['proyecto'] as Map<String, dynamic>?)?['codigo']);
  DateTime? get fechaEntrega => _d(j['fecha_entrega']);
  DateTime? get fechaRecepcion => _d((j['recepcion'] as Map<String, dynamic>?)?['fecha']);
  int get totalLineas => _i(j['total_lineas']);

  /// Unidades de la cotización que aún faltan asignar (se asignan otro día).
  int get porAsignar => _i(j['por_asignar']);
  List<ResumenEnsayo> get ensayos => [
    for (final e in (j['ensayos'] as List? ?? const []))
      ResumenEnsayo(_s(e['nombre']), _s(e['norma']), [
        for (final l in (e['lineas'] as List? ?? const []))
          ResumenLinea(_s(l['muestra']), _s(l['tipo']), _s(l['descripcion']), _s(l['tecnico']), _d(l['entrega'])),
      ]),
  ];
  List<Incidencia> get incidencias => [
    for (final i in (j['incidencias'] as List? ?? const [])) Incidencia.json(i as Map<String, dynamic>),
  ];
}

class ResumenEnsayo {
  const ResumenEnsayo(this.nombre, this.norma, this.lineas);
  final String nombre, norma;
  final List<ResumenLinea> lineas;
}

class ResumenLinea {
  const ResumenLinea(this.muestra, this.tipo, this.descripcion, this.tecnico, this.entrega);
  final String muestra, tipo, descripcion, tecnico;
  final DateTime? entrega;

  /// «Concreto — Calicata C-6» sin repetir el tipo si la descripción es igual.
  String get detalle {
    final d = descripcion.trim().toLowerCase() == tipo.trim().toLowerCase() ? '' : descripcion.trim();
    return [tipo, d].where((x) => x.isNotEmpty).join(' — ');
  }
}

// ------------------------------------------------------------------ Asignar ensayos

class MuestraAsignable {
  const MuestraAsignable({
    required this.id,
    required this.codigo,
    required this.tipo,
    this.sigla = '',
    this.descripcion = '',
    this.codigoCliente = '',
    this.elemento = '',
  });
  final int id;
  final String codigo, tipo, sigla, descripcion, codigoCliente, elemento;

  /// Tipo y descripción tal como se registraron en la recepción («Concreto — Calicata C-6»).
  String get detalle {
    final d = descripcion.trim().toLowerCase() == tipo.trim().toLowerCase() ? '' : descripcion.trim(); // sin «Agua — Agua»
    return [tipo, d].where((x) => x.isNotEmpty).join(' — ');
  }

  /// «V-M-2026-C-0053 · Concreto — Calicata C-6»: para saber qué se asigna.
  String get etiqueta => [codigo, detalle].where((x) => x.isNotEmpty).join(' · ');
}

class Tecnico {
  const Tecnico(this.id, this.nombre);
  final int id;
  final String nombre;
}

class EnsayoPendiente {
  const EnsayoPendiente(
    this.id,
    this.nombre,
    this.norma,
    this.metodo, {
    this.cantidad = 1,
    this.cotizadas = 0,
    this.tiposMuestra = const [],
    this.muestrasAsignadas = const [],
  });
  final int id;

  /// Unidades en la cotización (las que faltan son [cantidad]) y muestras que ya tienen este ensayo guardado.
  final int cotizadas;
  final List<int> muestrasAsignadas;

  /// Siglas de los tipos de muestra que le corresponden (`proyectos/tipos_ensayo.py`): el prellenado los toma primero.
  final List<String> tiposMuestra;

  /// Unidades en la cotización: «Asignar ensayos» abre una fila por cada una (Decisión Gerente 2026-12-10).
  final int cantidad;
  final String nombre, norma, metodo;
}

class LineaAsignada {
  const LineaAsignada({
    required this.detalleId,
    required this.servicioId,
    required this.nombre,
    required this.norma,
    required this.muestra,
    required this.tecnico,
    required this.bloqueado,
    this.muestraId,
    this.tecnicoId,
    this.fechaEntrega,
    this.cotizadas = 0,
  });
  final int detalleId, servicioId, cotizadas;
  final int? muestraId;
  final int? tecnicoId;
  final String nombre, norma, muestra, tecnico;
  final bool bloqueado;
  final DateTime? fechaEntrega;
}

class EstadoAsignacion {
  const EstadoAsignacion({
    required this.proyectoCodigo,
    required this.cliente,
    required this.cotizacion,
    required this.pendientes,
    required this.asignados,
    required this.muestras,
    required this.tecnicos,
    required this.incidencias,
    required this.puedeEditar,
    this.solicitudId,
    this.solicitudCodigo,
    this.fechaSolicitud,
    this.fechaEntrega,
  });
  final String proyectoCodigo, cliente, cotizacion;
  final int? solicitudId;
  final String? solicitudCodigo;
  final DateTime? fechaSolicitud, fechaEntrega;
  final List<EnsayoPendiente> pendientes;
  final List<LineaAsignada> asignados;
  final List<MuestraAsignable> muestras;
  final List<Tecnico> tecnicos;
  final List<Incidencia> incidencias;
  final bool puedeEditar;

  factory EstadoAsignacion.json(Map<String, dynamic> j) {
    final p = j['proyecto'] as Map<String, dynamic>? ?? const {};
    final s = j['solicitud'] as Map<String, dynamic>?;
    return EstadoAsignacion(
      proyectoCodigo: _s(p['codigo']),
      cliente: _s(p['cliente']),
      cotizacion: _s(p['cotizacion']),
      solicitudId: s == null ? null : _i(s['id']),
      solicitudCodigo: s == null ? null : _s(s['codigo']),
      fechaSolicitud: s == null ? null : _d(s['fecha_solicitud']),
      fechaEntrega: s == null ? null : _d(s['fecha_entrega']),
      pendientes: [
        for (final e in (j['pendientes'] as List? ?? const []))
          EnsayoPendiente(
            _i(e['id']),
            _s(e['nombre']),
            _s(e['norma']),
            _s(e['metodo']),
            cantidad: _i(e['cantidad']) < 1 ? 1 : _i(e['cantidad']),
            tiposMuestra: [for (final t in (e['tipos_muestra'] as List? ?? const [])) '$t'.toUpperCase()],
            cotizadas: _i(e['cotizadas']),
            muestrasAsignadas: [for (final x in (e['muestras_asignadas'] as List? ?? const [])) _i(x)],
          ),
      ],
      asignados: [
        for (final a in (j['asignados'] as List? ?? const []))
          LineaAsignada(
            detalleId: _i(a['detalle_id']),
            servicioId: _i(a['servicio_id']),
            nombre: _s(a['nombre']),
            norma: _s(a['norma']),
            muestra: _s(a['muestra']),
            muestraId: a['muestra_id'] == null ? null : _i(a['muestra_id']),
            cotizadas: _i(a['cotizadas']),
            tecnicoId: a['tecnico_id'] == null ? null : _i(a['tecnico_id']),
            tecnico: _s(a['tecnico']),
            fechaEntrega: _d(a['fecha_entrega']),
            bloqueado: a['bloqueado'] == true,
          ),
      ],
      muestras: [
        for (final m in (j['muestras'] as List? ?? const []))
          MuestraAsignable(
            id: _i(m['id']),
            codigo: _s(m['codigo']),
            tipo: _s(m['tipo']),
            sigla: _s(m['sigla']).toUpperCase(),
            descripcion: _s(m['descripcion']),
            codigoCliente: _s(m['codigo_cliente']),
            elemento: _s(m['elemento']),
          ),
      ],
      tecnicos: [for (final t in (j['tecnicos'] as List? ?? const [])) Tecnico(_i(t['id']), _s(t['nombre']))],
      incidencias: [for (final i in (j['incidencias'] as List? ?? const [])) Incidencia.json(i as Map<String, dynamic>)],
      puedeEditar: j['puede_editar'] == true,
    );
  }
}

/// Un servicio del catálogo para «Añadir ensayo».
class ServicioCatalogo {
  const ServicioCatalogo(this.id, this.nombre, this.codigo, this.norma, this.metodo);
  final int id;
  final String nombre, codigo, norma, metodo;

  factory ServicioCatalogo.json(Map<String, dynamic> j) =>
      ServicioCatalogo(_i(j['id']), _s(j['nombre']), _s(j['codigo']), _s(j['norma']), _s(j['metodo']));
}

/// Una fila de un ensayo: una unidad de la cotización con su muestra, técnico y entrega. Sin muestra no se guarda.
class LineaFila {
  LineaFila({this.muestra, this.tecnicoId, this.entrega});
  int? muestra;
  int? tecnicoId;
  DateTime? entrega;
  bool get lista => muestra != null && tecnicoId != null && entrega != null;

  /// Con muestra y técnico pero sin entrega: no deja guardar. Sin técnico la fila queda pendiente (no se guarda).
  bool get parcial => muestra != null && tecnicoId != null && entrega == null;
  bool get pendiente => muestra != null && tecnicoId == null;
}

/// Un ensayo de «Asignar ensayos» (de la cotización o adicional del catálogo) con una fila por unidad cotizada:
/// 6 en la cotización = 6 filas, cada una con su muestra, técnico y entrega [Decisión Gerente 2026-12-10].
class FilaAsignar {
  FilaAsignar({
    required this.clave,
    required this.nombre,
    required this.norma,
    required this.metodo,
    this.servicioPk,
    this.cantidad = 1,
    int cotizadas = 0,
    this.tiposMuestra = const [],
    this.excluir = const [],
  }) : cotizadas = cotizadas < cantidad ? cantidad : cotizadas;

  /// Siglas de tipo de muestra preferidas para prellenar (vacío = sin preferencia).
  final List<String> tiposMuestra;

  /// Unidades en la cotización; si ya hay guardadas, las filas son las que faltan y se numeran «2 de 6 … 6 de 6».
  final int cotizadas;
  int get desde => cotizadas - lineas.length;

  /// Muestras que ya tienen este ensayo guardado: no se prellenan otra vez.
  final List<int> excluir;

  /// Muestras que se prellenan: primero las de su tipo, en el orden de la recepción; si no hay ninguna, todas
  /// (como escritorio, `muestrasPara`). Las demás siguen disponibles para elegirlas a mano.
  List<int> candidatas(List<MuestraAsignable> muestras) {
    final libres = [
      for (final m in muestras)
        if (!excluir.contains(m.id)) m,
    ];
    final del = [
      for (final m in libres)
        if (tiposMuestra.contains(m.sigla)) m.id,
    ];
    return del.isEmpty ? [for (final m in libres) m.id] : del;
  }

  /// Id de la línea de la cotización; en un adicional, null (se manda `x<servicioPk>`).
  final int? clave;
  final int? servicioPk;
  final String nombre, norma, metodo;
  final int cantidad;
  final List<LineaFila> lineas = [];

  bool get extra => servicioPk != null;
  String get servicio => extra ? 'x$servicioPk' : '$clave';
  Iterable<LineaFila> get listas => lineas.where((l) => l.lista);
  bool get vacia => !lineas.any((l) => l.muestra != null || l.tecnicoId != null);
  bool get completa => listas.isNotEmpty && !lineas.any((l) => l.parcial);
  int get pendientes => lineas.where((l) => l.pendiente).length;
  bool get parcial => lineas.any((l) => l.parcial);

  /// Todas las filas con muestra tienen el mismo técnico y entrega (se muestran plegadas).
  bool get uniforme {
    final con = lineas.where((l) => l.muestra != null).toList();
    return con.every((l) => l.tecnicoId == con.first.tecnicoId && l.entrega == con.first.entrega);
  }

  /// Llena [n] filas en orden con las [muestras] de la recepción y la [entrega] programada.
  void llenarEnOrden(int n, List<int> muestras, DateTime? entrega) {
    lineas
      ..clear()
      ..addAll([for (var k = 0; k < n; k++) LineaFila(muestra: k < muestras.length ? muestras[k] : null, entrega: entrega)]);
  }
}

/// Una línea ya guardada que se puede corregir (técnico, entrega) o quitar, si no tiene resultado.
class EdicionLinea {
  EdicionLinea(this.base) : tecnicoId = base.tecnicoId, entrega = base.fechaEntrega;
  final LineaAsignada base;
  int? tecnicoId;
  DateTime? entrega;
  bool quitar = false;
  bool get cambiada => !base.bloqueado && (quitar || tecnicoId != base.tecnicoId || entrega != base.fechaEntrega);
}

/// Lo ya asignado, agrupado por ensayo y visto fila por fila.
class GrupoAsignado {
  GrupoAsignado(this.servicioId, this.nombre, this.norma, List<LineaAsignada> lineas)
    : lineas = [for (final l in lineas) EdicionLinea(l)],
      cotizadas = lineas.isEmpty ? 0 : lineas.first.cotizadas;
  final int servicioId;

  /// Unidades en la cotización (las guardadas se numeran «1 de 6»).
  final int cotizadas;
  final String nombre, norma;
  final List<EdicionLinea> lineas;
  bool get cambiado => lineas.any((l) => l.cambiada);
  int get bloqueadas => lineas.where((l) => l.base.bloqueado).length;
  bool get uniforme => lineas.every((l) => l.tecnicoId == lineas.first.tecnicoId && l.entrega == lineas.first.entrega);
}

class NuevaIncidencia {
  NuevaIncidencia({required this.detalle, this.cliente = '', this.responsableId, this.autorizada = false, DateTime? fecha})
    : fecha = fecha ?? DateTime.now();
  String detalle, cliente;
  int? responsableId;
  bool autorizada;
  DateTime fecha;

  Map<String, dynamic> json() => {
    'detalle': detalle,
    'cliente': cliente,
    'responsable_id': responsableId,
    'autorizada': autorizada,
    'fecha': fecha.toUtc().toIso8601String(),
  };
}
